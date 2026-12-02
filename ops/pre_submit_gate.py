#!/usr/bin/env python3
"""Zero-Failure Pre-Submission Compliance & Scorability Gate (R12, D32).

Runs every compliance, runtime, security, and platform precheck gate BEFORE any
user-approved `playground submit`:

  1. Skill package check (`ops/check_submission.py --require-github --smoke`):
     - <=50 files, <=500 KB/file, <=2 MB total, allowed extensions (.md/.py/.json/.txt)
     - 0 result*.json, 0 symlinks, 0 __pycache__, 0 UTF-8 BOM on SKILL.md/.py/.json
     - <=6 flat scripts under scripts/, 0 nested subdirs, 0 __init__.py (D24)
     - Python 3.8 syntax AND stdlib runtime compatibility
     - Strict RFC-8259 JSON on every .json file, zero leaked secrets
     - Linux-Harbor LC_ALL=C / no-fitz / single compact RFC-8259 result.json smoke run
  2. Optional dry-run bundle (`--zip`), trajectory (`--trace`), and `--method` audit:
     - `--method` <= 200 chars (avoids Playground API HTTP 422 field_too_long)
     - Zero secret leaks (regex + docs/guides/model-gateway.md literals) in trace & zip
     - Bundle SHA-256 deduplication check against docs/archive/submissions/ (#109 guard)
     - Zip contains no disallowed extensions, no __init__.py, no result*.json

Usage:
  python -B ops/pre_submit_gate.py
  python -B ops/pre_submit_gate.py --zip .tmp/submit/playground-arm.zip --trace .tmp/submit/trace.jsonl --method "..."
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "ops"))

import check_submission as cs  # noqa: E402

MAX_METHOD_CHARS = 200


def _collect_prior_bundle_shas():
    """Read bundle_sha256 from prior archived submissions so duplicate SHA (#109) is caught pre-submit."""
    sub_root = os.path.join(ROOT, "docs", "archive", "submissions")
    shas = {}
    if not os.path.isdir(sub_root):
        return shas
    for root, _, names in os.walk(sub_root):
        for name in names:
            if not name.endswith(".json"):
                continue
            path = os.path.join(root, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                continue
            sha = data.get("bundle_sha256") or (data.get("bundle") or {}).get("sha256")
            if isinstance(sha, str) and len(sha) >= 16:
                shas[sha.lower()] = os.path.relpath(path, ROOT).replace("\\", "/")
    return shas


def _scan_text_for_secrets(label, text, secret_literals):
    hits = []
    for name, pat in cs.SECRET_RE_LIST:
        if pat.search(text):
            hits.append("%s: matched secret pattern (%s)" % (label, name))
    for literal in secret_literals:
        if literal in text or json.dumps(literal, ensure_ascii=False)[1:-1] in text:
            hits.append("%s: matched literal credential from model-gateway.md" % label)
            break
    return hits


def audit_trace(trace_path, secret_literals):
    errors = []
    if not os.path.isfile(trace_path):
        return ["trace file does not exist: %s" % trace_path]
    with open(trace_path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append("trace has UTF-8 BOM")
    text = raw.decode("utf-8", "strict")
    rows = 0
    for idx, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        rows += 1
        try:
            obj = json.loads(line)
        except ValueError as exc:
            errors.append("trace line %d invalid JSON: %s" % (idx, exc))
            break
        if not isinstance(obj, dict) or "role" not in obj:
            errors.append("trace line %d missing role key" % idx)
            break
    if rows < 2:
        errors.append("trace has fewer than 2 rows (%d)" % rows)
    errors.extend(_scan_text_for_secrets("trace", text, secret_literals))
    return errors


def audit_zip(zip_path, secret_literals, prior_shas):
    errors = []
    if not os.path.isfile(zip_path):
        return ["zip bundle does not exist: %s" % zip_path], None
    with open(zip_path, "rb") as fh:
        raw_zip = fh.read()
    sha = hashlib.sha256(raw_zip).hexdigest()
    if sha in prior_shas:
        errors.append("bundle SHA-256 %s duplicates prior submission %s (platform #109 dedup hazard)"
                      % (sha[:16], prior_shas[sha]))
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        output_files = [n for n in names if n.startswith("outputs/") and not n.endswith("/")]
        if len(output_files) > cs.MAX_FILES:
            errors.append("zip outputs/ has %d files (> %d)" % (len(output_files), cs.MAX_FILES))
        total_out = 0
        for name in names:
            if name.endswith("/"):
                continue
            info = zf.getinfo(name)
            data = zf.read(name)
            if name.startswith("outputs/"):
                rel = name[len("outputs/"):]
                base = os.path.basename(rel)
                ext = os.path.splitext(base)[1].lower()
                total_out += len(data)
                if base.startswith(".") or ext not in cs.ALLOWED_EXTENSIONS:
                    errors.append("zip outputs disallowed file: %s" % rel)
                if cs.RESULT_NAME_RE.match(base):
                    errors.append("zip outputs contains forbidden result*.json: %s" % rel)
                if base == "__init__.py" or (rel.startswith("scripts/") and rel.count("/") > 1):
                    errors.append("zip outputs violates flat script rule (D24): %s" % rel)
                if len(data) > cs.MAX_FILE_BYTES:
                    errors.append("zip outputs file too large: %s (%d bytes)" % (rel, len(data)))
            try:
                decoded = data.decode("utf-8")
            except UnicodeDecodeError:
                errors.append("zip member is not valid UTF-8: %s" % name)
                continue
            errors.extend(_scan_text_for_secrets("zip:" + name, decoded, secret_literals))
        if total_out > cs.MAX_TOTAL_BYTES:
            errors.append("zip outputs total %d bytes (> %d)" % (total_out, cs.MAX_TOTAL_BYTES))
    return errors, sha


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Zero-Failure Pre-Submission Compliance & Scorability Gate.")
    parser.add_argument("--folder", default=cs.DEFAULT_FOLDER, help="Skill folder (default weekly-skill/)")
    parser.add_argument("--online", action="store_true", help="also verify GITHUB_URL.txt HTTP 200 online")
    parser.add_argument("--run-tests", action="store_true", help="also run full unit test suite")
    parser.add_argument("--trace", help="optional exported trace JSONL to audit")
    parser.add_argument("--zip", dest="zip_path", help="optional dry-run bundle zip to audit")
    parser.add_argument("--method", help="optional --method string to validate <= 200 chars")
    args = parser.parse_args(argv)

    errors = []
    notes = []

    # 1. Skill folder + smoke test
    report = cs.check(args.folder, require_github=True, online=args.online)
    errors.extend(report["errors"])
    for line in report["summary"]:
        print("[skill] " + line)
    if not report["errors"]:
        smoke_errs = cs.run_harbor_smoke(args.folder)
        if smoke_errs:
            errors.extend(smoke_errs)
        else:
            print("[smoke] Linux Harbor LC_ALL=C / no-fitz / single compact RFC-8259 result.json OK")

    # 2. Method string cap
    if args.method is not None:
        n = len(args.method)
        if n == 0 or n > MAX_METHOD_CHARS:
            errors.append("--method length is %d (must be 1..%d chars for Playground API)" % (n, MAX_METHOD_CHARS))
        else:
            print("[method] length %d / %d OK" % (n, MAX_METHOD_CHARS))

    # 3. Trace & zip secret + dedup audit
    secret_literals = cs._load_workspace_secret_literals()
    if args.trace:
        t_errs = audit_trace(args.trace, secret_literals)
        errors.extend(t_errs)
        if not t_errs:
            print("[trace] valid JSONL & ZERO secret leaks OK")
    if args.zip_path:
        prior = _collect_prior_bundle_shas()
        z_errs, sha = audit_zip(args.zip_path, secret_literals, prior)
        errors.extend(z_errs)
        if not z_errs:
            print("[bundle] valid package, ZERO secret leaks, unique SHA-256 %s OK" % (sha[:16] if sha else "-"))

    # 4. Optional full unit test suite
    if args.run_tests:
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
            cwd=ROOT, capture_output=True, timeout=300,
        )
        if proc.returncode != 0:
            tail = (proc.stdout + proc.stderr).decode("utf-8", "replace")[-600:]
            errors.append("unittest suite failed (exit %d): %s" % (proc.returncode, tail.replace("\n", " ")))
        else:
            print("[tests] unittest suite OK")

    for note in notes:
        print("note: " + note)
    for err in errors:
        print("ERROR: " + err)
    if errors:
        print("PRE_SUBMIT_GATE_BLOCKED: %d problems" % len(errors))
        return 1
    print("PRE_SUBMIT_GATE_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
