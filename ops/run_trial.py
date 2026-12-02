"""Run one agent trial on the local DeepSeek Harness and keep its record under trials/<name>/.

A trial gives the agent one case the way the platform does: an input folder with case.json, task.md and
the material, a work folder, an output folder and, in the arm "skill", the Skill in a skills folder.
The arm "baseline" is the same agent with no Skill installed.

What differs from the platform, and is written into run.json:
  - the folders are <trial>\\input, <trial>\\app\\work, <trial>\\app\\output and <trial>\\skills\\weekly-skill
    instead of /input, /app/work, /app/output and /skills/weekly-skill. The prompt names them, and
    LT_INPUT_DIR, LT_WORK_DIR and LT_OUTPUT_DIR point the Skill's script at them. A virtual drive does not
    help: the harness resolves its start folder to the physical path;
  - the shell tool is Windows PowerShell 5.1, not bash, and `python3` is a shim that starts this interpreter;
  - the task prompt is ours, because the evaluator's prompt is not public;
  - the limits (seconds, model requests) are enforced by this script, which stops the harness.

The harness is started with DEEPSEEK_BASE_URL set to the Messages endpoint. The value found on this
machine, https://api.deepseek.com, makes dsh answer HTTP 404. The trial folder lives in the temp directory
and gets full control for the current user, which the Windows sandbox of the harness needs.

Usage:
  python -B ops/run_trial.py --case mine-sections --arm skill
  python -B ops/run_trial.py --case mine-sections --arm baseline

Prints TRIAL_DONE <name> when the record is saved. Exit code 0 means the record was saved, whatever the
agent achieved; 2 means the trial could not start.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "weekly-skill")
CASES = os.path.join(ROOT, "ops", "trial_cases")
RUNS = os.path.join(ROOT, "trials")
BUDGET = os.path.join(RUNS, "budget.json")
MESSAGES_ENDPOINT = "https://api.deepseek.com/anthropic"
BALANCE_URL = "https://api.deepseek.com/user/balance"
PROMPT = ("请完成任务说明 {input}\\task.md 描述的任务。案例定义见 {input}\\case.json，材料都在 {input} 目录。"
          "任务说明里的 /input、/app/work、/app/output 在本机分别是 {input}、{work}、{output}："
          "工作目录用 {work}，最终结果写入 {output}\\result.json。")
COPY_LIMIT = 3 * 1024 * 1024
RESERVE = 1.0  # CNY that must be left above the floor before a run starts


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def balance():
    """Balance of the DeepSeek account in CNY, or None when it cannot be read. Never prints the key."""
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        return None
    request = urllib.request.Request(BALANCE_URL, headers={"Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
        for info in data.get("balance_infos", []):
            if info.get("currency") == "CNY":
                return float(info["total_balance"])
    except Exception:  # noqa: BLE001 - the trial goes on without a reading
        return None
    return None


def floor():
    """The balance below which no model call may be made (decision D7), or None when no cap is set."""
    if not os.path.isfile(BUDGET):
        return None
    with open(BUDGET, encoding="utf-8") as handle:
        return float(json.load(handle)["floor"])


def harness_command():
    """node and the entry script of dsh, so that no shell has to quote the arguments."""
    override = os.environ.get("DSH_BIN_JS")
    node = shutil.which("node")
    launcher = shutil.which("dsh")
    script = override or (os.path.join(os.path.dirname(launcher), "node_modules", "@deepseek-ai", "dsh", "lib",
                                       "bin.js") if launcher else None)
    if not node or not script or not os.path.isfile(script):
        raise SystemExit("run_trial: node or the dsh entry script was not found; set DSH_BIN_JS")
    return [node, script]


def skill_fingerprint(skill=SKILL):
    """SHA-256 over the names and bytes of every file of the Skill, to tell which version a run used."""
    digest = hashlib.sha256()
    count = 0
    for folder, dirs, files in os.walk(skill):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            path = os.path.join(folder, name)
            digest.update(os.path.relpath(path, skill).replace("\\", "/").encode("utf-8"))
            with open(path, "rb") as handle:
                digest.update(handle.read())
            count += 1
    return digest.hexdigest(), count


def copy_tree_limited(source, target, skipped, prefix):
    """Copy a folder, leaving out files over COPY_LIMIT and naming them in `skipped`."""
    if not os.path.isdir(source):
        return 0
    copied = 0
    for folder, dirs, files in os.walk(source):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, source)
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size > COPY_LIMIT:
                skipped.append({"file": prefix + "/" + relative.replace("\\", "/"), "bytes": size})
                continue
            destination = os.path.join(target, relative)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copy2(path, destination)
            copied += 1
    return copied


def kill_tree(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


def cpu_load():
    """Processor load of the whole machine in percent, or None. Other work on the machine slows a run down."""
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-Command",
                               "(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average"],
                              capture_output=True, text=True, timeout=30)
        return round(float(done.stdout.strip()))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main():
    parser = argparse.ArgumentParser(description="Run one agent trial on the local DeepSeek Harness.")
    parser.add_argument("--case", help="folder name under ops/trial_cases (or label when --case-dir is given)")
    parser.add_argument("--case-dir", help="explicit folder containing case.json, task.md and input materials")
    parser.add_argument("--arm", required=True, choices=["skill", "baseline"])
    parser.add_argument("--name", help="run name, default <case>-<arm>")
    parser.add_argument("--max-seconds", type=int, default=900)
    parser.add_argument("--max-requests", type=int, default=64)
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--prompt", help="task text, default the standard trial prompt; may use {input}, {work}, "
                                         "{output} and {skills}")
    parser.add_argument("--keep-temp", action="store_true", help="leave the trial folder in the temp directory")
    parser.add_argument("--skill-dir", help="install this folder as the Skill instead of weekly-skill/, to run "
                                            "another package on the same case; it is installed under the same "
                                            "name, weekly-skill, as the platform does")
    parser.add_argument("--records", help="folder that takes the record of the run, default trials/. Runs of "
                                          "other packages belong elsewhere, so that trial_report does not "
                                          "count them as runs of this Skill")
    parser.add_argument("--provider", choices=["deepseek", "openai-compat"], default="deepseek",
                        help="LLM provider route: default deepseek, or openai-compat for an OpenAI-compatible gateway")
    parser.add_argument("--base-url", help="base URL for --provider openai-compat (e.g. https://host/v1)")
    parser.add_argument("--model", help="model id (required for --provider openai-compat; default deepseek-flash)")
    parser.add_argument("--api-key-env", default="TRIAL_API_KEY",
                        help="environment variable holding the API key for --provider openai-compat")
    parser.add_argument("--permission-mode", choices=["workspace-write", "danger-full-access"],
                        default="workspace-write",
                        help="dsh permission preset (default workspace-write; use danger-full-access when host "
                             "headless console prevents Windows restricted-token powershell DLL init)")
    args = parser.parse_args()

    skill = os.path.abspath(args.skill_dir) if args.skill_dir else SKILL
    if args.arm == "skill" and not os.path.isfile(os.path.join(skill, "SKILL.md")):
        print("run_trial: no SKILL.md in %s" % skill)
        return 2
    if args.provider == "openai-compat":
        if not args.base_url or not args.model:
            print("run_trial: --provider openai-compat requires --base-url and --model")
            return 2
        if not os.environ.get(args.api_key_env):
            print("run_trial: environment variable %s is not set" % args.api_key_env)
            return 2
    runs = os.path.abspath(args.records) if args.records else RUNS
    if args.case_dir:
        case_dir = os.path.abspath(args.case_dir)
        if not os.path.isdir(case_dir) or not os.path.isfile(os.path.join(case_dir, "case.json")):
            print("run_trial: --case-dir %s must contain case.json" % case_dir)
            return 2
        parent_name = os.path.basename(os.path.dirname(case_dir))
        base_name = os.path.basename(case_dir)
        case_label = args.case or (parent_name if base_name.lower() == "case" else base_name)
        meta = {"title": case_label, "raw_dir": True}
    elif args.case:
        case_label = args.case
        case_dir = os.path.join(CASES, args.case)
        if not os.path.isfile(os.path.join(case_dir, "meta.json")):
            print("run_trial: no case %s under ops/trial_cases" % args.case)
            return 2
        with open(os.path.join(case_dir, "meta.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
    else:
        print("run_trial: specify either --case or --case-dir")
        return 2
    name = args.name or "%s-%s" % (case_label, args.arm)

    limit = floor() if args.provider == "deepseek" else None
    before = balance() if args.provider == "deepseek" else None
    if limit is not None:
        if before is None:
            print("run_trial: a spending cap is set in trials/budget.json but the balance cannot be read")
            return 2
        if before < limit + RESERVE:
            print("run_trial: balance %.2f is within %.2f of the floor %.2f; no run started" % (before, RESERVE, limit))
            return 2

    base = os.path.join(tempfile.gettempdir(), "lt-trials", name)
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    # The Windows sandbox of the harness labels the work folder, which needs full control, not only Modify.
    subprocess.run(["icacls", base, "/grant", "%s:(OI)(CI)F" % os.environ.get("USERNAME", "")], capture_output=True)
    root = os.path.join(base, "r")
    harness = os.path.join(base, "h")
    paths = {"input": os.path.join(root, "input"), "work": os.path.join(root, "app", "work"),
             "output": os.path.join(root, "app", "output"), "skills": os.path.join(root, "skills")}
    for folder in paths.values():
        os.makedirs(folder)
    for folder in ("agents-home", "bin", "sessions", "tmp"):
        os.makedirs(os.path.join(harness, folder))
    if meta.get("raw_dir"):
        for entry in sorted(os.listdir(case_dir)):
            src = os.path.join(case_dir, entry)
            if os.path.isfile(src) and entry != "meta.json":
                shutil.copy2(src, os.path.join(paths["input"], entry))
    else:
        for material in meta["materials"]:
            shutil.copy2(os.path.join(case_dir, material), os.path.join(paths["input"], material))
        shutil.copy2(os.path.join(ROOT, meta["paper"]), os.path.join(paths["input"], "paper.pdf"))
    if args.arm == "skill":
        shutil.copytree(skill, os.path.join(paths["skills"], "weekly-skill"),
                        ignore=shutil.ignore_patterns("__pycache__"))
    with open(os.path.join(harness, "bin", "python3.cmd"), "w", encoding="ascii", newline="\r\n") as handle:
        handle.write('@echo off\n"%s" %%*\n' % sys.executable)
    patch = os.path.join(harness, "trial.patch.yml")
    skill_dirs = "['%s']" % paths["skills"] if args.arm == "skill" else "[]"
    endpoint = args.base_url.rstrip("/") if args.provider == "openai-compat" else MESSAGES_ENDPOINT
    model_name = args.model or "deepseek-flash"
    with open(patch, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("- id: skill-filesystem\n  config:\n    includeDefaultRoots: false\n"
                     "    customSkillDirs: %s\n" % skill_dirs)
        if args.provider == "openai-compat":
            handle.write(
                "- id: llm-pi-ai\n"
                "  config:\n"
                "    providers:\n"
                "      custom-gateway:\n"
                "        apiKeyEnv: %s\n"
                "        api: openai-completions\n"
                "        baseURL: '%s'\n"
                "        defaultContextWindow: 131072\n"
                "        defaultMaxTokens: %d\n"
                "        compat:\n"
                "          supportsStore: false\n"
                "          supportsDeveloperRole: false\n"
                "          maxTokensField: max_tokens\n"
                "        models:\n"
                "          - id: '%s'\n"
                "            maxTokens: %d\n"
                "- id: agent-default-model\n"
                "  config:\n"
                "    provider: custom-gateway\n"
                "    model: '%s'\n"
                % (args.api_key_env, endpoint, args.max_tokens, model_name, args.max_tokens, model_name))
        else:
            handle.write("- id: llm-deepseek\n  config:\n    maxTokens: %d\n" % args.max_tokens)
        handle.write("- id: session-persistence-jsonl\n  config:\n    root: '%s'\n"
                     % os.path.join(harness, "sessions"))

    env = dict(os.environ)
    env["LT_INPUT_DIR"] = paths["input"]
    env["LT_WORK_DIR"] = paths["work"]
    env["LT_OUTPUT_DIR"] = paths["output"]
    if args.provider == "deepseek":
        env["DEEPSEEK_BASE_URL"] = MESSAGES_ENDPOINT
    env["DSH_AGENTS_HOME"] = os.path.join(harness, "agents-home")
    # The sandbox labels a folder of its own under the temp directory, so that needs full control as well.
    env["TEMP"] = env["TMP"] = os.path.join(harness, "tmp")
    env["PATH"] = os.path.join(harness, "bin") + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    prompt = (args.prompt or PROMPT).format(**paths)
    fingerprint, skill_files = skill_fingerprint(skill)
    record = {
        "name": name, "case": case_label, "arm": args.arm, "case_title": meta.get("title"),
        "provider": args.provider, "model": model_name,
        "prompt": prompt, "limits": {"seconds": args.max_seconds, "requests": args.max_requests,
                                     "tokens_per_response": args.max_tokens},
        "skill": {"sha256": fingerprint, "files": skill_files,
                  "from": "weekly-skill" if skill == SKILL else os.path.relpath(skill, ROOT).replace("\\", "/")}
        if args.arm == "skill" else None,
        "environment": {
            "platform": sys.platform, "shell_tool": "Windows PowerShell 5.1 (the platform uses bash)",
            "python3": "shim that starts " + os.path.basename(sys.executable),
            "paths": "input, app\\work, app\\output and skills under %s; named in the prompt and in LT_*_DIR; "
                     "the agent starts in app, sandbox mode %s" % (root, args.permission_mode),
            "skills_visible": "weekly-skill and the harness's own diagnose-windows-sandbox-acl"
                              if args.arm == "skill" else "only the harness's own diagnose-windows-sandbox-acl",
            "endpoint": endpoint,
        },
        "started_at": now(), "balance_before": before, "cpu_load_start": cpu_load(),
    }
    out_dir = os.path.join(runs, name)
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir)
    events_path = os.path.join(out_dir, "events.jsonl")
    stderr_path = os.path.join(out_dir, "stderr.txt")

    state = {"requests": 0, "stop": None, "usage": {}, "final": None, "session": None, "tools": {},
             "tool_errors": 0}
    version = subprocess.run(harness_command() + ["--version"], capture_output=True, text=True, env=env)
    record["environment"]["dsh"] = version.stdout.strip()
    # --patch is a flag of the launcher and has to come before the first flag of the headless app.
    command = harness_command() + ["headless", "--patch", patch, "--json",
                                   "--permission-mode", args.permission_mode, "--approval-policy", "never", "-"]
    started = time.time()
    with open(stderr_path, "wb") as errors:
        # The agent starts in <trial>\app, so that the sandbox lets it write both app\work and app\output.
        # A second writable folder given with --add-dir stayed read-only in the smoke test.
        process = subprocess.Popen(command, cwd=os.path.dirname(paths["work"]), env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=errors)
        process.stdin.write(prompt.encode("utf-8"))
        process.stdin.close()

        def watchdog():
            checked = time.time()
            while process.poll() is None:
                time.sleep(1)
                if time.time() - started > args.max_seconds and state["stop"] is None:
                    state["stop"] = "stopped by the trial: %d seconds used" % args.max_seconds
                    kill_tree(process.pid)
                    return
                if limit is not None and time.time() - checked > 60:
                    checked = time.time()
                    current = balance()
                    if current is not None and current < limit and state["stop"] is None:
                        state["stop"] = "stopped by the trial: balance %.2f fell below the floor %.2f" % (
                            current, limit)
                        kill_tree(process.pid)
                        return

        guard = threading.Thread(target=watchdog, daemon=True)
        guard.start()
        # events.jsonl is the stream of the harness as it is. It carries no times, so timeline.tsv notes
        # when each event arrived: seconds since the start, type, and the phase, tool or status.
        with open(events_path, "wb") as events, \
                open(os.path.join(out_dir, "timeline.tsv"), "w", encoding="utf-8", newline="\n") as timeline:
            for raw in process.stdout:
                events.write(raw)
                events.flush()
                try:
                    event = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                kind = event.get("type")
                timeline.write("%.1f\t%s\t%s\n" % (time.time() - started, kind, event.get("phase") or event.get(
                    "tool") or event.get("status") or ""))
                if kind == "session":
                    state["session"] = event.get("sessionId")
                elif kind == "status" and event.get("phase") == "step_start":
                    state["requests"] += 1
                    if state["requests"] > args.max_requests and state["stop"] is None:
                        state["requests"] -= 1
                        state["stop"] = "stopped by the trial: %d model requests used" % args.max_requests
                        kill_tree(process.pid)
                        break
                elif kind == "status" and event.get("phase") == "step_end":
                    for key, value in (event.get("usage") or {}).items():
                        if isinstance(value, (int, float)):
                            state["usage"][key] = state["usage"].get(key, 0) + value
                elif kind == "final":
                    state["final"] = event
                elif kind == "tool_call":
                    tool = str(event.get("tool") or "?")
                    state["tools"][tool] = state["tools"].get(tool, 0) + 1
                elif kind == "tool_result" and event.get("status") == "error":
                    state["tool_errors"] += 1
        process.wait()
        guard.join(timeout=5)
    seconds = time.time() - started
    final = state["final"] or {}
    reason = final.get("reason") or {}
    record.update({
        "ended_at": now(), "wall_seconds": round(seconds, 1), "cpu_load_end": cpu_load(),
        "requests": state["requests"],
        "usage": state["usage"], "tool_calls": state["tools"], "tool_errors": state["tool_errors"],
        "session": state["session"], "exit_code": process.returncode,
        "stop": state["stop"] or ("agent finished" if reason.get("kind") == "completed"
                                  else "harness ended: %s" % json.dumps(reason, ensure_ascii=False)),
        "final_text": final.get("text"),
        "result_json_exists": os.path.isfile(os.path.join(paths["output"], "result.json")),
    })
    skipped = []
    record["copied"] = {
        "output": copy_tree_limited(paths["output"], os.path.join(out_dir, "output"), skipped, "output"),
        "work": copy_tree_limited(paths["work"], os.path.join(out_dir, "work"), skipped, "work"),
        "session": copy_tree_limited(os.path.join(harness, "sessions"), os.path.join(out_dir, "session"),
                                     skipped, "session"),
    }
    record["not_copied"] = skipped
    if args.provider == "deepseek":
        time.sleep(3)  # the balance lags behind the last request
        after = balance()
    else:
        after = None
    record["balance_after"] = after
    record["cost_cny"] = round(before - after, 4) if before is not None and after is not None else None
    with open(os.path.join(out_dir, "run.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    if not args.keep_temp:
        shutil.rmtree(base, ignore_errors=True)
    print("%s: %s | %.0f s | %d requests | result.json %s | cost CNY %s | balance %s" % (
        name, record["stop"], record["wall_seconds"], record["requests"],
        "present" if record["result_json_exists"] else "absent", record["cost_cny"], after))
    print("TRIAL_DONE %s" % name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
