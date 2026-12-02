"""Compare the agent trials under trials/: the agent with the Skill against the same agent without it.

Every run is measured the same way, whatever wrote its result.json:
  1. The reference is the paragraph list `lt.py prepare` gives the case's paper, limited to the range
     the task asks for (`measure_scope` in ops/trial_cases/<case>/meta.json).
  2. The paragraph pairs of the run are read from its result.json: the array whose items hold a source
     text and a translation. A reference paragraph counts as covered when the source texts of the run
     contain at least 60 % of it. A run that gives translations without source texts is aligned by
     order and length instead, and the table says so.
  3. Coverage, kept protected tokens (numbers, citation markers, figure, table and equation labels,
     formulas, links) and glossary terms are counted with the Skill's own rules (`lt_check`)
     against the glossary of the case. A paragraph that is not covered loses all
     of its tokens and terms.

The numbers say how complete and how literal a result is. They do not judge fluency or meaning.

Usage:
  python -B ops/trial_report.py              table as text
  python -B ops/trial_report.py --markdown   tables as Markdown
  python -B ops/trial_report.py --write docs/reports/trials.md
  python -B ops/trial_report.py --lang zh --write weekly-skill/eval/EVALUATION.md
                                             put the tables into a document, between its marker lines

Prints TRIALS_COMPARED when every case under ops/trial_cases has a measured run of both arms.
With --require-skill 1.1.0 every case also needs a finished run of the Skill at that version.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "weekly-skill", "scripts")
LT = os.path.join(SCRIPTS, "lt.py")
CASES = os.path.join(ROOT, "ops", "trial_cases")
RUNS = os.path.join(ROOT, "trials")
SCRATCH = os.path.join(ROOT, ".tmp", "trial-measure")
sys.path.insert(0, SCRIPTS)

import lt_check as invariants  # noqa: E402
import lt_check as terms  # noqa: E402
import lt_text as aligner  # noqa: E402

# CNY per million tokens of deepseek-flash, read on api-docs.deepseek.com/zh-cn/quick_start/pricing
# on 2026-11-30. Peak hours are Monday to Friday 9:00-12:00 and 14:00-18:00 Beijing time.
PRICES = {"off_peak": {"miss": 1.0, "hit": 0.02, "out": 4.0}, "peak": {"miss": 2.0, "hit": 0.04, "out": 8.0}}
STRICT_KINDS = ("number", "citation", "ref", "formula", "link")
REQUEST_BUDGET, SECOND_BUDGET = 64, 900   # the budget of one run on the platform
COVER = 0.6
CJK = re.compile(r"[\u4e00-\u9fff]")
TARGET_FIELD = re.compile(r"transl|target|(?:^|_)zh(?:$|_)|chinese|\u8bd1", re.I)
SOURCE_FIELD = re.compile(r"source|origin|(?:^|_)src(?:$|_)|(?:^|_)en(?:$|_)|english|\u539f\u6587", re.I)
WORD = re.compile(r"[A-Za-z]{3,}")
MARK_START = "<!-- TABLES:START -->"
MARK_END = "<!-- TABLES:END -->"


def read_json(path):
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def norm(text):
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def shingles(text, size=8):
    if len(text) <= size:
        return {text} if text else set()
    return {text[i:i + size] for i in range(len(text) - size + 1)}


def cjk_share(text):
    letters = re.findall(r"[A-Za-z\u4e00-\u9fff]", text)
    return len(CJK.findall(text)) / float(len(letters)) if letters else 0.0


# --- reference -----------------------------------------------------------------------------------

def reference(case):
    """Paragraphs the task asks for, and the glossary of the case, from a fresh `lt.py prepare`."""
    case_dir = os.path.join(CASES, case)
    meta = read_json(os.path.join(case_dir, "meta.json"))
    base = os.path.join(SCRATCH, case)
    shutil.rmtree(base, ignore_errors=True)
    folders = [os.path.join(base, name) for name in ("input", "work", "output")]
    os.makedirs(folders[0])
    for material in meta["materials"]:
        shutil.copy2(os.path.join(case_dir, material), os.path.join(folders[0], material))
    shutil.copy2(os.path.join(ROOT, meta["paper"]), os.path.join(folders[0], "paper.pdf"))
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    for key in ("LT_INPUT_DIR", "LT_WORK_DIR", "LT_OUTPUT_DIR"):
        env.pop(key, None)
    where = ["--input", folders[0], "--work", folders[1], "--output", folders[2]]
    steps = [["prepare"]] + ([["scope"] + meta["measure_scope"]] if meta.get("measure_scope") else [])
    for step in steps:
        done = subprocess.run([sys.executable, "-B", LT] + step + where, capture_output=True, env=env, timeout=180)
        if done.returncode != 0:
            raise SystemExit("trial_report: lt.py %s failed for case %s:\n%s" % (
                step[0], case, done.stdout.decode("utf-8", "replace")[-1500:]))
    state = read_json(os.path.join(folders[1], "state.json"))
    segments = read_json(os.path.join(folders[1], "segments.json"))["segments"]
    wanted = state.get("scope", {}).get("ids")
    chosen = [s for s in segments if s.get("translate") and (wanted is None or s["id"] in set(wanted))]
    glossary = []
    for material in meta["materials"]:
        if "glossary" in material.lower():
            glossary = terms.load_glossary_file(os.path.join(case_dir, material))
    case_json = read_json(os.path.join(case_dir, "case.json"))
    return {"meta": meta, "segments": chosen, "glossary": glossary, "case": case_json}


# --- pairs of a run ------------------------------------------------------------------------------

def _pair_of(item):
    """(source text, translation) of one array item, or None when it holds no translation."""
    if not isinstance(item, dict):
        return None
    strings = [(key, value) for key, value in item.items() if isinstance(value, str) and value.strip()]
    # A field named as a translation is one, also when it holds no Chinese: a line of notation is
    # the same in both languages. Otherwise the translation is the string with the most Chinese
    # characters; the share of Chinese is no test, because a paragraph of names keeps its Latin letters.
    named = [(key, value) for key, value in strings if TARGET_FIELD.search(key)]
    target = max(named, key=lambda pair: len(pair[1])) if named else None
    if target is None:
        for key, value in strings:
            count = len(CJK.findall(value))
            if count and (target is None or count > len(CJK.findall(target[1]))):
                target = (key, value)
    if target is None:
        return None
    named = [(key, value) for key, value in strings
             if key != target[0] and SOURCE_FIELD.search(key) and not TARGET_FIELD.search(key)]
    if named:
        return max(named, key=lambda pair: len(pair[1]))[1], target[1]
    source = ""
    for key, value in strings:
        if key != target[0] and cjk_share(value) < 0.1 and len(norm(value)) >= 3 and len(value) > len(source):
            # Skip short labels such as an ID, a kind or a page reference.
            if re.match(r"^(?:[A-Za-z]{0,3}\d{1,5}|p\.?\s*\d+.*|[a-z_]{3,16})$", value.strip()) and len(value) < 24:
                continue
            source = value
    return source, target[1]


def _sibling_pairs(item):
    """Further pairs inside one item, such as a heading next to its translation: section and section_zh."""
    strings = [(key, value) for key, value in item.items() if isinstance(value, str) and value.strip()]
    pairs = []
    for key, value in strings:
        if CJK.search(value) or len(norm(value)) < 3:
            continue
        for other, text in strings:
            if other != key and CJK.search(text) and (other.startswith(key) or other.endswith(key)):
                pairs.append((value, text))
    return pairs


def _walk(value, depth=0):
    """Every array and every object of the result, down to a few levels."""
    if depth > 4:
        return
    if isinstance(value, list):
        yield value
        for item in value[:400]:
            if isinstance(item, (list, dict)):
                for found in _walk(item, depth + 1):
                    yield found
    elif isinstance(value, dict):
        yield value
        for inner in value.values():
            if isinstance(inner, (list, dict)):
                for found in _walk(inner, depth + 1):
                    yield found


def pairs_of(result):
    """Paragraph pairs of a result.json, and how they were found.

    Every place of the result that pairs a source text with a translation counts: the paragraph list,
    a list of captions, a heading kept as a field of its paragraph, and an object that maps source
    headings to translated ones. The matching against the reference decides which pairs are used.
    """
    pooled = []
    best = []
    for node in _walk(result):
        if isinstance(node, list):
            pairs = [pair for pair in (_pair_of(item) for item in node) if pair]
            # The array with the most translated text is the paragraph list.
            if sum(len(target) for _, target in pairs) > sum(len(target) for _, target in best):
                best = pairs
            pooled.extend(pair for pair in pairs if pair[0])
            for item in node:
                if isinstance(item, dict):
                    pooled.extend(_sibling_pairs(item))
        else:
            # An object such as {"1 Introduction": "1 引言"}: its keys are source text, not field names.
            mapped = [(key, value) for key, value in node.items()
                      if isinstance(value, str) and CJK.search(value) and not CJK.search(key)
                      and len(norm(key)) >= 3 and (" " in key.strip() or key[:1].isupper())]
            if len(mapped) >= 2:
                pooled.extend(mapped)
    if pooled and sum(1 for source, _ in best if source) >= max(1, len(best) // 2):
        seen = set()
        unique = [pair for pair in pooled if not (pair in seen or seen.add(pair))]
        return unique, "source texts of the result"
    longest = ""
    for value in (result.values() if isinstance(result, dict) else []):
        if isinstance(value, str) and cjk_share(value) >= 0.3 and len(value) > len(longest):
            longest = value
    if best and sum(len(target) for _, target in best) >= len(longest):
        return [("", target) for _, target in best], "order and length (the result gives no source text)"
    if longest:
        pieces = [piece.strip() for piece in re.split(r"\n\s*\n", longest) if piece.strip()]
        return [("", piece) for piece in pieces], "order and length (the result gives one translation string)"
    return [], "no translation found"


def match(segments, pairs):
    """Translation text for each reference paragraph, or None. Returns {id: text}."""
    found = {}
    if pairs and not any(source for source, _ in pairs):
        beads = aligner.align([s["text"] for s in segments], [target for _, target in pairs])["beads"]
        for bead in beads:
            joined = "\n".join(pairs[j - 1][1] for j in bead["tgt"])
            for i in bead["src"]:
                if joined:
                    found[segments[i - 1]["id"]] = joined
        return found
    items = [(norm(source), target) for source, target in pairs if source]
    item_shingles = [shingles(text) for text, _ in items]
    for segment in segments:
        text = norm(segment["text"])
        mine = shingles(text)
        if not mine:
            continue
        linked = []
        union = set()
        for (item, target), theirs in zip(items, item_shingles):
            common = mine & theirs
            if not common:
                continue
            inside = len(common) / float(len(mine))      # share of the paragraph found in the item
            of_item = len(common) / float(len(theirs))   # share of the item that lies in the paragraph
            if len(text) < 40:
                hit = item == text or item.startswith(text) or item.endswith(text) or (
                    inside >= COVER and len(item) <= 2 * len(text) + 10)
            else:
                hit = inside >= COVER or (of_item >= COVER and len(item) >= 20)
            if hit:
                linked.append(target)
                union |= common
        if linked and len(union) / float(len(mine)) >= COVER:
            found[segment["id"]] = "\n".join(linked)
    return found


# --- measures ------------------------------------------------------------------------------------

def measure(ref, mapping):
    segments = ref["segments"]
    matcher = terms.Matcher(ref["glossary"]) if ref["glossary"] else None
    totals = {"paragraphs": len(segments), "covered": 0, "strict": 0, "strict_kept": 0, "other": 0, "other_kept": 0,
              "term_pairs": 0, "term_ok": 0, "characters": sum(len(s["text"]) for s in segments),
              "characters_covered": 0, "uncovered": []}
    for segment in segments:
        translation = mapping.get(segment["id"])
        found = matcher.find(segment["text"]) if matcher else []
        tokens = invariants.extract(segment["text"])
        strict = [t for t in tokens if t["kind"] in STRICT_KINDS]
        other = [t for t in tokens if t["kind"] not in STRICT_KINDS]
        totals["strict"] += len(strict)
        totals["other"] += len(other)
        totals["term_pairs"] += len(found)
        if translation and not CJK.search(translation) and len(WORD.findall(segment["text"])) >= 6:
            translation = None   # a paragraph of running text that was copied, not translated
        if not translation:
            totals["uncovered"].append(segment["id"])
            continue
        totals["covered"] += 1
        totals["characters_covered"] += len(segment["text"])
        findings = invariants.compare(tokens, translation, [entry["source"] for entry, _ in found],
                                      source_text=segment["text"])
        lost_strict = sum(1 for f in findings if f["kind"] in STRICT_KINDS)
        lost_other = sum(1 for f in findings if f["kind"] not in STRICT_KINDS
                         and f["kind"] not in ("unit", "number_added"))
        totals["strict_kept"] += max(0, len(strict) - lost_strict)
        totals["other_kept"] += max(0, len(other) - lost_other)
        totals["term_ok"] += sum(1 for entry, _ in found if terms.target_present(entry["target"], translation))
    return totals


def contract_check(ref, result):
    """How many fields of the output contract the result fills, and whether case_id is right."""
    contract = ref["case"].get("output_contract") or {}
    if not isinstance(result, dict):
        return {"fields": len(contract), "filled": 0, "case_id": False}
    filled = sum(1 for field in contract if result.get(field) not in (None, "", [], {}))
    return {"fields": len(contract), "filled": filled, "case_id": result.get("case_id") == ref["case"].get("case_id")}


def cost_of(run):
    if run.get("provider") not in (None, "deepseek"):
        return None, None
    usage = run.get("usage") or {}
    try:
        start = datetime.datetime.fromisoformat(run["started_at"]).astimezone(
            datetime.timezone(datetime.timedelta(hours=8)))
    except (KeyError, ValueError):
        return None, None
    peak = start.weekday() < 5 and (9 <= start.hour < 12 or 14 <= start.hour < 18)
    price = PRICES["peak" if peak else "off_peak"]
    cost = (usage.get("inputTokens", 0) * price["miss"] + usage.get("cacheReadTokens", 0) * price["hit"] +
            usage.get("cacheWriteTokens", 0) * price["miss"] + usage.get("outputTokens", 0) * price["out"]) / 1e6
    return round(cost, 3), "peak" if peak else "off-peak"


def first_finalize(folder):
    """Number of the model request that first ran `lt.py finalize`, or None. Read from events.jsonl."""
    path = os.path.join(folder, "events.jsonl")
    if not os.path.isfile(path):
        return None
    step = 0
    with open(path, encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if event.get("type") == "status" and event.get("phase") == "step_start":
                step += 1
            elif event.get("type") == "tool_call":
                command = str((event.get("input") or {}).get("command") or "")
                if "lt.py" in command and re.search(r"\bfinalize\b", command):
                    return step
    return None


def examine(folder, references):
    run = read_json(os.path.join(folder, "run.json"))
    case = run["case"]
    if case not in references:
        references[case] = reference(case)
    ref = references[case]
    row = {"run": run["name"], "case": case, "arm": run["arm"], "stop": run.get("stop"),
           "model": run.get("model") or "deepseek-flash",
           "seconds": run.get("wall_seconds"), "requests": run.get("requests"), "usage": run.get("usage") or {},
           "tool_errors": run.get("tool_errors"), "started_at": run.get("started_at"),
           "skill_loaded": bool((run.get("tool_calls") or {}).get("skill")),
           "skill_version": ((run.get("skill") or {}).get("sha256") or "")[:8] or None,
           "load": (run.get("cpu_load_start"), run.get("cpu_load_end")),
           "first_finalize": first_finalize(folder)}
    row["cost"], row["tariff"] = cost_of(run)
    path = os.path.join(folder, "output", "result.json")
    result = None
    row["result"] = "absent"
    if os.path.isfile(path):
        try:
            result = read_json(path)
            row["result"] = "valid JSON"
        except ValueError:
            row["result"] = "not valid JSON"
    # What the run left in its output folder: the grader of the platform has to take all of it in.
    written = []
    for parent, _, names in os.walk(os.path.join(folder, "output")):
        written.extend(os.path.getsize(os.path.join(parent, name)) for name in names)
    row["output_files"], row["output_bytes"] = len(written), sum(written)
    row["result_bytes"] = os.path.getsize(path) if os.path.isfile(path) else None
    made_by = (result.get("skill_output") or {}).get("skill") if isinstance(result, dict) else None
    row["skill_number"] = made_by.get("version") if isinstance(made_by, dict) else None
    row["contract"] = contract_check(ref, result)
    row["status"] = result.get("status") if isinstance(result, dict) else None
    if isinstance(row["status"], (dict, list)):
        row["status"] = json.dumps(row["status"], ensure_ascii=False)[:60]
    elif isinstance(row["status"], str) and len(row["status"]) > 64:
        row["status"] = row["status"].replace("\n", " ")[:61] + "..."
    pairs, how = pairs_of(result) if isinstance(result, dict) else ([], "no result.json")
    row["pairs"] = len(pairs)
    row["matched_by"] = how
    row["measure"] = measure(ref, match(ref["segments"], pairs))
    row["uncovered"] = row["measure"]["uncovered"]
    row["draft"] = None
    if result is None:
        # A run that was stopped may have left an unfinished result in its work folder. It does not
        # count as delivered, but it shows how far the agent got.
        work = os.path.join(folder, "work")
        drafts = [os.path.join(work, name) for name in (os.listdir(work) if os.path.isdir(work) else [])
                  if name.lower().startswith("result") and name.lower().endswith(".json")]
        for path in sorted(drafts, key=os.path.getsize, reverse=True)[:1]:
            try:
                draft = read_json(path)
            except ValueError:
                continue
            draft_pairs, _ = pairs_of(draft) if isinstance(draft, dict) else ([], "")
            row["draft"] = {"file": "work/" + os.path.basename(path), "contract": contract_check(ref, draft),
                            "measure": measure(ref, match(ref["segments"], draft_pairs))}
    return row


def rate(part, whole):
    if not whole:
        return "0/0"
    # One decimal unless the rate is exactly 0 or 100, so that 321 of 322 does not read as 100 %.
    form = "%d/%d (%.0f%%)" if part in (0, whole) else "%d/%d (%.1f%%)"
    return form % (part, whole, 100.0 * part / whole)


# Labels and phrases of the tables, in English and in Chinese (the documents of the Skill are Chinese).
TEXT = {
    "en": {
        "version": "Skill version (first 8 digits of its SHA-256)", "no_skill": "no Skill installed",
        "model": "model", "cost_na": "external gateway",
        "written": "output folder: files, bytes; of them result.json", "written_value": "%d, %d; %s",
        "started": "started (UTC)", "ended": "how the run ended", "seconds": "seconds",
        "load": "processor load of the machine at start and end, %", "not_recorded": "not recorded",
        "and": "%s and %s", "requests": "model requests",
        "finalize": "model request that first ran finalize", "none": "none",
        "tokens": "tokens: input not cached / cached / output",
        "cost": "cost in CNY, computed from the tokens", "cost_value": "%s at the %s price",
        "peak": "peak", "off-peak": "off-peak", "tool_errors": "tool calls that failed",
        "result": "result.json", "valid JSON": "valid JSON", "absent": "absent",
        "not valid JSON": "not valid JSON",
        "contract": "contract fields filled, case_id right", "yes": "yes", "no": "no",
        "status": "status the result reports",
        "pairs": "source and translation pairs found, matched by",
        "paragraphs": "paragraphs covered", "characters": "source characters covered",
        "strict": "numbers, citations, labels, formulas kept", "other": "acronyms and identifiers kept",
        "terms": "glossary terms rendered as the case requires",
        "draft": "unfinished draft left in the work folder",
        "draft_value": "%s: paragraphs %s, numbers and citations %s, terms %s, contract %d/%d, case_id %s",
        "head": "%s: %s. %d paragraphs, %d characters, %d glossary terms",
        "measure": "Measure", "with": "With the Skill:", "without": "Without the Skill:",
        "left_out": "  %s, reference paragraphs without a translation (%d): %s%s",
    },
    "zh": {
        "version": "Skill 版本（SHA-256 前 8 位）", "no_skill": "未装 Skill",
        "model": "模型", "cost_na": "外部网关",
        "written": "输出目录：文件数，总字节数；其中 result.json", "written_value": "%d，%d；%s",
        "started": "开始时间（UTC）", "ended": "结束方式", "seconds": "用时（秒）",
        "load": "开始与结束时本机处理器负载（%）", "not_recorded": "未记录",
        "and": "%s 和 %s", "requests": "模型请求次数",
        "finalize": "第几次请求首次运行 finalize", "none": "无",
        "tokens": "token：未缓存输入 / 缓存输入 / 输出",
        "cost": "费用（元，按 token 计算）", "cost_value": "%s（%s）",
        "peak": "高峰价", "off-peak": "空闲价", "tool_errors": "失败的工具调用",
        "result": "result.json", "valid JSON": "合法 JSON", "absent": "没有",
        "not valid JSON": "不是合法 JSON",
        "contract": "已填契约字段，case_id 是否正确", "yes": "是", "no": "否",
        "status": "结果自报的状态",
        "pairs": "找到的原文–译文对，匹配依据",
        "paragraphs": "有译文的段落", "characters": "有译文的原文字符",
        "strict": "数字、引用、图表公式编号、行内公式保留", "other": "缩写与代号保留",
        "terms": "术语按案例术语表翻译",
        "draft": "工作目录中未完成的草稿",
        "draft_value": "%s：段落 %s，数字与引用 %s，术语 %s，契约字段 %d/%d，case_id %s",
        "head": "%s：%s。参照范围 %d 段、%d 字符，术语表 %d 条",
        "measure": "度量", "with": "装 Skill：", "without": "不装 Skill：",
        "left_out": "  %s，没有译文的参照段落（%d）：%s%s",
    },
}
PHRASES_ZH = [
    (re.compile(r"^agent finished$"), "Agent 自行结束"),
    (re.compile(r"^stopped by the trial: (\d+) model requests used$"), r"被试验脚本终止：已用 \1 次模型请求"),
    (re.compile(r"^stopped by the trial: (\d+) seconds used$"), r"被试验脚本终止：已用 \1 秒"),
    (re.compile(r"^source texts of the result$"), "结果中的原文"),
    (re.compile(r"^order and length \(the result gives no source text\)$"), "顺序与长度（结果没有给出原文）"),
    (re.compile(r"^order and length \(the result gives one translation string\)$"), "顺序与长度（结果只有一整段译文）"),
    (re.compile(r"^no translation found$"), "没有找到译文"),
    (re.compile(r"^no result\.json$"), "没有 result.json"),
]


def phrase(text, lang):
    """A value the run or the matching wrote in English, in the language of the table."""
    if lang == "zh":
        for pattern, shown in PHRASES_ZH:
            if pattern.match(text):
                return pattern.sub(shown, text)
    return text


def lines_for(row, lang):
    t = TEXT[lang]
    m = row["measure"]
    usage = row["usage"]
    load = row["load"]
    version = row["skill_version"] or t["no_skill"]
    if row["skill_version"] and row["skill_number"]:
        version = "%s (%s)" % (row["skill_number"], row["skill_version"])
    return [
        (t["model"], row["model"]),
        (t["version"], version),
        (t["started"], (row["started_at"] or "?")[:19]),
        (t["ended"], phrase(row["stop"] or "?", lang)),
        (t["seconds"], "%s" % row["seconds"]),
        (t["load"], t["not_recorded"] if load == (None, None) else t["and"] % load),
        (t["requests"], "%s" % row["requests"]),
        (t["finalize"], "%s" % (row["first_finalize"] or t["none"])),
        (t["tokens"], "%s / %s / %s" % (
            usage.get("inputTokens", 0), usage.get("cacheReadTokens", 0), usage.get("outputTokens", 0))),
        (t["cost"], t["cost_na"] if row["cost"] is None else t["cost_value"] % (row["cost"], t.get(row["tariff"], "?"))),
        (t["tool_errors"], "%s" % row["tool_errors"]),
        (t["result"], t[row["result"]]),
        (t["written"], t["written_value"] % (
            row["output_files"], row["output_bytes"],
            row["result_bytes"] if row["result_bytes"] is not None else t["none"])),
        (t["contract"], "%d/%d, %s" % (
            row["contract"]["filled"], row["contract"]["fields"], t["yes"] if row["contract"]["case_id"] else t["no"])),
        (t["status"], "%s" % (row["status"] if row["status"] is not None else t["none"])),
        (t["pairs"], "%d, %s" % (row["pairs"], phrase(row["matched_by"], lang))),
        (t["paragraphs"], rate(m["covered"], m["paragraphs"])),
        (t["characters"], rate(m["characters_covered"], m["characters"])),
        (t["strict"], rate(m["strict_kept"], m["strict"])),
        (t["other"], rate(m["other_kept"], m["other"])),
        (t["terms"], rate(m["term_ok"], m["term_pairs"])),
        (t["draft"], draft_line(row["draft"], t)),
    ]


def draft_line(draft, t):
    if not draft:
        return t["none"]
    m = draft["measure"]
    return t["draft_value"] % (
        draft["file"], rate(m["covered"], m["paragraphs"]), rate(m["strict_kept"], m["strict"]),
        rate(m["term_ok"], m["term_pairs"]), draft["contract"]["filled"], draft["contract"]["fields"],
        t["yes"] if draft["contract"]["case_id"] else t["no"])


def write_between_markers(path, lines):
    """Put the tables between the two marker lines of a document, and leave the rest as it is."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    start, end = text.find(MARK_START), text.find(MARK_END)
    if start < 0 or end < start:
        raise SystemExit("trial_report: %s lacks the lines %s and %s" % (path, MARK_START, MARK_END))
    body = "\n".join(lines).rstrip("\n")
    text = text[:start] + MARK_START + "\n" + body + "\n" + text[end:]
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main():
    parser = argparse.ArgumentParser(description="Compare the agent trials under trials/.")
    parser.add_argument("--markdown", action="store_true", help="print Markdown tables")
    parser.add_argument("--lang", choices=sorted(TEXT), default="en", help="language of the tables")
    parser.add_argument("--write", metavar="FILE", help="put the Markdown tables into this document, between "
                                                        "the lines %s and %s" % (MARK_START, MARK_END))
    parser.add_argument("--detail", action="store_true", help="list the reference paragraphs each run left out")
    parser.add_argument("--require-skill", metavar="VERSION",
                        help="also require, for every case, a run of the Skill at this version that the agent "
                             "ended itself within %d requests and %d seconds with a valid result.json"
                             % (REQUEST_BUDGET, SECOND_BUDGET))
    args = parser.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    t = TEXT[args.lang]
    markdown = args.markdown or bool(args.write)
    references = {}
    rows = []
    for name in sorted(os.listdir(RUNS)) if os.path.isdir(RUNS) else []:
        folder = os.path.join(RUNS, name)
        if os.path.isfile(os.path.join(folder, "run.json")):
            rows.append(examine(folder, references))
    cases = sorted(name for name in os.listdir(CASES) if os.path.isfile(os.path.join(CASES, name, "meta.json")))
    missing = []
    out = []
    for case in cases:
        # Every run of the case is a column: the runs with the Skill first, each arm in the order it ran.
        shown = sorted((r for r in rows if r["case"] == case),
                       key=lambda r: (0 if r["arm"] == "skill" else 1, r["started_at"] or ""))
        for arm in ("skill", "baseline"):
            if not any(r["arm"] == arm for r in shown):
                missing.append("%s has no %s run" % (case, arm))
        if args.require_skill and not any(
                r["arm"] == "skill" and r["skill_number"] == args.require_skill and r["result"] == "valid JSON"
                and r["stop"] == "agent finished" and (r["requests"] or 0) <= REQUEST_BUDGET
                and (r["seconds"] or 0) <= SECOND_BUDGET for r in shown):
            missing.append("%s has no finished run of the Skill at version %s" % (case, args.require_skill))
        if not shown:
            continue
        ref = references[case]
        meta = ref["meta"]
        title = meta.get("title_" + args.lang) or meta.get("title", case)
        head = t["head"] % (case, title, len(ref["segments"]), sum(len(s["text"]) for s in ref["segments"]),
                            len(ref["glossary"]))
        columns = [lines_for(row, args.lang) for row in shown]
        if markdown:
            out.append("### %s\n" % head)
            out.append("| %s | %s |" % (t["measure"], " | ".join("%s `%s`" % (
                t["with"] if row["arm"] == "skill" else t["without"], row["run"]) for row in shown)))
            out.append("| --- |%s" % (" --- |" * len(shown)))
            for index, (label, _) in enumerate(columns[0]):
                out.append("| %s | %s |" % (label, " | ".join(
                    column[index][1].replace("|", "/") for column in columns)))
            out.append("")
        else:
            out.append(head)
            for index, (label, _) in enumerate(columns[0]):
                out.append("  %s" % label)
                for row, column in zip(shown, columns):
                    out.append("      %-28s %s" % (row["run"], column[index][1]))
        if args.detail:
            for row in shown:
                ids = row["uncovered"]
                out.append(t["left_out"] % (row["run"], len(ids), " ".join(ids[:60]), " ..." if len(ids) > 60 else ""))
    if not cases:
        missing.append("no case under ops/trial_cases")
    if args.write and not missing:
        write_between_markers(args.write, out)
        print("tables written to %s" % args.write)
    else:
        for line in out:
            print(line)
    if missing:
        print("TRIALS_INCOMPLETE: " + "; ".join(missing))
        return 1
    print("TRIALS_COMPARED %d cases, %d runs" % (len(cases), len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
