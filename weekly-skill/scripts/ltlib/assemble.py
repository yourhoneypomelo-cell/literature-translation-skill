"""Result assembly: result.json, the bilingual text, the glossary and the verification report.

The result always holds `case_id`, every field of the output contract, and the four honesty fields
`status`, `sources`, `uncertainty` and `change_records`. Contract fields are filled by meaning: the
name and the description of each field are matched against what the pipeline produces. A field that
cannot be matched is reported, so that the agent fills it, and is never left out of the file.
"""
import json
import os
import re
import time

from . import SKILL_NAME, __version__
from .textutil import shorten, split_sentences

STATE_LABEL = {"success": "成功", "partial": "部分完成", "cannot_judge": "无法判断", "refused": "拒答"}
KIND_LABEL = {
    "title": "标题", "heading": "小标题", "paragraph": "正文", "caption": "图表题注", "list_item": "列表项",
    "footnote": "脚注", "table": "表格", "formula": "公式", "code": "代码", "figure": "图", "figure_text": "图内文字",
    "reference": "参考文献", "front_matter": "作者与单位",
}

# Each rule: (provider, pattern on the field name, pattern on the description). First match wins.
# A name is tried against every rule before any description is, and a name that only says "the result"
# is matched last (MAIN_RESULT_RE), so that its description can say which part of the result is meant.
FIELD_RULES = (
    ("case_id", r"^(case[_\- ]?id|caseid|input[_\- ]?(id|identifier)|case|id)$|输入标识|案例编号", None),
    ("untranslated", r"untranslat|not[_\- ]?translat|missing[_\- ]?(para|seg)|skipped|omitted|未译|漏译|未翻译", None),
    ("translator_notes", r"译注|译者注|translator[_\- ]?(remark|comment)", None),
    # A word for terms, doubts or checks says more than "pairs" or "translation" next to it:
    # "term_pairs" is a glossary, "alignment_check" a check, "translation_uncertainty" a list of doubts.
    ("glossary", r"glossar|terminolog|^terms?$|term[_\- ]?(table|list|base|map|pairs?|translat|consisten|check|"
                 r"report)|术语|词表", r"术语表|glossary"),
    ("uncertainty", r"uncertain|unresolved|needs?[_\- ]?(human[_\- ]?)?(review|confirm)|review[_\- ]?list|"
                    r"open[_\- ]?(issues|questions)|^(issues|warnings|flags)$|doubt|不确定|存疑|待确认|人工确认|人工复核",
     r"不确定|人工确认|uncertain"),
    ("verification", r"verif|check|^qa|quality|validation|核验|校验|自检|质检", r"核验|自检|verification"),
    ("pairs", r"bilingual|align|parallel|pairs?$|segments?$|paragraphs?$|对照|双语|段落|"
              r"sentence[_\- ]?(align|pairs?|map|level)|sentences$", r"对照|双语|aligned|bilingual"),
    ("translation", r"translat|译文|翻译|target[_\- ]?text|output[_\- ]?text|zh[_\- ]?text|result[_\- ]?text",
     r"译文|翻译结果|translat"),
    ("evidence", r"evidence|locat|anchor|证据|定位|依据|source[_\- ]?(map|refs?|spans?|links?)$",
     r"证据|定位|evidence|location"),
    ("sources", r"sources?$|provenance|出处|来源|materials?$|inputs?$", r"来源|出处|provenance"),
    ("change_records", r"change|revision|history|changelog|edits?$|modif|修改|变更|修订", r"修改记录|变更|change"),
    ("limits", r"limit|caveat|boundar|constraint|known[_\- ]?issues|限制|边界|局限", r"限制|边界|limit"),
    ("metrics", r"metric|statistic|^stats?$|rates?$|coverage|指标|统计|覆盖率", None),
    ("formulas", r"formula|equation|公式", None),
    ("citations", r"citation|cite|reference[_\- ]?marker|引用标记|引用", None),
    ("references", r"^references?$|bibliograph|参考文献", None),
    ("captions", r"caption|figure|table|题注|图表", None),
    ("languages", r"lang|语言|语种", None),
    ("title", r"^title$|标题", None),
    ("artifacts", r"artifact|artefact|files?$|attachment|output[_\- ]?(files?|paths?|dir)|产物|文件", None),
    ("elapsed", r"elapsed|duration|runtime|耗时|用时", None),
    ("method", r"method|pipeline|approach|workflow|skill|tool|方法|流程", None),
    ("notes", r"remark|comment|备注|说明", None),
)
MAIN_RESULT_RE = re.compile(
    r"^(main|primary|final|core|task)?[_\- ]?(results?|outputs?|answers?|deliverables?|content|response|product)$|"
    r"^(主要?|最终|任务)?(结果|答案|输出|产出|成果)$|^正文$", re.I)
# The last word of a name says what kind of thing the field is: "translation_status" is a status and
# "term_summary" is a summary. A summary, a score or a count is written by the agent, not by the script.
_HEAD_RE = re.compile(r"(?:^|[_\- ])(status|state|reasons?|notes?|rates?|ratios?|summary|overview|abstract|"
                      r"conclusions?|findings?|recommendations?|scores?|ratings?|grades?|counts?|totals?|numbers?)$|"
                      r"(状态|原因|比率|摘要|总结|概述|小结|结论|评分|得分|数量)$", re.I)
_VERIFY_WORDS_RE = re.compile(r"verif|check|qa|quality|validation|核验|校验|自检|质检", re.I)
_RUN_WORDS_RE = re.compile(r"^(run|status|skill|process|execution|pipeline|运行|执行)?$", re.I)
STATUS_WORDS = (
    # Looked up in this order: "部分完成" holds "完成", and "unsuccessful" holds "success".
    ("refused", ("refused", "refuse", "refusal", "rejected", "declined", "拒答", "拒绝")),
    ("cannot_judge", ("cannot_judge", "cannot-judge", "cannotjudge", "unable_to_judge", "unable", "undetermined",
                      "indeterminate", "cannot_determine", "insufficient", "unknown", "无法判断", "不能判断", "无法确定")),
    ("partial", ("partial", "partially", "partial_success", "incomplete", "部分完成", "部分")),
    ("success", ("success", "succeeded", "successful", "ok", "completed", "complete", "done", "成功", "完成")),
)
RESERVED_FIELDS = ("case_id", "skill_output", "status_detail")
# The large parts of the result, and the keys under which our own objects hold them. A part is written
# once: when a member the contract names carries it, our own key for it is left out.
OWN_PARTS = {"bilingual_paragraphs": "pairs", "paragraphs": "pairs", "glossary": "glossary"}
# Keys of our own items that are written only under a key the contract names for them. The excerpt of
# an evidence item repeats the source text, which the paragraph list holds already.
OPTIONAL_KEYS = {"evidence": ("excerpt",)}
PLACEHOLDER_REASON = "脚本无法自动生成该契约字段，执行 Agent 也未提供；本次运行的全部产出见 skill_output"
LINE_LIMIT = 120                   # in result.json a list or an object shorter than this stays on one line


def atomic_write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


def write_json(path, value):
    """Write a file of the work folder: indented, for a person or an agent who opens it."""
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=1) + "\n")


def _flat(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _opened(value, depth):
    flat = _flat(value)
    if isinstance(value, dict) and value and depth < 2 and (depth == 0 or len(flat) > LINE_LIMIT):
        return "{\n" + ",\n".join("%s:%s" % (_flat(str(key)), _opened(item, depth + 1))
                                  for key, item in value.items()) + "\n}"
    if isinstance(value, list) and value and depth < 3 and len(flat) > LINE_LIMIT:
        return "[\n" + ",\n".join(_flat(item) for item in value) + "\n]"
    return flat


def result_text(value):
    """The text of result.json: no indentation, one line for each field and for each item of a long list.

    Indentation made up an eighth of the file. Without it the file is small, and a tool that reads by
    line still finds a paragraph, because the record of a paragraph is one line. An object field is
    opened the same way, so that a paragraph list inside it is written like one at the top.
    """
    return _opened(value, 0) + "\n"


def write_result(path, value):
    atomic_write(path, result_text(value))


def location(segment):
    """Where a segment sits in the source, as text a person can follow."""
    parts = []
    if segment.get("page"):
        if segment.get("page_end") and segment["page_end"] != segment["page"]:
            parts.append("p.%s-%s" % (segment["page"], segment["page_end"]))
        else:
            parts.append("p.%s" % segment["page"])
    if segment.get("section"):
        parts.append("§ " + shorten(segment["section"], 60))
    if segment.get("source_ref"):
        parts.append("ref " + str(segment["source_ref"]))
    return ", ".join(parts)


def scope_range(segments, scope):
    """Indexes of the first and the last segment in scope, or the whole document when there is no scope."""
    if scope is None:
        return 0, len(segments) - 1
    hits = [index for index, segment in enumerate(segments) if segment["id"] in scope]
    if not hits:
        return 0, -1
    return hits[0], hits[-1]


def sentence_map(beads):
    """Which sentences of the source go with which of the target, by their numbers within the paragraph.

    "1=1 2-3=2 4=-" reads: sentence 1 is sentence 1 of the target, sentences 2 and 3 became sentence 2,
    and sentence 4 has no counterpart. The texts are not repeated: they stand in the paragraph itself.
    """
    def side(numbers):
        if not numbers:
            return "-"
        numbers = sorted(numbers)
        runs = [[numbers[0], numbers[0]]]
        for number in numbers[1:]:
            if number == runs[-1][1] + 1:
                runs[-1][1] = number
            else:
                runs.append([number, number])
        return ",".join(str(low) if low == high else "%d-%d" % (low, high) for low, high in runs)

    return " ".join("%s=%s" % (side(bead["src"]), side(bead["tgt"])) for bead in beads)


def term_line(term):
    """A locked term as it was applied in one paragraph."""
    line = "%s → %s" % (term["source"], term["target"])
    if term["state"] == "backfilled":
        line += "（脚本回填）"
    elif term["state"] == "missing":
        line += "（译文中未使用）"
    return line


def build_pairs(segments, translations, results, notes, scope, target_lang):
    """One record per segment of the source, in reading order.

    With a scope, the records run from the first to the last paragraph in scope. What lies between
    them and is kept as source, such as a formula, stays in place, so the text reads without gaps.
    A record holds the source and the translation once. Its sentences are named by number.
    """
    by_id = {r["id"]: r for r in results}
    pairs = []
    first, last = scope_range(segments, scope)
    for segment in segments[first:last + 1]:
        sid = segment["id"]
        result = by_id.get(sid)
        in_scope = scope is None or sid in scope
        translation = None
        if not segment.get("translate"):
            state = "kept_as_source"
            translation = segment["text"]
        elif not in_scope:
            state = "out_of_scope"
        elif result is not None and result.get("translation") and result["state"] != "missing":
            state = "translated"
            translation = result["translation"]
        elif translations.get(sid):
            state = "translated"
            translation = translations[sid]
        else:
            state = "untranslated"
        pair = {"id": sid, "kind": segment["kind"], "location": location(segment), "page": segment.get("page"),
                "state": state, "source": segment["text"], "translation": translation}
        if segment.get("why_not"):
            pair["reason"] = segment["why_not"]
        if segment.get("flags"):
            pair["flags"] = segment["flags"]
        if state == "translated" and result is not None:
            basis = {}
            if result["terms"]:
                basis["terms"] = [term_line(term) for term in result["terms"]]
            kept = result["protected"]
            if kept["total"]:
                basis["protected"] = "%d/%d" % (kept["kept"], kept["total"])
                if segment.get("protected"):
                    basis["protected"] += ": " + " · ".join(segment["protected"])
            segment_notes = [n["text"] for n in notes.get(sid, []) if n.get("type") in ("note", "ack")]
            if segment_notes:
                basis["translator_notes"] = segment_notes
            if segment.get("joins"):
                basis["source_joined"] = ["原文此段跨第 %s 页至第 %s 页，已接续为一段" % (j["from_page"], j["to_page"])
                                          if j["from_page"] != j["to_page"] else
                                          "原文此段跨栏，已接续为一段" for j in segment["joins"]]
            if basis:
                pair["basis"] = basis
            if result.get("alignment"):
                alignment = result["alignment"]
                pair["sentences"] = {
                    "source": alignment.get("source_sentences") or len(segment.get("sentences") or [segment["text"]]),
                    "target": alignment.get("target_sentences") or len(_target_sentences(translation, target_lang)),
                    "map": sentence_map(alignment["beads"]),
                    "confidence": alignment["confidence"],
                }
            issues = [i for i in result["issues"]]
            if issues:
                pair["checks"] = [{"level": i["level"], "kind": i["kind"], "message": i["message"]} for i in issues]
        pairs.append(pair)
    return pairs


def _target_sentences(translation, target_lang):
    return split_sentences(translation, target_lang if target_lang in ("zh", "en") else None)


def full_text(pairs):
    lines = []
    for pair in pairs:
        if pair["state"] == "out_of_scope":
            continue
        if pair["state"] == "untranslated":
            lines.append("\u3010\u672a\u8bd1 %s\u3011%s" % (pair["id"], pair["source"]))
        else:
            lines.append(pair["translation"] or "")
    return "\n\n".join(lines)


def bilingual_markdown(pairs, header):
    out = ["# \u53cc\u8bed\u5bf9\u7167", "", header, ""]
    for pair in pairs:
        if pair["state"] == "out_of_scope":
            continue
        label = KIND_LABEL.get(pair["kind"], pair["kind"])
        title = "## %s \u00b7 %s" % (pair["id"], label)
        if pair.get("location"):
            title += " \u00b7 " + pair["location"]
        out.append(title)
        out.append("")
        out.append("**\u539f\u6587** " + pair["source"].replace("\n", "  \n"))
        out.append("")
        if pair["state"] == "kept_as_source":
            out.append("**\u8bd1\u6587** \uff08\u4fdd\u7559\u539f\u6587\uff1a%s\uff09" % (pair.get("reason") or ""))
        elif pair["state"] == "untranslated":
            out.append("**\u8bd1\u6587** \u3010\u672a\u8bd1\u3011")
        else:
            out.append("**\u8bd1\u6587** " + (pair["translation"] or "").replace("\n", "  \n"))
        basis = pair.get("basis") or {}
        extra = []
        if basis.get("terms"):
            extra.append("\u672f\u8bed\uff1a" + "\uff1b".join(basis["terms"]))
        if basis.get("protected"):
            extra.append("\u4fdd\u7559\u9879 " + basis["protected"])
        if basis.get("source_joined"):
            extra.append("\uff1b".join(basis["source_joined"]))
        if basis.get("translator_notes"):
            extra.append("\u8bd1\u6ce8\uff1a" + "\uff1b".join(basis["translator_notes"]))
        if pair.get("checks"):
            extra.append("\u6838\u9a8c\uff1a" + "\uff1b".join("[%s] %s" % (c["level"], c["message"])
                                                           for c in pair["checks"]))
        if extra:
            out.append("")
            out.append("> " + "  \n> ".join(extra))
        out.append("")
    return "\n".join(out)


def sentence_table(segments, results, pairs, target_lang):
    """The sentence alignment with the sentence texts, one row for each aligned unit.

    This table is a report for a reader. result.json names the same units by number only.
    """
    by_segment = {segment["id"]: segment for segment in segments}
    by_result = {result["id"]: result for result in results}
    rows = ["id\tsource_sentences\ttarget_sentences\tconfidence\tsource_text\ttarget_text"]
    for pair in pairs:
        result = by_result.get(pair["id"])
        if not pair.get("sentences") or result is None or not result.get("alignment"):
            continue
        segment = by_segment[pair["id"]]
        source = segment.get("sentences") or [segment["text"]]
        target = _target_sentences(pair["translation"], target_lang)
        for bead in result["alignment"]["beads"]:
            source_text = " ".join(source[i - 1] for i in bead["src"] if 0 < i <= len(source))
            target_text = "".join(target[j - 1] for j in bead["tgt"] if 0 < j <= len(target))
            rows.append("\t".join([
                pair["id"], ",".join(str(i) for i in bead["src"]), ",".join(str(j) for j in bead["tgt"]),
                result["alignment"]["confidence"], source_text.replace("\t", " "), target_text.replace("\t", " ")]))
    return "\n".join(rows) + "\n"


def glossary_table(entries, results):
    stats = {}
    for result in results:
        for term in result["terms"]:
            item = stats.setdefault(term["source"], {"paragraphs": 0, "consistent": 0, "first": result["id"],
                                                     "occurrences": 0, "backfilled": 0})
            item["paragraphs"] += 1
            item["occurrences"] += term["count"]
            if term["state"] in ("ok", "backfilled"):
                item["consistent"] += 1
            if term["state"] == "backfilled":
                item["backfilled"] += 1
    table = []
    for entry in entries:
        item = stats.get(entry["source"], {"paragraphs": 0, "consistent": 0, "first": None, "occurrences": 0,
                                           "backfilled": 0})
        table.append({
            "source": entry["source"], "target": entry["target"], "origin": entry.get("origin", "agent"),
            "note": entry.get("note", ""), "avoid": entry.get("avoid", []),
            "source_occurrences": item["occurrences"], "paragraphs": item["paragraphs"],
            "paragraphs_consistent": item["consistent"], "backfilled": item["backfilled"],
            "first_paragraph": item["first"],
        })
    return table


def glossary_tsv(table):
    rows = ["source\ttarget\torigin\tparagraphs\tparagraphs_consistent\tfirst_paragraph\tavoid\tnote"]
    for item in table:
        rows.append("\t".join([item["source"], item["target"], item["origin"], str(item["paragraphs"]),
                               str(item["paragraphs_consistent"]), item["first_paragraph"] or "",
                               "; ".join(item["avoid"]), item["note"]]))
    return "\n".join(rows) + "\n"


def decide_status(context):
    """The run status with its reason, its limits and the place where a person can take over."""
    metrics = context["metrics"]
    limits = list(context.get("limits") or [])
    in_scope = metrics.get("segments_in_scope") or 0
    translated = metrics.get("segments_translated") or 0
    errors = metrics.get("errors") or 0
    if context.get("refused"):
        state = "refused"
        reason = context["refused"]
    elif not context.get("segments_total"):
        state = "cannot_judge"
        reason = context.get("no_text_reason") or "未能从材料中读出任何原文文字"
    elif in_scope == 0:
        state = "partial"
        reason = "原文已读取并分段编号，但翻译范围内还没有段落"
    elif translated < in_scope:
        state = "partial"
        reason = "翻译范围内 %d 段中已译 %d 段，其余未译" % (in_scope, translated)
    elif errors:
        state = "partial"
        reason = "范围内 %d 段均已翻译，但仍有 %d 处核验错误未解决" % (in_scope, errors)
    elif any(limit.get("blocking") for limit in limits):
        state = "partial"
        reason = "能读出的段落均已翻译，但有一部分材料未能读取"
    else:
        state = "success"
        reason = "范围内 %d 段全部翻译，核验无未解决错误" % in_scope
        if metrics.get("warnings"):
            reason += "；另有 %d 处列入人工确认清单" % metrics["warnings"]
    handover = context.get("handover") or ""
    return {"state": state, "label": STATE_LABEL[state], "reason": reason,
            "limits": [limit["text"] for limit in limits], "handover": handover}


def _as_type(value, wanted, fallback_text=None):
    """Shape a value to the type a contract field asks for."""
    if wanted in (None, ""):
        return value
    if wanted == "string":
        if isinstance(value, str):
            return value
        if fallback_text is not None:
            return fallback_text
        return json.dumps(value, ensure_ascii=False)
    if wanted == "array":
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [value]
        return [value]
    if wanted == "object":
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {"items": value}
        return {"value": value}
    if wanted in ("number", "integer"):
        if isinstance(value, (int, float)):
            return value
        return value
    if wanted == "boolean":
        return bool(value)
    return value


def provider_for(name, hint=""):
    """The product of the pipeline that fills a contract field, or None when only the agent can write it."""
    low = name.strip().lower()
    head = _HEAD_RE.search(low)
    if head:
        word = (head.group(1) or head.group(2)).lower()
        prefix = low[:head.start()].strip("_- ")
        if word in ("status", "state", "状态"):
            return "status"
        if word.startswith("reason") or word == "原因":
            return "status_reason"
        if word.startswith(("rate", "ratio")) or word == "比率":
            return "metrics"                  # coverage_rate, term_consistency_rate: one number of the metrics
        if word.startswith("note"):
            if re.search(r"translat|译", prefix):
                return "translator_notes"
            if _RUN_WORDS_RE.match(prefix):
                return "notes"
        elif word in ("summary", "overview", "摘要", "总结", "概述", "小结"):
            if _VERIFY_WORDS_RE.search(prefix):
                return "verification_summary"
            return "notes" if prefix and _RUN_WORDS_RE.match(prefix) else None
        else:
            return None                       # a conclusion, a score or a count: the agent writes it
    for key, pattern, _ in FIELD_RULES:
        if re.search(pattern, low, re.I):
            return key
    hint = (hint or "").lower()
    if hint:
        for key, _, pattern in FIELD_RULES:
            if pattern and re.search(pattern, hint, re.I):
                return key
    if MAIN_RESULT_RE.match(low):
        return "main_result"
    return None


def _status_kind(word):
    """Which of the four run states a word of the contract stands for, or None."""
    low = word.strip().lower().replace(" ", "_")
    if not low:
        return None
    for state, words in STATUS_WORDS:
        for known in words:
            if low == known or (len(known) >= 4 or not known.isascii()) and known in low:
                if state == "success" and re.match(r"^(un|not|no|non|fail|in)", low):
                    return None               # "unsuccessful" and "not_completed" do not mean success
                return state
    return None


def status_word(state, field):
    """The run state in the words of the contract, when the contract lists its values."""
    options = list(field.get("enum") or [])
    hint = field.get("hint") or ""
    if not options and re.search(r"[/|\u3001]|one of|enum|\u4e4b\u4e00|\u53d6\u503c", hint, re.I):
        options = [part.strip("\"'`()\uff08\uff09[]:\uff1a.\u3002") for part in
                   re.split(r"[|/,;\uff0c\u3001\uff1b\u6216\s]+", hint)]
    found = {}
    for option in options:
        kind = _status_kind(option)
        if kind and kind not in found:
            found[kind] = option
    return found[state] if len(found) >= 2 and state in found else state


def _basis_text(pair):
    """Why a paragraph is translated the way it is, as one line of text."""
    basis = pair.get("basis") or {}
    parts = []
    if basis.get("terms"):
        parts.append("术语：" + "；".join(basis["terms"]))
    if basis.get("translator_notes"):
        parts.append("译注：" + "；".join(basis["translator_notes"]))
    if basis.get("source_joined"):
        parts.append("；".join(basis["source_joined"]))
    if pair.get("reason"):
        parts.append(pair["reason"])
    return "。".join(parts)


# Keys that a contract may give to the items of a list, and the key of our own item they stand for.
# The first matching rule wins, so "source_id" is an ID and "source_page" a page before "source" is a text.
_ID_KEY = r"(^|[_\- ])(id|no|index|idx|num(ber)?)$|^(para(graph)?|seg(ment)?|source|src)[_\- ]?(id|no|index)$|段号|编号|序号"
ITEM_KEYS = {
    "pairs": (
        (_ID_KEY, "id"), (r"page|页", "page"), (r"locat|anchor|position|定位|位置|出处|evidence", "location"),
        (r"confiden|置信", lambda p: (p.get("sentences") or {}).get("confidence")),
        (r"sentence|句", "sentences"), (r"term|术语", lambda p: (p.get("basis") or {}).get("terms", [])),
        (r"check|issue|warning|problem|verif|核验|问题|校验", lambda p: p.get("checks", [])),
        (r"note|basis|rationale|remark|comment|依据|说明|备注|译注", _basis_text),
        (r"kind|type|category|类型|类别", "kind"), (r"state|status|状态", "state"),
        (r"target|translat|译文|翻译|tgt|chinese|中文", "translation"),
        (r"source|original|原文|src|english|英文", "source"),
    ),
    "glossary": (
        (r"target|translat|译名|译文|翻译|tgt|chinese|中文", "target"), (r"avoid|forbid|禁用", "avoid"),
        (r"note|basis|remark|备注|依据|说明", "note"), (r"origin|provenance|来源", "origin"),
        (r"count|occurr|freq|次数|频", "source_occurrences"), (r"first|首", "first_paragraph"),
        (r"consisten|一致", "paragraphs_consistent"), (r"source|term|原文|术语|src|english|英文", "source"),
    ),
    "evidence": (
        (_ID_KEY, "id"), (r"page|页", "page"), (r"file|doc|material|文件|材料", "file"),
        (r"locat|anchor|position|定位|位置|出处|section|章节", "location"),
        (r"quote|excerpt|snippet|text|原文|source", "excerpt"),
        (r"kind|type|类型", "kind"), (r"state|status|状态", "state"),
    ),
    "uncertainty": (
        (_ID_KEY + r"|para|segment|段", "id"), (r"type|kind|category|类", "type"),
        (r"text|desc|message|detail|reason|issue|note|说明|内容|原因", "text"),
    ),
    "change_records": (
        (r"elapsed|second|秒", "elapsed_s"), (r"time|when|时间", "time"),
        (r"action|type|kind|step|操作|动作", "action"),
        (r"detail|desc|what|change|content|message|说明|内容", "detail"),
    ),
}
ITEM_KEYS["translation"] = ITEM_KEYS["main_result"] = ITEM_KEYS["untranslated"] = ITEM_KEYS["pairs"]


def _without_optional(item, provider):
    """An item of ours without the keys that are written only when the contract names them."""
    optional = OPTIONAL_KEYS.get(provider, ())
    if not optional or not isinstance(item, dict):
        return item
    return {key: value for key, value in item.items() if key not in optional}


def _named_keys(item, child_fields, provider, languages):
    """Give one item of a list the keys the contract names for it.

    The keys of the contract come first. A key of ours whose content now sits under a key of the
    contract is dropped, so that no text is written twice; every other key of ours stays, except
    the optional ones. A key of the contract that nothing here stands for is written as null.
    """
    if not isinstance(item, dict):
        return item
    rules = ITEM_KEYS.get(provider, ())
    optional = OPTIONAL_KEYS.get(provider, ())
    source_key = "source" if provider != "evidence" else "excerpt"
    target_key = "target" if provider == "glossary" else "translation"
    out = {}
    moved = set()
    for child in child_fields:
        name = child["name"]
        if name in item:
            out[name] = item[name]
            continue
        low = name.lower()
        ours = None
        value = None
        # A key that is a language code, such as "en" or "zh", stands for the text in that language.
        code = re.sub(r"[_\- ]?(text|term|sentence|paragraph)$", "", low)
        if languages.get("source") and code == languages["source"]:
            ours = source_key
        elif languages.get("target") and code == languages["target"]:
            ours = target_key
        else:
            for pattern, getter in rules:
                if re.search(pattern, low, re.I):
                    if callable(getter):
                        value = getter(item)
                    else:
                        ours = getter
                    break
        if ours is not None:
            value = item.get(ours)
            moved.add(ours)
        out[name] = value
    for key, value in item.items():
        if key not in out and key not in moved and key not in optional:
            out[key] = value
    return out


def _placeholder():
    return {"status": "not_provided", "reason": PLACEHOLDER_REASON}


def _provided(field, provider, canon):
    """The product `provider` in the shape the contract field asks for. Returns (value, parts it carries)."""
    wanted = field.get("type")
    low = field["name"].lower()
    carries = set()
    # The translation is written once. Where a field holds the paragraph list, the list is the
    # translation, and the same text is not added beside it as one string. The bilingual text holds
    # every paragraph with its source, so a field that carries it carries the paragraph list.
    if provider == "translation":
        if wanted == "array":
            value, carries = canon["pairs"], {"pairs"}
        elif wanted == "object":
            value, carries = {"paragraphs": canon["pairs"]}, {"pairs"}
        else:
            value, carries = canon["translation"], {"text"}
    elif provider == "main_result":
        if wanted == "string":
            value, carries = canon["bilingual_text"], {"pairs"}
        elif wanted == "array":
            value, carries = canon["pairs"], {"pairs"}
        else:
            value, carries = dict(canon["main_result"]), {"pairs", "glossary"}
    elif provider == "pairs":
        value = canon["bilingual_text"] if wanted == "string" else canon["pairs"]
        carries = {"pairs"}
    elif provider == "status":
        value = status_word(canon["status"]["state"], field) if wanted == "string" else \
            _as_type(canon["status"], wanted)
    elif provider == "glossary":
        carries = {"glossary"}
        if wanted == "object":
            value = {item["source"]: item["target"] for item in canon["glossary"]}
        else:
            value = _as_type(canon["glossary"], wanted, canon.get("glossary_text"))
    elif provider == "evidence":
        if wanted == "string":
            value = canon["evidence_text"]
        elif wanted == "object":
            value = {"location_scheme": (canon["sources"][0].get("location_scheme") if canon["sources"] else None),
                     "files": canon["sources"],
                     "paragraphs": [_without_optional(item, provider) for item in canon["evidence"]]}
        else:
            value = canon["evidence"]
    elif provider == "languages":
        languages = canon["languages"]
        if re.search(r"target|tgt|目标|译入", low):
            value = languages.get("target")
        elif re.search(r"source|src|原文|源语", low):
            value = languages.get("source")
        elif wanted == "string":
            value = "%s -> %s" % (languages.get("source"), languages.get("target"))
        else:
            value = languages
    elif provider == "metrics":
        metrics = canon["metrics"]
        value = metrics[low] if low in metrics else _as_type(metrics, wanted)
    elif provider == "verification":
        carries = {"verification"}
        value = _as_type(canon["verification"], wanted, canon.get("verification_text"))
    else:
        value = _as_type(canon[provider], wanted, canon.get(provider + "_text"))
    return value, carries


def _fill_field(field, canon, extra, prefix=""):
    """Fill one contract field. Returns (value, report entry)."""
    name = field["name"]
    path = prefix + name
    if path in extra:
        return extra[path], {"field": path, "filled_by": "agent", "provider": "extra_fields.json", "missing": []}
    provider = provider_for(name, field.get("hint"))
    if provider is not None and provider not in canon:
        provider = None
    child_fields = field.get("fields") or []
    per_item = field.get("per_item")
    languages = canon.get("languages") or {}
    if provider is None and child_fields and per_item:
        # The name says nothing, but the keys of the items do: a term column means a glossary,
        # a source and a translation column mean paragraph pairs.
        keys = " ".join(child["name"].lower() for child in child_fields)
        if re.search(r"term|术语", keys):
            provider = "glossary"
        elif re.search(r"source|original|原文|src", keys) and re.search(r"target|translat|译文|tgt", keys):
            provider = "pairs"
    if provider is not None:
        value, carries = _provided(field, provider, canon)
        missing = []
        if child_fields and isinstance(value, list):
            value = [_named_keys(item, child_fields, provider, languages) for item in value]
        elif isinstance(value, list) and provider in OPTIONAL_KEYS:
            value = [_without_optional(item, provider) for item in value]
        elif child_fields and isinstance(value, dict) and not per_item:
            # The contract names the members of this object. They come first, each filled by its own
            # name. What we hold besides is added, except a part that a named member carries already.
            members = {}
            carried = set()
            for child in child_fields:
                child_value, child_report = _fill_field(child, canon, extra, path + ".")
                if child_report["filled_by"] == "nobody":
                    members[child["name"]] = None
                    missing.append(child_report["field"])
                else:
                    members[child["name"]] = child_value
                    missing.extend(child_report.get("missing", []))
                    carried |= set(child_report.get("carries", []))
            for key, part in value.items():
                if key not in members and OWN_PARTS.get(key) not in carried:
                    members[key] = part
            value = members
            carries |= carried
        return value, {"field": path, "filled_by": "skill", "provider": provider, "missing": missing,
                       "carries": sorted(carries)}
    if child_fields and not per_item:
        # The field is a container. Its members say what it holds.
        value = {}
        missing = []
        parts = []
        carries = set()
        filled = 0
        for child in child_fields:
            child_value, child_report = _fill_field(child, canon, extra, path + ".")
            if child_report["filled_by"] == "nobody":
                value[child["name"]] = None
                missing.append(child_report["field"])
            else:
                value[child["name"]] = child_value
                filled += 1
                parts.append("%s←%s" % (child["name"], child_report["provider"]))
            missing.extend(child_report.get("missing", []))
            carries |= set(child_report.get("carries", []))
        if filled:
            return value, {"field": path, "filled_by": "skill", "provider": "members: " + ", ".join(parts),
                           "missing": missing, "carries": sorted(carries)}
    return _placeholder(), {"field": path, "filled_by": "nobody", "provider": None, "missing": []}


def fill_contract(fields, canon, extra):
    """Fill the fields of the output contract. Returns (values in contract order, report).

    A report entry is {field, filled_by, provider, missing}. `filled_by` is "skill", "agent" or
    "nobody". `missing` names the members of an object field that still need the agent, as dotted paths.
    """
    values = []
    report = []
    for field in fields:
        value, entry = _fill_field(field, canon, extra)
        values.append((field["name"], value))
        report.append(entry)
    return values, report


def build_result(context):
    """Assemble the dict that is written to result.json.

    `context` carries everything the pipeline knows: case, contract, segments, translations, checks,
    glossary, notes, extraction, timing and the fields the agent supplied.
    """
    segments = context["segments"]
    results = context["report"]["results"]
    metrics = context["report"]["metrics"]
    pairs = build_pairs(segments, context["translations"], results, context["notes"], context["scope"],
                        context["target_lang"])
    table = glossary_table(context["glossary"], results)
    review = []
    errors = []
    for result in results:
        for issue in result["issues"]:
            record = {"id": result["id"], "kind": issue["kind"], "message": issue["message"]}
            if issue.get("raw"):
                record["token"] = issue["raw"]
            (errors if issue["level"] == "error" else review).append(record)
    uncertainty = list(context.get("uncertainty") or [])
    for sid, items in sorted(context["notes"].items()):
        for note in items:
            if note.get("type") == "uncertain":
                uncertainty.append({"id": sid, "type": "translator", "text": note["text"]})
            elif note.get("type") == "skip":
                uncertainty.append({"id": sid, "type": "skipped",
                                    "text": "该段未翻译，原因：" + (note["text"] or "未说明")})
    for record in errors:
        uncertainty.append({"id": record["id"], "type": "unresolved_check",
                            "text": record["message"] + (" [%s]" % record["token"] if record.get("token") else "")})
    status = decide_status({
        "metrics": metrics, "limits": context.get("limits"), "segments_total": len(segments),
        "no_text_reason": context.get("no_text_reason"), "handover": context.get("handover"),
        "refused": context.get("refused"),
    })
    verification = {
        "method": "由 Skill 的 scripts/lt.py 逐段做确定性核验（术语、数字与单位、引用标记、图表公式编号、"
                  "否定与限定提示词、残留原文、长度比、句对齐）；规则见 references/verification-rules.md",
        "metrics": metrics,
        "errors": errors,
        "needs_human_review": review,
        "unknown_ids_in_translation": context["report"].get("unknown_ids", []),
        "dropped_from_source": context.get("dropped", []),
    }
    header_bits = ["case_id: %s" % context["case_id"],
                   "%s \u2192 %s" % (context.get("source_lang") or "?", context["target_lang"]),
                   "\u72b6\u6001: %s" % status["label"]]
    bilingual_text = bilingual_markdown(pairs, "> " + " | ".join(header_bits))
    formulas = [{"id": p["id"], "location": p["location"], "text": p["source"], "kept_as_source": True}
                for p in pairs if p["kind"] == "formula"]
    captions = [{"id": p["id"], "location": p["location"], "source": p["source"], "translation": p["translation"],
                 "state": p["state"]} for p in pairs if p["kind"] in ("caption", "table")]
    references = [{"id": p["id"], "location": p["location"], "text": p["source"]} for p in pairs
                  if p["kind"] == "reference"]
    citation_rows = []
    for result in results:
        entry = result["protected"]["by_kind"].get("citation")
        if entry:
            citation_rows.append({"id": result["id"], "markers": entry["total"], "kept": entry["kept"]})
    title_pair = next((p for p in pairs if p["kind"] == "title"), None)
    source_file = context["sources"][0].get("file") if context["sources"] else None
    # Where each paragraph of the result sits in the material: the evidence a reader checks it against.
    # The excerpt is written only under a key the contract names for a quote (OPTIONAL_KEYS).
    evidence = [{"id": p["id"], "file": source_file, "page": p.get("page"), "location": p["location"],
                 "kind": p["kind"], "state": p["state"], "excerpt": shorten(p["source"], 120)}
                for p in pairs if p["state"] != "out_of_scope"]
    untranslated = [{"id": p["id"], "kind": p["kind"], "location": p["location"], "state": p["state"],
                     "reason": p.get("reason") or ("范围内尚无译文" if p["state"] == "untranslated" else ""),
                     "source": p["source"]}
                    for p in pairs if p["state"] in ("untranslated", "kept_as_source")]
    translator_notes = [{"id": sid, "type": note.get("type"), "text": note.get("text", "")}
                        for sid, items in sorted(context["notes"].items()) for note in items]
    summary = summary_text(status, metrics)
    translation = full_text(pairs)
    canon = {
        "case_id": context["case_id"],
        "status": status,
        "status_reason": status["reason"] + ("；限制：" + "；".join(status["limits"]) if status["limits"] else ""),
        "pairs": pairs,
        "bilingual_text": bilingual_text,
        "translation": translation,
        "main_result": {"bilingual_paragraphs": pairs, "glossary": table, "verification_summary": summary},
        "glossary": table,
        "glossary_text": glossary_tsv(table),
        "verification": verification,
        "verification_text": summary,
        "verification_summary": summary,
        "uncertainty": uncertainty,
        "uncertainty_text": "\n".join("%s: %s" % (u.get("id") or "-", u["text"]) for u in uncertainty),
        "evidence": evidence,
        "evidence_text": "\n".join("%s | %s | %s" % (e["id"], e["file"] or "-", e["location"] or "-")
                                   for e in evidence),
        "untranslated": untranslated,
        "translator_notes": translator_notes,
        "sources": context["sources"],
        "change_records": context["change_records"],
        "limits": status["limits"],
        "metrics": metrics,
        "formulas": formulas,
        "citations": citation_rows,
        "references": references,
        "captions": captions,
        "languages": {"source": context.get("source_lang"), "target": context["target_lang"]},
        "title": {"source": title_pair["source"], "translation": title_pair["translation"]} if title_pair else None,
        "title_text": (title_pair["translation"] or title_pair["source"]) if title_pair else "",
        "artifacts": (context.get("artifacts") or []) + (context.get("reports") or []),
        "elapsed": context.get("elapsed"),
        "method": "weekly-skill %s：原文分段编号 → 术语表锁定与全篇回填 → 分批翻译 → 数字、单位、引用、公式与编号核验 → "
                  "句级对齐 → 按输出契约组装结果" % __version__,
        "notes": summary,
    }
    given = context.get("extra_fields") or {}
    # The agent may fill or replace any field except the ones that identify the run.
    extra = {key: value for key, value in given.items() if key.split(".", 1)[0] not in RESERVED_FIELDS}
    ignored = sorted(key for key in given if key not in extra)
    values, contract_report = fill_contract(context["contract_fields"], canon, extra)
    result = {"case_id": context["case_id"]}
    for name, value in values:
        if name != "case_id":
            result[name] = value
    for name in ("status", "sources", "uncertainty", "change_records"):
        if name not in result:
            result[name] = canon[name]
    if not isinstance(result.get("status"), dict):
        # The contract asked for a plain status value; the reason and the limits must not be lost.
        result["status_detail"] = status
    # What the agent wrote for fields outside the contract is kept as well: the task may ask for more
    # than the contract lists, and a case without a contract has no other place for it.
    named = {field["name"] for field in context["contract_fields"]}
    added = []
    for key, value in extra.items():
        parts = key.split(".")
        if len(parts) > 1:
            # A dotted key names a member of an object field: "result.reviewer_note".
            target = result.get(parts[0])
            for part in parts[1:-1]:
                target = target.get(part) if isinstance(target, dict) else None
            if isinstance(target, dict):
                target[parts[-1]] = value
                if parts[0] not in named:
                    added.append(key)
            else:
                ignored.append(key)           # there is no object field of that name to put it in
        elif key in named:
            continue                          # fill_contract used it
        elif key in ("status", "sources", "uncertainty", "change_records"):
            ignored.append(key)               # the record of the run is not replaced from outside
        else:
            result[key] = value
            added.append(key)
    first, last = scope_range(segments, context["scope"])
    # Each of the three large parts is written once: in the contract field that carries it, or here.
    carried = {part: item["field"] for item in contract_report for part in item.get("carries", [])}

    def once(part, value):
        return "see the contract field %s" % carried[part] if part in carried else value

    result["skill_output"] = {
        "skill": {"name": SKILL_NAME, "version": __version__},
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "task": {"source_language": context.get("source_lang"), "target_language": context["target_lang"],
                 "target_language_basis": context.get("target_reason"), "scope": context.get("scope_text"),
                 "source_paragraphs_total": len(segments), "paragraphs_in_result": len(pairs),
                 "paragraphs_before_scope": max(0, first), "paragraphs_after_scope":
                     max(0, len(segments) - 1 - last) if last >= 0 else len(segments)},
        "contract": {"found_at": context.get("contract_path"), "fields": contract_report,
                     "added_by_agent": added, "ignored_agent_keys": ignored},
        "paragraphs": once("pairs", pairs),
        "glossary": once("glossary", table),
        "verification": once("verification", verification),
        "metrics": metrics,
        "timing": context.get("timing"),
        # The output folder holds result.json alone. The reports for a reader are in the work folder.
        "files": context.get("artifacts") or [],
        "reports": context.get("reports") or [],
    }
    canon["ignored_agent_keys"] = ignored
    canon["added_by_agent"] = added
    return result, canon, contract_report


def summary_text(status, metrics):
    def pct(value):
        return "n/a" if value is None else "%.1f%%" % (100.0 * value)

    return ("\u72b6\u6001: %s\uff08%s\uff09\u3002\u6bb5\u843d\u8986\u76d6 %s/%s\uff08%s\uff09\uff1b\u672f\u8bed\u4e00\u81f4 %s/%s\uff08%s\uff09\uff1b"
            "\u4fdd\u7559\u9879\uff08\u6570\u5b57\u3001\u5f15\u7528\u3001\u56fe\u8868\u516c\u5f0f\u7f16\u53f7\uff09 %s/%s\uff08%s\uff09\uff1b"
            "\u53e5\u5bf9\u9f50 %s\uff1b\u672a\u89e3\u51b3\u9519\u8bef %s\uff1b\u5f85\u4eba\u5de5\u786e\u8ba4 %s\u3002") % (
        status["label"], status["reason"],
        metrics.get("segments_translated"), metrics.get("segments_in_scope"), pct(metrics.get("coverage_rate")),
        metrics.get("term_checks_passed"), metrics.get("term_checks"), pct(metrics.get("term_consistency_rate")),
        metrics.get("protected_tokens_kept"), metrics.get("protected_tokens"), pct(metrics.get("protected_rate")),
        pct(metrics.get("sentence_alignment_rate")), metrics.get("errors"), metrics.get("warnings"))


def verification_markdown(status, canon, context):
    metrics = canon["metrics"]

    def pct(value):
        return "n/a" if value is None else "%.1f%%" % (100.0 * value)

    out = ["# \u8bd1\u6587\u6838\u9a8c\u62a5\u544a", "",
           "- case_id: %s" % context["case_id"],
           "- \u72b6\u6001: %s \u2014 %s" % (status["label"], status["reason"]),
           "- \u6765\u6e90: " + "; ".join("%s (%s)" % (s.get("file"), s.get("extraction", {}).get("method", "?"))
                                        for s in context["sources"]), "",
           "## \u6307\u6807", "",
           "| \u6307\u6807 | \u6570\u503c |", "| --- | --- |",
           "| \u6bb5\u843d\u8986\u76d6\u7387 | %s / %s = %s |" % (metrics.get("segments_translated"),
                                                          metrics.get("segments_in_scope"),
                                                          pct(metrics.get("coverage_rate"))),
           "| \u672f\u8bed\u4e00\u81f4\u7387 | %s / %s = %s\uff08\u5176\u4e2d\u811a\u672c\u56de\u586b %s \u5904\uff09 |" % (
               metrics.get("term_checks_passed"), metrics.get("term_checks"),
               pct(metrics.get("term_consistency_rate")), metrics.get("term_backfilled")),
           "| \u4fdd\u7559\u9879\u4fdd\u6301\u7387 | %s / %s = %s |" % (metrics.get("protected_tokens_kept"),
                                                              metrics.get("protected_tokens"),
                                                              pct(metrics.get("protected_rate")))]
    for kind, entry in sorted((metrics.get("protected_by_kind") or {}).items()):
        out.append("| \u3000%s | %s / %s |" % (kind, entry["kept"], entry["total"]))
    out += ["| \u53e5\u5bf9\u9f50\uff08\u9ad8/\u4e2d/\u4f4e\u7f6e\u4fe1\uff09 | %s / %s / %s |" % (
        metrics["alignment_confidence"]["high"], metrics["alignment_confidence"]["medium"],
        metrics["alignment_confidence"]["low"]),
        "| \u672a\u89e3\u51b3\u9519\u8bef | %s |" % metrics.get("errors"),
        "| \u5f85\u4eba\u5de5\u786e\u8ba4 | %s |" % metrics.get("warnings"), ""]
    errors = canon["verification"]["errors"]
    out += ["## \u672a\u89e3\u51b3\u9519\u8bef", ""]
    out += ["- %s [%s] %s%s" % (e["id"], e["kind"], e["message"], " \u2014 " + e["token"] if e.get("token") else "")
            for e in errors] or ["\u65e0\u3002"]
    out += ["", "## \u9700\u8981\u4eba\u5de5\u786e\u8ba4\u7684\u6e05\u5355", ""]
    review = canon["verification"]["needs_human_review"]
    out += ["- %s [%s] %s%s" % (e["id"], e["kind"], e["message"], " \u2014 " + e["token"] if e.get("token") else "")
            for e in review] or ["\u65e0\u3002"]
    out += ["", "## \u4e0d\u786e\u5b9a\u9879", ""]
    out += ["- %s [%s] %s" % (u.get("id") or "-", u.get("type"), u["text"]) for u in canon["uncertainty"]] \
        or ["\u65e0\u3002"]
    dropped = canon["verification"]["dropped_from_source"]
    out += ["", "## \u4ece\u539f\u6587\u4e2d\u5254\u9664\u7684\u5185\u5bb9\uff08\u9875\u7709\u9875\u811a\u7b49\uff09", ""]
    out += ["- p.%s %s: %s" % (d.get("page"), d.get("reason"), d.get("text")) for d in dropped[:80]] \
        or ["\u65e0\u3002"]
    if len(dropped) > 80:
        out.append("- \u2026 \u53e6\u6709 %d \u9879" % (len(dropped) - 80))
    out += ["", "## \u4fee\u6539\u8bb0\u5f55", ""]
    out += ["- %s %s: %s" % (c.get("time", ""), c.get("action", ""), c.get("detail", ""))
            for c in canon["change_records"]] or ["\u65e0\u3002"]
    return "\n".join(out) + "\n"
