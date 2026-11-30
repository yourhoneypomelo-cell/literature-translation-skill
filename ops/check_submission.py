#!/usr/bin/env python3
"""Check the Skill folder against the submission rules of challenge 阅读03 before it is submitted.

    python -B ops/check_submission.py                   check weekly-skill/
    python -B ops/check_submission.py --require-github  also require a valid GITHUB_URL.txt
    python -B ops/check_submission.py --online          also fetch the link without a login

Rules, with their source in docs/specs/translation-skill/requirements.md and docs/state/DESIGN.md:

    AC1  SKILL.md in the folder root with YAML frontmatter `name` and `description`; at most 50 files,
         each UTF-8 text of at most 500 KB, 2 MB in total, no symlinks
    AC2  GITHUB_URL.txt in the root, line 1 a GitHub link, line 2 optionally a file of the submission
    AC9  usage notes and a minimal call example that is marked as an example
    D2   the skill is named weekly-skill
    D10  only .md, .py, .json and .txt files, and no file named result*.json. The platform's precheck
         refuses .tsv, .jsonl, .log, .pdf and files without an extension as "unsupported Skill resource"

The limits are read strictly: 500 KB is 500,000 bytes and 2 MB is 2,000,000 bytes.
Prints SUBMISSION_OK and exits with 0 when every rule holds; otherwise lists each problem and exits with 1.
With --require-github it also prints GITHUB_URL_OK followed by the link.
"""
import argparse
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FOLDER = os.path.join(ROOT, "weekly-skill")
SKILL_NAME = "weekly-skill"
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1000
MAX_TOTAL_BYTES = 2 * 1000 * 1000
MAX_CATALOG_DESCRIPTION = 500          # the harness shows at most this many characters of the description
ALLOWED_EXTENSIONS = (".md", ".py", ".json", ".txt")
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESULT_NAME_RE = re.compile(r"^result.*\.json$", re.I)
RUN_FOLDERS = ("lt_work", "lt_output", "__pycache__")   # what lt.py or Python writes when run inside the folder
GITHUB_RE = re.compile(r"^https://github\.com/[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+(?:/[^\s]*)?$")
# A path of the Skill named in a document: `references/workflow.md`, `examples/demo_case/`.
SKILL_FOLDERS = ("scripts", "references", "resources", "examples", "eval")
PATH_IN_DOC_RE = re.compile(r"`((?:%s)/[A-Za-z0-9_\-./]*)`" % "|".join(SKILL_FOLDERS))
PYTHON_FLOOR = (3, 8)                  # the oldest Python the documents promise


def list_files(folder):
    """Every file under the folder as (relative path with '/', absolute path), and the symlinks found."""
    files = []
    links = []
    for base, dirs, names in os.walk(folder):
        for name in sorted(dirs):
            path = os.path.join(base, name)
            if os.path.islink(path):
                links.append(os.path.relpath(path, folder).replace(os.sep, "/"))
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(base, d)))
        for name in sorted(names):
            path = os.path.join(base, name)
            relative = os.path.relpath(path, folder).replace(os.sep, "/")
            if os.path.islink(path):
                links.append(relative)
            files.append((relative, path))
    return files, links


def _scalar(value, problems, key):
    """Read one YAML scalar of the subset a SKILL.md uses: double-quoted, single-quoted or plain."""
    value = value.strip()
    if value.startswith('"'):
        if len(value) < 2 or not value.endswith('"'):
            problems.append("frontmatter: the value of %s opens a double quote and does not close it" % key)
            return value.strip('"')
        try:
            return json.loads(value)
        except ValueError:
            problems.append("frontmatter: the value of %s holds an invalid escape or an unescaped quote" % key)
            return value[1:-1]
    if value.startswith("'"):
        if len(value) < 2 or not value.endswith("'"):
            problems.append("frontmatter: the value of %s opens a single quote and does not close it" % key)
            return value.strip("'")
        return value[1:-1].replace("''", "'")
    if re.search(r":\s|\s#", value) or value[:1] in "[{&*!|>%@`":
        problems.append("frontmatter: the plain value of %s needs quotes (it holds ': ', ' #' or a YAML sign)" % key)
    return value


def read_frontmatter(text):
    """Return (mapping of the top-level keys, problems). `mapping` is None when there is no frontmatter."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return None, ["SKILL.md does not start with the frontmatter line ---"]
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        return None, ["SKILL.md frontmatter is not closed by a line ---"]
    data = {}
    problems = []
    index = 1
    while index < end:
        line = lines[index]
        index += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            continue                                  # a nested value of the key above
        if ":" not in line:
            problems.append("frontmatter: line %d is not `key: value`: %s" % (index, line.strip()[:60]))
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value in (">", "|", ">-", "|-", ">+", "|+"):
            block = []
            while index < end and (not lines[index].strip() or lines[index][0] in " \t"):
                block.append(lines[index].strip())
                index += 1
            joiner = "\n" if value.startswith("|") else " "
            data[key] = joiner.join(part for part in block if part or joiner == "\n").strip()
        elif value == "":
            data[key] = None                          # a nested mapping or an empty value
        else:
            data[key] = _scalar(value, problems, key)
    try:
        import yaml                                   # optional cross-check with a full YAML parser
    except ImportError:
        yaml = None
    if yaml is not None:
        try:
            loaded = yaml.safe_load("\n".join(lines[1:end]))
        except Exception as exc:  # noqa: BLE001 - any parser error is a finding
            problems.append("frontmatter: a YAML parser rejects it: %s" % str(exc).replace("\n", " ")[:160])
        else:
            if not isinstance(loaded, dict):
                problems.append("frontmatter: a YAML parser does not read a mapping")
            else:
                for key in ("name", "description"):
                    ours, theirs = data.get(key), loaded.get(key)
                    if isinstance(ours, str) and isinstance(theirs, str):
                        ours, theirs = ours.strip(), theirs.strip()
                    if key in data and ours != theirs:
                        problems.append("frontmatter: a YAML parser reads another value for %s" % key)
    return data, problems


def check_frontmatter(text, name):
    errors = []
    notes = []
    data, problems = read_frontmatter(text)
    errors.extend(problems)
    if data is None:
        return errors, notes, None
    found = data.get("name")
    if not isinstance(found, str) or not found:
        errors.append("frontmatter: name is missing")
    elif not NAME_RE.match(found):
        errors.append("frontmatter: name %r must be lower-case words joined by single hyphens" % found)
    elif name and found != name:
        errors.append("frontmatter: name is %r, the evaluator installs the skill as %r" % (found, name))
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        errors.append("frontmatter: description is missing or empty")
    elif len(description) > MAX_CATALOG_DESCRIPTION:
        notes.append("frontmatter: description has %d characters; the catalog shows the first %d"
                     % (len(description), MAX_CATALOG_DESCRIPTION))
    return errors, notes, data


def check_github(folder, files, require, online):
    """Return (errors, notes, link or None)."""
    errors = []
    notes = []
    path = os.path.join(folder, "GITHUB_URL.txt")
    if not os.path.isfile(path):
        if require:
            errors.append("GITHUB_URL.txt is missing in the folder root")
        else:
            notes.append("GITHUB_URL.txt is absent; it is needed before the attempt is submitted")
        return errors, notes, None
    with open(path, "rb") as handle:
        raw = handle.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ["GITHUB_URL.txt is not UTF-8 text"], notes, None
    lines = [line.strip() for line in text.replace("\r", "").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    if not lines or not lines[0]:
        return ["GITHUB_URL.txt: line 1 is empty; it must be the GitHub link"], notes, None
    link = lines[0]
    if not GITHUB_RE.match(link):
        errors.append("GITHUB_URL.txt: line 1 is not a https://github.com/<owner>/<repository> link: %s" % link[:80])
    if len(lines) > 2:
        errors.append("GITHUB_URL.txt has %d lines; line 1 is the link and line 2 may name one file" % len(lines))
    if len(lines) >= 2 and lines[1]:
        named = lines[1].replace("\\", "/").lstrip("./")
        if named not in {relative for relative, _ in files}:
            errors.append("GITHUB_URL.txt: line 2 names %s, which is not a file of the submission" % lines[1][:80])
    if online and not errors:
        problem = fetch_without_login(link)
        if problem:
            errors.append("GITHUB_URL.txt: %s" % problem)
    return errors, notes, None if errors else link


def fetch_without_login(link):
    """Return None when the link answers HTTP 200 to a request that carries no credentials."""
    import urllib.error
    import urllib.request
    request = urllib.request.Request(link, headers={"User-Agent": "check_submission/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            status = answer.getcode()
    except urllib.error.HTTPError as exc:
        return "the link answers HTTP %d without a login; a private or missing repository answers 404" % exc.code
    except (urllib.error.URLError, OSError) as exc:
        return "the link could not be fetched: %s" % exc
    return None if status == 200 else "the link answers HTTP %d without a login" % status


def check(folder, require_github=False, online=False, name=SKILL_NAME):
    """Check a submission folder. Returns {"errors", "notes", "summary", "github"}."""
    errors = []
    notes = []
    summary = []
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder):
        return {"errors": ["the folder does not exist: %s" % folder], "notes": [], "summary": [], "github": None}
    files, links = list_files(folder)
    for link in links:
        errors.append("symlink: %s" % link)
    if len(files) > MAX_FILES:
        errors.append("%d files; at most %d are allowed" % (len(files), MAX_FILES))
    total = 0
    largest = (0, "")
    by_extension = {}
    texts = {}
    for relative, path in files:
        base = os.path.basename(relative)
        extension = os.path.splitext(base)[1].lower()
        by_extension[extension or "(none)"] = by_extension.get(extension or "(none)", 0) + 1
        if base.startswith(".") or extension not in ALLOWED_EXTENSIONS:
            errors.append("file type not accepted by the platform check: %s (allowed: %s)"
                          % (relative, " ".join(ALLOWED_EXTENSIONS)))
        if RESULT_NAME_RE.match(base):
            errors.append("a file named result*.json reads as a prepared answer: %s" % relative)
        if any(part in RUN_FOLDERS for part in relative.split("/")[:-1]):
            errors.append("output of a run was left in the folder: %s" % relative)
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as handle:
                raw = handle.read()
        except OSError as exc:
            errors.append("cannot read %s: %s" % (relative, exc))
            continue
        total += size
        if size > largest[0]:
            largest = (size, relative)
        if size > MAX_FILE_BYTES:
            errors.append("%s has %d bytes; a file may have at most %d" % (relative, size, MAX_FILE_BYTES))
        if b"\x00" in raw:
            errors.append("%s is not text: it holds NUL bytes" % relative)
            continue
        try:
            texts[relative] = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append("%s is not UTF-8 text: byte %d" % (relative, exc.start))
            continue
        if size == 0:
            notes.append("%s is empty" % relative)
    if total > MAX_TOTAL_BYTES:
        errors.append("%d bytes in total; at most %d are allowed" % (total, MAX_TOTAL_BYTES))
    summary.append("files: %d of at most %d" % (len(files), MAX_FILES))
    summary.append("bytes: %d of at most %d; largest file %s with %d of at most %d"
                   % (total, MAX_TOTAL_BYTES, largest[1] or "-", largest[0], MAX_FILE_BYTES))
    summary.append("extensions: " + ", ".join("%s %d" % item for item in sorted(by_extension.items())))
    # --- SKILL.md ---
    if "SKILL.md" not in texts:
        if not any(relative == "SKILL.md" for relative, _ in files):
            errors.append("SKILL.md is missing in the folder root")
    else:
        found_errors, found_notes, data = check_frontmatter(texts["SKILL.md"], name)
        errors.extend(found_errors)
        notes.extend(found_notes)
        if data is not None:
            summary.append("frontmatter: name %s; description of %d characters"
                           % (data.get("name"), len(data.get("description") or "")))
    # --- documents (AC9) ---
    documents = ["SKILL.md"] if "SKILL.md" in texts else []
    if "README.md" in texts:
        documents.append("README.md")
    else:
        errors.append("README.md with the usage and method notes is missing")
    examples = sorted(relative for relative in texts if relative.startswith("examples/") and relative.endswith(".md"))
    marked = [relative for relative in examples if re.search("示例|example", texts[relative], re.I) and
              re.search("不是.{0,12}(正式|测试)|not .{0,30}(formal|official|test) ", texts[relative], re.I)]
    if not examples:
        errors.append("no minimal call example: examples/ holds no Markdown file")
    elif not marked:
        errors.append("the call example does not say that its output is an example and not a formal case result")
    else:
        documents.extend("%s (marked as an example)" % relative for relative in marked)
    references = sorted(relative for relative in texts if relative.startswith("references/"))
    if references:
        documents.append("references/ with %d files" % len(references))
    summary.append("documents: " + "; ".join(documents))
    # --- paths that the documents name ---
    known = {relative for relative, _ in files}
    folders = {relative.rsplit("/", 1)[0] + "/" for relative in known if "/" in relative}
    for relative in list(folders):
        parts = relative.strip("/").split("/")
        folders.update("/".join(parts[:depth]) + "/" for depth in range(1, len(parts)))
    named = 0
    for relative in sorted(texts):
        if not relative.endswith(".md"):
            continue
        for match in PATH_IN_DOC_RE.finditer(texts[relative]):
            target = match.group(1)
            if "*" in target or "NN" in target or "<" in target:
                continue
            named += 1
            if target in known or (target.rstrip("/") + "/") in folders:
                continue
            errors.append("%s names %s, which is not in the folder" % (relative, target))
    summary.append("paths named in the documents: %d checked" % named)
    # --- scripts ---
    scripts = sorted(relative for relative in texts if relative.endswith(".py"))
    for relative in scripts:
        try:
            ast.parse(texts[relative], filename=relative, feature_version=PYTHON_FLOOR)
        except SyntaxError as exc:
            errors.append("%s does not parse as Python %d.%d: line %s: %s"
                          % (relative, PYTHON_FLOOR[0], PYTHON_FLOOR[1], exc.lineno, exc.msg))
    if scripts:
        summary.append("scripts: %d files parse as Python %d.%d" % (len(scripts), PYTHON_FLOOR[0], PYTHON_FLOOR[1]))
    # --- paths of this machine ---
    personal = [os.path.expanduser("~"), ROOT]
    for relative in sorted(texts):
        low = texts[relative].replace("\\", "/").lower()
        for path in personal:
            marker = path.replace("\\", "/").lower()
            if len(marker) > 3 and marker in low:
                errors.append("%s holds a path of this machine: %s" % (relative, path))
    # --- GITHUB_URL.txt (AC2) ---
    github_errors, github_notes, link = check_github(folder, files, require_github, online)
    errors.extend(github_errors)
    notes.extend(github_notes)
    if link:
        summary.append("GITHUB_URL.txt: %s%s" % (link, " (answers HTTP 200 without a login)" if online else ""))
    return {"errors": errors, "notes": notes, "summary": summary, "github": link}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Check the Skill folder against the submission rules.")
    parser.add_argument("folder", nargs="?", default=DEFAULT_FOLDER, help="submission folder (default weekly-skill/)")
    parser.add_argument("--require-github", action="store_true", help="GITHUB_URL.txt must exist and be valid")
    parser.add_argument("--online", action="store_true", help="fetch the GitHub link without a login")
    parser.add_argument("--name", default=SKILL_NAME, help="the name the frontmatter must carry (default %(default)s)")
    args = parser.parse_args(argv)
    report = check(args.folder, args.require_github, args.online, args.name)
    print("submission: %s" % os.path.abspath(args.folder))
    for line in report["summary"]:
        print(line)
    for line in report["notes"]:
        print("note: " + line)
    for line in report["errors"]:
        print("ERROR: " + line)
    if report["errors"]:
        print("SUBMISSION_REJECTED: %d problems" % len(report["errors"]))
        return 1
    if args.require_github and report["github"]:
        print("GITHUB_URL_OK " + report["github"])
    print("SUBMISSION_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
