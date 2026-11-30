"""Folders, the state file, timing and the translation files of a run."""
import json
import os
import re
import sys
import time

from .assemble import atomic_write, write_json

DEFAULT_INPUT = "/input"
DEFAULT_WORK = "/app/work"
DEFAULT_OUTPUT = "/app/output"
RUN_BUDGET_SECONDS = 900
START_OFFSET_SECONDS = 40          # the run began before the first script call
SOFT_STOP_SECONDS = 560            # stop taking new batches
HARD_STOP_SECONDS = 700            # finalize at once

_HEADER_RE = re.compile(
    r"^\s*(?:@@+|#{1,6}|\[|\u3010|<)?\s*(?P<id>P\d{3,5})\s*(?:\]|\u3011|>)?\s*(?P<rest>.*)$")
_NOTE_RE = re.compile(
    r"^\s*@@\s*(?P<type>note|uncertain|ack|skip|\u6ce8|\u5b58\u7591|\u786e\u8ba4|\u8df3\u8fc7)\s*[:\uff1a]?\s*"
    r"(?P<id>P\d{3,5})\s*[:\uff1a]?\s*(?P<text>.*)$", re.I)
_NOTE_TYPES = {"note": "note", "uncertain": "uncertain", "ack": "ack", "skip": "skip",
               "\u6ce8": "note", "\u5b58\u7591": "uncertain", "\u786e\u8ba4": "ack", "\u8df3\u8fc7": "skip"}


def _usable(folder):
    """True when the folder exists or can be created, and files can be written into it."""
    try:
        os.makedirs(folder, exist_ok=True)
        probe = os.path.join(folder, ".lt_write_test")
        with open(probe, "w") as handle:
            handle.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def resolve_dirs(args, for_prepare=True):
    """Decide the input, work and output folders. Arguments win over environment variables and defaults."""
    env = os.environ
    cwd = os.getcwd()
    notes = []
    input_dir = getattr(args, "input", None) or env.get("LT_INPUT_DIR")
    if not input_dir:
        if os.path.isdir(DEFAULT_INPUT):
            input_dir = DEFAULT_INPUT
        elif os.path.isfile(os.path.join(cwd, "case.json")):
            input_dir = cwd
        elif os.path.isdir(os.path.join(cwd, "input")):
            input_dir = os.path.join(cwd, "input")
        else:
            input_dir = cwd
    work_dir = getattr(args, "work", None) or env.get("LT_WORK_DIR")
    if not work_dir:
        if os.path.isfile(os.path.join(DEFAULT_WORK, "state.json")) or (for_prepare and os.path.isdir("/app")):
            work_dir = DEFAULT_WORK
        elif os.path.isfile(os.path.join(cwd, "lt_work", "state.json")) or for_prepare:
            work_dir = os.path.join(cwd, "lt_work")
        elif os.path.isfile(os.path.join(cwd, "state.json")):
            work_dir = cwd
        else:
            work_dir = DEFAULT_WORK
    output_dir = getattr(args, "output", None) or env.get("LT_OUTPUT_DIR")
    if not output_dir:
        output_dir = DEFAULT_OUTPUT if os.path.isdir("/app") else os.path.join(cwd, "lt_output")
    if for_prepare:
        if not _usable(work_dir):
            fallback = os.path.join(cwd, "lt_work")
            notes.append("工作目录 %s 不可写，改用 %s" % (work_dir, fallback))
            work_dir = fallback
            _usable(work_dir)
        if not _usable(output_dir):
            fallback = os.path.join(work_dir, "output")
            notes.append("输出目录 %s 不可写，结果改存 %s；如有权限请把 result.json 复制到要求的目录" % (output_dir, fallback))
            output_dir = fallback
            _usable(output_dir)
    return os.path.abspath(input_dir), os.path.abspath(work_dir), os.path.abspath(output_dir), notes


def state_path(work_dir):
    return os.path.join(work_dir, "state.json")


def load_state(work_dir):
    path = state_path(work_dir)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save_state(state):
    write_json(state_path(state["work_dir"]), state)


def elapsed(state):
    """Seconds since the run began, counting the time before the first script call."""
    return int(time.time() - state["t0"]) + START_OFFSET_SECONDS


def record(state, action, detail):
    state.setdefault("changes", []).append({
        "time": time.strftime("%H:%M:%S"), "elapsed_s": elapsed(state), "action": action, "detail": detail})


def load_segments(work_dir):
    with open(os.path.join(work_dir, "segments.json"), encoding="utf-8") as handle:
        return json.load(handle)


def python_command():
    return "python" if os.name == "nt" else "python3"


def script_command(sub):
    script = os.path.abspath(sys.argv[0]).replace("\\", "/")
    return '%s "%s" %s' % (python_command(), script, sub)


def show(path):
    return path.replace("\\", "/")


def translation_files(work_dir):
    """Translation files in the order they apply: batches first, then fixes, each by name."""
    folder = os.path.join(work_dir, "tr")
    if not os.path.isdir(folder):
        return []
    names = [n for n in os.listdir(folder) if n.lower().endswith((".txt", ".md"))]
    batches = sorted(n for n in names if not n.lower().startswith("fix"))
    fixes = sorted(n for n in names if n.lower().startswith("fix"))
    return [os.path.join(folder, n) for n in batches + fixes]


def parse_translation_text(text):
    """Read `@@ P012` blocks. Returns (translations, notes, order of ids)."""
    translations = {}
    notes = {}
    order = []
    current = None
    buffer = []

    def flush():
        if current is not None:
            body = "\n".join(buffer).strip()
            body = re.sub(r"\n{3,}", "\n\n", body)
            if body:
                translations[current] = body
                if current not in order:
                    order.append(current)

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("====="):
            continue
        note = _NOTE_RE.match(line)
        if note:
            kind = _NOTE_TYPES.get(note.group("type").lower(), "note")
            notes.setdefault(note.group("id"), []).append({"type": kind, "text": note.group("text").strip()})
            continue
        header = _HEADER_RE.match(line) if (stripped.startswith(("@@", "#", "[", "\u3010", "<")) or
                                            re.match(r"^P\d{3,5}\s*([|\uff5c:\uff1a\u3014]|$)", stripped)) else None
        if header:
            flush()
            current = header.group("id")
            buffer = []
            rest = header.group("rest").strip()
            # What follows the ID on the same line is a copied annotation, unless it is plain text.
            if rest and not rest.startswith(("|", "\uff5c", "\u3014", "(", "\uff08", "[", "\u3010", ":", "\uff1a",
                                             "-", "\u2014", "\u00b7")):
                buffer.append(rest)
            continue
        if current is not None:
            buffer.append(line)
    flush()
    return translations, notes, order


def load_translations(work_dir):
    """All translations and notes written so far. A later file overrides an earlier one."""
    translations = {}
    notes = {}
    per_file = []
    for path in translation_files(work_dir):
        try:
            with open(path, "rb") as handle:
                text = handle.read().decode("utf-8-sig", "replace")
        except OSError:
            continue
        found, found_notes, order = parse_translation_text(text)
        translations.update(found)
        for sid, items in found_notes.items():
            notes.setdefault(sid, []).extend(items)
        per_file.append({"file": os.path.basename(path), "ids": order,
                         "notes": [(sid, item["type"]) for sid, items in found_notes.items() for item in items]})
    return translations, notes, per_file


def write_text(path, text):
    atomic_write(path, text)
