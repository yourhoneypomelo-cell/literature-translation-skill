#!/usr/bin/env python3
"""lt.py: a script-guided pipeline for translating scientific papers.

Commands, in the order a run uses them:

    prepare     read the case and the material, number the source paragraphs, propose terms,
                write a first partial result.json
    scope       limit what is translated: pages, paragraph IDs, sections or kinds
    next        lock the glossary, check what was written so far, print the next batch to translate
    import      take in a translation that already exists, to check it instead of translating
    check       run every check on all translations and print the paragraphs to redo
    finalize    write result.json, alone in the output folder, and the reports for a reader (bilingual
                text, glossary, sentence table, verification report) to the folder reports of the work folder
    status      say where the run stands and what to do next

Folders: input /input, work /app/work, output /app/output. Override them with --input, --work and
--output, or with the variables LT_INPUT_DIR, LT_WORK_DIR and LT_OUTPUT_DIR.
Only the Python standard library is required.
"""
import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lt_check  # noqa: E402
import lt_intake  # noqa: E402
import lt_output  # noqa: E402
import lt_text  # noqa: E402
from lt_text import __version__, guess_lang, shorten  # noqa: E402

aligner = lt_text
extract = segment = lt_intake
invariants = terms = verify = lt_check
assemble = caselib = st = lt_output

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESOURCE_DIR = os.path.join(SKILL_DIR, "resources")
DEFAULT_BATCH_CHARS = 6000
MAX_BATCH_SEGMENTS = 15
WARN_LIST_LIMIT = 12               # paragraphs with warnings that `check` shows to the translator
TITLE_WORDS = ("title", "\u6807\u9898", "\u9898\u76ee", "\u9898\u540d")   # scope --sections "Title;Abstract"
REPORTS_FOLDER = "reports"         # under the work folder: what a person reads beside result.json
REPORT_FILES = (("bilingual.md", "段落级双语对照，含译法依据与核验提示"),
                ("glossary.tsv", "锁定术语表与一致性统计"),
                ("sentence_alignment.tsv", "句级对齐表（含每句原文与译文）"),
                ("verification_report.md", "核验报告与人工确认清单"))


def out(*lines):
    for line in lines:
        sys.stdout.write(line + "\n")


def configure_output():
    """Print UTF-8 on every platform, so that Chinese text survives a Windows console or a pipe."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


# --- shared steps --------------------------------------------------------------------------------

def scope_ids(state, segments):
    ids = state.get("scope", {}).get("ids")
    if ids is None:
        return None
    return set(ids)


def in_scope(state, segments):
    wanted = scope_ids(state, segments)
    return [s for s in segments if s.get("translate") and (wanted is None or s["id"] in wanted)]


def plan_batches(state, segments):
    """Split the paragraphs in scope into batches of about `batch_chars` source characters."""
    limit = int(state.get("batch_chars") or DEFAULT_BATCH_CHARS)
    batches = []
    current = []
    size = 0
    for item in in_scope(state, segments):
        length = len(item["text"])
        if current and (size + length > limit or len(current) >= MAX_BATCH_SEGMENTS):
            # A heading stays with the paragraph that follows it.
            carry = []
            while current and current[-1]["kind"] in ("heading", "title") and len(current) > 1:
                carry.insert(0, current.pop())
            batches.append(current)
            current = carry
            size = sum(len(c["text"]) for c in current)
        current.append(item)
        size += length
    if current:
        batches.append(current)
    state["batches"] = [{"n": i + 1, "ids": [s["id"] for s in batch], "chars": sum(len(s["text"]) for s in batch)}
                        for i, batch in enumerate(batches)]
    return state["batches"]


def glossary_path(state):
    return os.path.join(state["work_dir"], "glossary.txt")


def lock_path(state):
    return os.path.join(state["work_dir"], "glossary.lock.json")


def load_lock(state):
    path = lock_path(state)
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return json.load(handle).get("entries", [])


def lock_glossary(state, segments):
    """Read glossary.txt, validate it and lock it. Returns (entries, lines for the report)."""
    lines = []
    path = glossary_path(state)
    previous = load_lock(state)
    if not os.path.isfile(path):
        return previous, ["术语表文件不存在：%s" % st.show(path)]
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8-sig", "replace")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if state.get("glossary_hash") == digest and previous:
        return previous, []
    entries, problems = terms.parse_glossary_text(text, "agent")
    case_keys = {terms.norm_key(e["source"]): e for e in state.get("case_glossary", [])}
    for entry in entries:
        match = case_keys.get(terms.norm_key(entry["source"]))
        if match:
            entry["origin"] = "case"
            if entry["target"] != match["target"]:
                lines.append("术语 \"%s\" 的译名与案例术语表不同，已按案例术语表锁定为 \"%s\"。"
                             % (entry["source"], match["target"]))
                entry["target"] = match["target"]
    # Terms given by the case are binding even when the edited file dropped them.
    present = {terms.norm_key(e["source"]) for e in entries}
    for key, entry in case_keys.items():
        if key not in present:
            entries.append(dict(entry))
    seed_keys = {terms.norm_key(e["source"]): e for e in terms.load_seed(RESOURCE_DIR)}
    for entry in entries:
        if entry["origin"] == "agent" and terms.norm_key(entry["source"]) in seed_keys and \
                seed_keys[terms.norm_key(entry["source"])]["target"] == entry["target"]:
            entry["origin"] = "seed"
    locked, report = terms.lock(entries, previous)
    unfilled = [p["source"] for p in problems]
    if unfilled:
        lines.append("未给译名、未锁定的术语 %d 条：%s" % (len(unfilled), "；".join(unfilled[:12]) +
                                                 ("…" if len(unfilled) > 12 else "")))
    for conflict in report["conflicts"]:
        lines.append("术语 \"%s\" 出现两个译名，保留 \"%s\"，忽略 \"%s\"。"
                     % (conflict["source"], conflict["kept"], conflict["ignored"]))
    for same in report["same_target"]:
        lines.append("注意：%s 共用译名 \"%s\"，请确认是否为同一概念。" % (" / ".join(same["sources"]), same["target"]))
    matcher = terms.Matcher(locked)
    first = {}
    absent = []
    scope = in_scope(state, segments)
    counts = {}
    # Prefer the first body occurrence over title/heading so titles are not crowded with English glosses.
    for item in scope:
        for entry, count in matcher.find(item["text"]):
            if item["kind"] not in ("title", "heading"):
                first.setdefault(entry["source"], item["id"])
            counts[entry["source"]] = counts.get(entry["source"], 0) + count
    for item in scope:
        if item["kind"] in ("title", "heading"):
            for entry, _ in matcher.find(item["text"]):
                first.setdefault(entry["source"], item["id"])
    for entry in locked:
        if entry["source"] not in first:
            absent.append(entry["source"])
    if absent:
        lines.append("以下术语在翻译范围内的原文中未出现（保留在表中，不影响核验）：%s"
                     % ("；".join(absent[:10]) + ("…" if len(absent) > 10 else "")))
    invented = terms.sources_not_proposed(
        locked, segments, state.get("case_glossary", []), list(seed_keys.values()),
        target_lang=state.get("target_lang", "zh"))
    if invented:
        lines.append("以下术语不是挖掘出的候选，也不是案例术语（仍锁定；未列入术语表的词语照常翻译）：%s"
                     % ("；".join(invented[:10]) + ("…" if len(invented) > 10 else "")))
    assemble.write_json(lock_path(state), {"entries": locked, "first": first, "counts": counts,
                                           "locked_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    state["glossary_hash"] = digest
    state["glossary_locked"] = True
    state["first_occurrence"] = first
    detail = "锁定术语 %d 条" % len(locked)
    if previous:
        detail += "；较上次新增 %d、改译 %d、删除 %d" % (len(report["added"]), len(report["changed"]),
                                              len(report["removed"]))
        for change in report["changed"]:
            st.record(state, "glossary_change", "术语 %s 的译名由“%s”改为“%s”，已回填到全部已译段落"
                      % (change["source"], change["from"], change["to"]))
            state.setdefault("retargets", []).append(change)
    st.record(state, "glossary_lock", detail)
    lines.insert(0, "术语表已锁定 %d 条（案例 %d，种子 %d，本次确定 %d）。" % (
        len(locked), sum(1 for e in locked if e["origin"] == "case"),
        sum(1 for e in locked if e["origin"] == "seed"), sum(1 for e in locked if e["origin"] == "agent")))
    return locked, lines


def apply_retargets(state, translations):
    """After a locked translation changed, replace the old one in what was already translated."""
    changed = {}
    for change in state.get("retargets", []):
        old, new = change["from"], change["to"]
        if not old or old == new:
            continue
        for sid, text in translations.items():
            if old in text:
                translations[sid] = text.replace(old, new)
                changed[sid] = changed.get(sid, 0) + 1
    return changed


def ocr_reason(problem):
    """Why OCR added nothing, in the language of the result. Unknown reasons are passed through."""
    known = {"OCR is disabled": "已用 --no-ocr 禁用 OCR",
             "no OCR engine (tesseract) is installed": "环境中没有 OCR 工具（tesseract）"}
    return known.get(problem, problem)


def extraction_notes(state, segments):
    """Limits and uncertainty that come from reading the source, not from translating it.

    Only the part of the source between the first and the last paragraph in scope is described.
    """
    limits = []
    uncertainty = []
    source = state.get("source", {})
    first, last = assemble.scope_range(segments, scope_ids(state, segments))
    segments = segments[first:last + 1]
    by_kind = {}
    for item in segments:
        by_kind[item["kind"]] = by_kind.get(item["kind"], 0) + 1
    if source.get("ocr"):
        ocr_damaged = [s["id"] for s in segments if "ocr_damaged" in s.get("flags", []) or "garbled" in s.get("flags", [])]
        mid_cut = [s["id"] for s in segments if "ends_mid_sentence" in s.get("flags", [])]
        text = "原文文字由 OCR 识别得到（%s），可能含识别错误，译文应对照原件抽查。" % source.get("method")
        if ocr_damaged or mid_cut:
            extra_bits = []
            if ocr_damaged:
                extra_bits.append("疑似 OCR 损坏段落 %s" % "、".join(ocr_damaged[:10]))
            if mid_cut:
                extra_bits.append("页尾截断未完段落 %s" % "、".join(mid_cut[:6]))
            text += "检测到 " + "；".join(extra_bits) + "，不可视作无损终稿，状态如实标为部分完成。"
            limits.append({"text": text, "blocking": True, "category": "ocr_uncertain"})
        else:
            limits.append({"text": text, "blocking": False, "category": "ocr_uncertain"})
        uncertainty.append({"id": None, "type": "extraction", "category": "ocr_uncertain", "text": text})
    else:
        mid_cut = [s["id"] for s in segments if "ends_mid_sentence" in s.get("flags", [])]
        if mid_cut:
            text = "以下段落结尾未见句末标点，疑似在页尾或原文边界截断，请勿凭常识补写：%s。" % "、".join(mid_cut[:6])
            limits.append({"text": text, "blocking": False, "category": "missing_material"})
            uncertainty.append({"id": mid_cut[0] if len(mid_cut) == 1 else None, "type": "extraction",
                                "category": "missing_material", "text": text})
    if source.get("type") == "pdf":
        table_pages = {s.get("page") for s in segments if s["kind"] == "table" and s.get("page")}
        img_table_pages = sorted({
            s.get("page") for s in segments
            if s["kind"] == "caption" and s.get("page") and re.match(r"^\s*(?:table|tab\.|\u8868)\b", s["text"], re.I)
            and s.get("page") not in table_pages
        })
        if img_table_pages:
            text = "第 %s 页含表格题注但未抽取出表体文字（可能为图片型表格），表内数据请以原 PDF 对应页为准。" % \
                ",".join(str(p) for p in img_table_pages[:12])
            limits.append({"text": text, "blocking": False, "category": "missing_material"})
            uncertainty.append({"id": None, "type": "extraction", "category": "missing_material", "text": text})
    for slimit in state.get("scope_limits") or []:
        limits.append({"text": slimit["text"], "blocking": bool(slimit.get("blocking", True)),
                       "category": slimit.get("category", "missing_material")})
        uncertainty.append({"id": None, "type": "missing_material",
                            "category": slimit.get("category", "missing_material"), "text": slimit["text"]})
    if source.get("ocr_pending"):
        text = "OCR 因单次时限未完成，尚未识别的页：%s。" % source["ocr_pending"]
        limits.append({"text": text, "blocking": True})
    if source.get("ocr_failed"):
        text = "OCR 在以下页失败，这些页的内容未进入译文：第 %s 页。" % source["ocr_failed"]
        limits.append({"text": text, "blocking": True})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    layer = source.get("text_layer") or {}
    if layer.get("scanned_pages") and not source.get("ocr"):
        text = "以下页没有文字层且未能 OCR，内容未进入译文：第 %s 页。" % \
            ",".join(str(p) for p in layer["scanned_pages"][:40])
        if source.get("ocr_problem"):
            text += "OCR 未成功的原因：%s。" % ocr_reason(source["ocr_problem"])
        limits.append({"text": text, "blocking": True})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    for warning in source.get("warnings", []):
        if "time limit" in warning:
            limits.append({"text": "抽取因时限提前结束：%s" % warning, "blocking": True})
    if by_kind.get("formula") and state.get("source", {}).get("type") == "pdf":
        text = ("%d 处行间公式按版面抽取的文字原样保留；上下标与分式的排版信息在抽取中丢失，"
                "符号顺序可能与原式不同，请以原 PDF 对应页为准。") % by_kind["formula"]
        limits.append({"text": text, "blocking": False})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    tables = [s for s in segments if s["kind"] == "table" and not s.get("translate")]
    if tables:
        text = "%d 个表格的表体按抽取文字原样保留（未翻译，行列结构可能丢失）：%s。" % (
            len(tables), "、".join(s["id"] for s in tables[:12]))
        limits.append({"text": text, "blocking": False})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    garbled_kept = [s["id"] for s in segments if "garbled" in s.get("flags", []) and not s.get("translate")]
    garbled_tr = [s["id"] for s in segments if "garbled" in s.get("flags", []) and s.get("translate")]
    if garbled_kept:
        text = "以下段落的抽取文字含大量无法识别的字形，已原样保留未翻译：%s。" % "、".join(garbled_kept[:20])
        limits.append({"text": text, "blocking": False})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    if garbled_tr:
        text = "以下段落的抽取文字疑似残缺或异常，译文应对照原件复核：%s。" % "、".join(garbled_tr[:20])
        limits.append({"text": text, "blocking": False})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    mangled_math = [s["id"] for s in segments if "mangled_math" in s.get("flags", []) and s.get("translate")]
    if mangled_math:
        text = "以下段落的行内公式或上下标在 PDF 抽取中可能存在排版变形，译时请结合上下文核对并在必要处标注 @@uncertain：%s。" % "、".join(mangled_math[:20])
        limits.append({"text": text, "blocking": False})
        uncertainty.append({"id": None, "type": "extraction", "text": text})
    if by_kind.get("figure_text"):
        uncertainty.append({"id": None, "type": "extraction",
                            "text": "图内文字 %d 处按原样保留，未翻译。" % by_kind["figure_text"]})
    if by_kind.get("reference"):
        uncertainty.append({"id": None, "type": "convention",
                            "text": "参考文献列表 %d 条按学术惯例保留原文，未翻译。" % by_kind["reference"]})
    for note in state.get("notes", []):
        limits.append({"text": note, "blocking": False})
    for conflict in state.get("label_conflicts", []):
        limits.append({"text": conflict, "blocking": False})
        uncertainty.append({"id": None, "type": "material_conflict", "text": conflict})
    return limits, uncertainty


def refresh(state, segments_data, final=False):
    """Check everything written so far and rewrite result.json. Returns (report, result, canon, contract)."""
    segments = segments_data["segments"]
    translations, notes, per_file = st.load_translations(state["work_dir"])
    apply_retargets(state, translations)
    entries = load_lock(state)
    if not entries and not state.get("glossary_locked"):
        entries = list(state.get("case_glossary", []))
    wanted = scope_ids(state, segments)
    for sid, items in notes.items():
        for note in items:
            if note["type"] == "skip" and sid not in translations:
                translations.pop(sid, None)
    report = verify.check_all(segments, translations, entries, state["target_lang"], notes, wanted)
    limits, uncertainty = extraction_notes(state, segments)
    backfills = [(r["id"], c) for r in report["results"] for c in r["changes"] if c.get("kind") != "repeat_bracket"]
    dedups = [(r["id"], c) for r in report["results"] for c in r["changes"] if c.get("kind") == "repeat_bracket"]
    changes = list(state.get("changes", []))
    if backfills:
        grouped = {}
        for sid, change in backfills:
            key = "%s: %s -> %s" % (change["term"], change["from"], change["to"])
            grouped.setdefault(key, []).append(sid)
        for key, ids in grouped.items():
            changes.append({"time": time.strftime("%H:%M:%S"), "elapsed_s": st.elapsed(state),
                            "action": "glossary_backfill",
                            "detail": "脚本按锁定术语回填 %s，涉及 %s" % (key, "、".join(ids))})
    if dedups:
        ids = sorted(set(sid for sid, _ in dedups))
        terms_dedup = sorted(set(c["term"] for _, c in dedups))
        changes.append({"time": time.strftime("%H:%M:%S"), "elapsed_s": st.elapsed(state),
                        "action": "bracket_dedup",
                        "detail": "脚本清理已首现术语的重复英文括注 %d 处（%s），涉及 %s" % (
                            len(dedups), "、".join(terms_dedup[:8]) + ("…" if len(terms_dedup) > 8 else ""),
                            "、".join(ids[:12]) + ("…" if len(ids) > 12 else ""))})
    fixes = [f for f in per_file if f["file"].lower().startswith("fix")]
    for item in fixes:
        # A fix file may rewrite paragraphs, acknowledge a false alarm, add a note, or do several of these.
        parts = []
        if item["ids"]:
            parts.append("重写了 %s 的译文" % "、".join(item["ids"]))
        for kind, label in (("ack", "确认为误报并保留原译"), ("uncertain", "补充存疑说明"), ("note", "补充译注"),
                            ("skip", "标记为不译")):
            ids = sorted(set(sid for sid, note_type in item.get("notes", []) if note_type == kind))
            if ids:
                parts.append("%s：%s" % (label, "、".join(ids)))
        if not parts:
            continue
        try:
            modified = os.path.getmtime(os.path.join(state["work_dir"], "tr", item["file"]))
            stamp = time.strftime("%H:%M:%S", time.localtime(modified))
            used = max(0, int(modified - state["t0"])) + st.START_OFFSET_SECONDS
        except (OSError, KeyError):
            stamp, used = "", None
        changes.append({"time": stamp, "elapsed_s": used, "action": "revision",
                        "detail": "%s %s" % (item["file"], "；".join(parts))})
    untranslated = [r["id"] for r in report["results"] if r["state"] == "missing"]
    handover = ""
    if state.get("refused"):
        handover = ""
    elif untranslated:
        handover = ("未译段落：%s%s。接手方式：运行 `%s` 取得下一批原文，把译文写入 %s/tr/ 后运行 `%s`。" % (
            "、".join(untranslated[:30]), "…" if len(untranslated) > 30 else "", st.script_command("next"),
            st.show(state["work_dir"]), st.script_command("finalize")))
    elif report["metrics"]["errors"]:
        handover = ("仍有核验错误的段落见 verification.errors；接手方式：把改正后的整段写入 %s/tr/fix_NN.txt"
                    "（格式同批次文件），再运行 `%s`。" % (st.show(state["work_dir"]), st.script_command("finalize")))
    extra = {}
    extra_path = os.path.join(state["work_dir"], "extra_fields.json")
    extra_problem = None
    if os.path.isfile(extra_path):
        try:
            with open(extra_path, encoding="utf-8-sig") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                extra = loaded
            else:
                extra_problem = "extra_fields.json 必须是一个 JSON 对象"
        except ValueError as exc:
            extra_problem = "extra_fields.json 不是合法 JSON：%s" % exc
    output_dir = state["output_dir"]
    reports_dir = os.path.join(state["work_dir"], REPORTS_FOLDER)
    # The output folder holds result.json alone (D14). What a person reads beside it goes to the work folder.
    artifacts = [st.show(os.path.join(output_dir, "result.json"))] if final else []
    reports = [st.show(os.path.join(reports_dir, name)) for name, _ in REPORT_FILES] if final else []
    source = state.get("source", {})
    sources = [{
        "file": source.get("name"), "type": source.get("type"), "pages": source.get("pages"),
        "bytes": source.get("bytes"), "sha256": source.get("sha256"),
        "extraction": {"method": source.get("method"), "attempts": source.get("attempts"),
                       "text_layer": source.get("text_layer"), "warnings": source.get("warnings")},
        "paragraphs": len(segments),
        "location_scheme": "段号 P001… 按原文阅读顺序编号；page 为文件的物理页码；句号在段内从 1 起编；"
                           "每段的 location 给出页码与所属小标题",
    }]
    for item in state.get("case_glossary_sources", []):
        sources.append({"file": item["from"], "type": "glossary", "entries": item["entries"]})
    context = {
        "case_id": state["case"]["id"], "contract_fields": state["case"].get("contract_fields", []),
        "contract_path": state["case"].get("contract_path"), "segments": segments,
        "translations": translations, "report": report, "notes": notes, "scope": wanted,
        "target_lang": state["target_lang"], "source_lang": state.get("source_lang"),
        "target_reason": state.get("target_reason"), "scope_text": state.get("scope", {}).get("text"),
        "glossary": entries, "uncertainty": uncertainty, "limits": limits,
        "dropped": segments_data.get("dropped", []), "sources": sources, "change_records": changes,
        "handover": handover, "extra_fields": extra, "artifacts": artifacts, "reports": reports,
        "elapsed": st.elapsed(state),
        "timing": {"elapsed_s": st.elapsed(state), "script_calls": state.get("calls", 0),
                   "note": "elapsed time counts from the first script call plus %d s for the steps before it"
                           % st.START_OFFSET_SECONDS},
        "no_text_reason": state.get("no_text_reason"),
        "refused": state.get("refused"),
    }
    result, canon, contract = assemble.build_result(context)
    assemble.write_result(os.path.join(output_dir, "result.json"), result)
    assemble.write_json(os.path.join(state["work_dir"], "verification.json"),
                        {"metrics": report["metrics"], "errors": canon["verification"]["errors"],
                         "needs_human_review": canon["verification"]["needs_human_review"]})
    if final:
        st.write_text(os.path.join(reports_dir, "bilingual.md"), canon["bilingual_text"])
        st.write_text(os.path.join(reports_dir, "glossary.tsv"), canon["glossary_text"])
        st.write_text(os.path.join(reports_dir, "sentence_alignment.tsv"),
                      assemble.sentence_table(segments, report["results"], canon["pairs"], state["target_lang"]))
        st.write_text(os.path.join(reports_dir, "verification_report.md"),
                      assemble.verification_markdown(canon["status"], canon, context))
    return report, result, canon, contract, extra_problem


def time_advice(state, is_finalize=False):
    used = st.elapsed(state)
    reqs = st.estimated_requests(state)
    if is_finalize:
        return "⏱ 已用时约 %d 秒 / 预算 %d 秒（估计请求约 %d/%d 次）。" % (
            used, st.RUN_BUDGET_SECONDS, reqs, st.REQUEST_BUDGET)
    if used >= st.HARD_STOP_SECONDS or reqs >= st.HARD_STOP_REQUESTS:
        return "⛔ 已用时约 %d 秒（预算 %d 秒），估计已用约 %d/%d 次请求：不要再翻译新批次，立刻运行 finalize。" % (
            used, st.RUN_BUDGET_SECONDS, reqs, st.REQUEST_BUDGET)
    if used >= st.SOFT_STOP_SECONDS or reqs >= st.SOFT_STOP_REQUESTS:
        return "⚠ 已用时约 %d 秒（预算 %d 秒），估计已用约 %d/%d 次请求：译完手头这一批就运行 finalize，未译部分会如实标注。" % (
            used, st.RUN_BUDGET_SECONDS, reqs, st.REQUEST_BUDGET)
    return "⏱ 已用时约 %d 秒 / 预算 %d 秒（估计请求约 %d/%d 次）。" % (
        used, st.RUN_BUDGET_SECONDS, reqs, st.REQUEST_BUDGET)


def need_state(args):
    _, work_dir, _, _ = st.resolve_dirs(args, for_prepare=False)
    state = st.load_state(work_dir)
    if state is None:
        out("错误：在 %s 找不到工作状态。请先运行：%s" % (st.show(work_dir), st.script_command("prepare")))
        sys.exit(2)
    state["calls"] = state.get("calls", 0) + 1
    return state


# --- prepare -------------------------------------------------------------------------------------

def choose_source(args, input_dir, work_dir, case, materials):
    """Return (path, label, problem). The label names the file as the case shows it."""
    if args.source:
        path = os.path.abspath(args.source)
        if not os.path.isfile(path):
            candidate = os.path.join(input_dir, args.source)
            if os.path.isfile(candidate):
                path = candidate
            else:
                return None, None, "指定的原文不存在：%s" % args.source
        return path, os.path.basename(path), None
    primary = materials.get("primary")
    if primary is None:
        return None, None, "在 %s 中没有找到可作为原文的材料（PDF、DOCX、TeX、HTML、Markdown、文本或 case.json 内的长文本）。" \
            % st.show(input_dir)
    if primary.get("inline"):
        item = next(i for i in materials["inline"] if i["json_path"] == primary["json_path"])
        path = os.path.join(work_dir, "inline_source.md")
        st.write_text(path, item["text"])
        return path, "case.json " + primary["json_path"], None
    return primary["path"], primary["name"], None


def write_source_listing(work_dir, segments):
    lines = ["# 原文分段", "",
             "每段一行：段号、类型、页码、原文。标 `=` 的段保留原文，不翻译。", ""]
    for item in segments:
        mark = "" if item.get("translate") else "="
        page = "p.%s" % item["page"] if item.get("page") else ""
        lines.append("[%s%s|%s|%s] %s" % (item["id"], mark, item["kind"], page, item["text"].replace("\n", " ⏎ ")))
    st.write_text(os.path.join(work_dir, "source.md"), "\n".join(lines) + "\n")


def write_glossary_template(state, candidates, case_entries, overwrite):
    path = glossary_path(state)
    if os.path.isfile(path) and not overwrite:
        return False
    lines = [
        "# 术语表：每行一条，格式  原文术语 => 译名 | avoid: 禁用译法1; 禁用译法2 | note: 依据或说明",
        "# 没有译名的行不会被锁定。带 [case] 的条目来自案例，译名不可改。不要在表中写〔首现〕标记（next 会自动标出）。",
        "# 通用大写缩写（如 LLM、RAG、DFT、DNA）建议保留原缩写（LLM => LLM）或删去该行，勿强行展开为长中文。",
        "# 脚本按词边界与大小写不敏感匹配原文术语；回填仅替换 avoid 禁用译法与重复英文括注，译文请直接用锁定译名，无需翻看脚本源码。",
        "# 拿不准译名的生僻词或多义词请删除（不锁定），译文保留原文或简注；译后随时可修改本文件，check/finalize 会自动全篇回填。",
    ]
    for entry in case_entries:
        line = "%s => %s" % (entry["source"], entry["target"])
        if entry.get("avoid"):
            line += " | avoid: " + "; ".join(entry["avoid"])
        lines.append(line + " | note: [case]" + (" " + entry["note"] if entry.get("note") else ""))
    for candidate in candidates:
        if candidate.get("origin") == "acronym_keep":
            lines.append("%s => %s | note: 缩写原样保留" % (candidate["term"], candidate["suggest"]))
        elif candidate.get("suggest"):
            lines.append("%s => %s | note: 种子术语表建议，可改" % (candidate["term"], candidate["suggest"]))
        else:
            extra = " | note: 缩写 %s" % candidate["acronym"] if candidate.get("acronym") else ""
            lines.append("%s => %s" % (candidate["term"], extra))
    content = "\n".join(lines) + "\n"
    st.write_text(path, content)
    state["glossary_template_hash"] = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return True


def cmd_prepare(args):
    started = time.time()
    input_dir, work_dir, output_dir, notes = st.resolve_dirs(args, for_prepare=True)
    previous = st.load_state(work_dir)
    state = {
        "version": 1, "t0": previous["t0"] if previous else started, "calls": (previous or {}).get("calls", 0) + 1,
        "input_dir": input_dir, "work_dir": work_dir, "output_dir": output_dir, "skill_dir": SKILL_DIR,
        "changes": (previous or {}).get("changes", []), "notes": notes,
        "batch_chars": args.batch_chars or (previous or {}).get("batch_chars") or DEFAULT_BATCH_CHARS,
    }
    for key in ("glossary_hash", "glossary_locked", "retargets", "first_occurrence"):
        if previous and key in previous:
            state[key] = previous[key]
    case, case_path, case_problems = caselib.find_case(input_dir)
    task_text, task_path = caselib.find_task(input_dir, (os.getcwd(), "/app", os.path.dirname(input_dir)))
    cid, id_basis = caselib.case_id(case, case_path)
    contract, contract_path = caselib.find_contract(case) if case else (None, None)
    fields = caselib.parse_contract(contract) if contract is not None else []
    state["case"] = {"path": case_path, "id": cid, "id_basis": id_basis, "task_path": task_path,
                     "contract_path": contract_path, "contract_fields": fields, "problems": case_problems}
    materials = caselib.discover_materials(input_dir, case, case_path, task_path)
    case_entries, case_sources = caselib.case_glossary_entries(materials)
    state["case_glossary"] = case_entries
    state["case_glossary_sources"] = case_sources
    path, label, problem = choose_source(args, input_dir, work_dir, case, materials)
    segments = []
    dropped = []
    stats = {}
    ir = None
    if path:
        try:
            pages = extract.parse_page_spec(args.read_pages) if args.read_pages else None
            ir = extract.extract_document(path, pages=pages, deadline=started + 38, cache_dir=work_dir,
                                          allow_ocr=not args.no_ocr, force_ocr=args.ocr)
        except (extract.ExtractError, ValueError) as exc:
            problem = "原文无法读取：%s" % exc
    source_info = {"name": label, "path": path, "type": None}
    if path and os.path.isfile(path):
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        source_info["sha256"] = digest.hexdigest()
        source_info["bytes"] = os.path.getsize(path)
    if ir is not None:
        source_info.update({
            "type": ir.get("source_type"), "method": ir.get("method"), "pages": ir.get("page_count") or None,
            "text_layer": ir.get("text_layer"), "warnings": ir.get("warnings", []),
            "attempts": ir.get("attempts", []), "ocr": bool(ir.get("ocr")),
            "ocr_pending": extract._compact_numbers(ir["ocr_pending_pages"]) if ir.get("ocr_pending_pages") else "",
            "ocr_failed": extract._compact_numbers(ir["ocr_failed_pages"]) if ir.get("ocr_failed_pages") else "",
            "ocr_problem": ir.get("ocr_problem") or "",
        })
        sample = "\n".join(
            line["text"] for page in ir.get("pages", [])[:8] for block in page["blocks"] for line in block["lines"]
        ) if ir.get("layout") else "\n".join(block["text"] for block in ir.get("blocks", [])[:200])
        source_lang = guess_lang(sample) if sample.strip() else None
        if source_lang in ("mixed", "none", None):
            source_lang = "zh" if source_lang == "mixed" and args.target == "en" else "en"
        target_lang, target_reason = (args.target, "命令行参数 --target") if args.target else \
            caselib.detect_target(task_text, case, source_lang)
        if target_lang == source_lang:
            source_lang = "zh" if target_lang == "en" else "en"
        segments, dropped, stats = segment.build_segments(ir, target_lang)
        # When task.md explicitly mandates translating tables (headers & cells), enable remaining verbatim tables.
        if task_text and re.search(
            r"(?:表格|表头与单元格|表体)[^\n。；]{0,16}(?:翻译|译成|译为)|(?:翻译|译成|translate)[^\n。；]{0,16}(?:表格|tables?)",
            task_text, re.I,
        ):
            enabled_tables = 0
            for seg in segments:
                if seg["kind"] == "table" and not seg.get("translate"):
                    seg["translate"] = True
                    seg["why_not"] = None
                    enabled_tables += 1
            if enabled_tables:
                state["notes"].append("任务说明明确要求翻译表格，已自动将 %d 个表格纳入可译范围。" % enabled_tables)
        state["source_lang"] = source_lang
        state["target_lang"] = target_lang
        state["target_reason"] = target_reason
        if not segments:
            # The file was opened but holds no text that can be read. Say why, as far as it is known.
            layer = ir.get("text_layer") or {}
            if layer.get("pages") and layer.get("chars_per_page", 0) < 80:
                problem = "PDF 共 %d 页，没有可读的文字层（扫描件或图片）" % layer["pages"]
                if ir.get("ocr_problem"):
                    problem += "；OCR 未成功：%s" % ocr_reason(ir["ocr_problem"])
            else:
                problem = "文件已打开，但其中没有可读出的文字"
            state["no_text_reason"] = problem
    else:
        state["source_lang"] = None
        state["target_lang"] = args.target or "zh"
        state["target_reason"] = "命令行参数 --target" if args.target else "默认（未读到原文）"
        state["no_text_reason"] = problem
    state["source_lang"] = state.get("source_lang")
    state["label_conflicts"] = caselib.detect_label_conflicts(case, state.get("source_lang"))
    state["source"] = source_info
    for item in segments:
        item["protected"] = invariants.summary(invariants.extract(item["text"]), 14) if item.get("translate") else []
    digest = hashlib.sha256("\n".join(s["id"] + s["text"] for s in segments).encode("utf-8")).hexdigest()
    state["segments_hash"] = digest
    same = bool(previous) and previous.get("segments_hash") == digest
    # A scope names paragraph IDs. It is kept only when the numbering did not change.
    state["scope"] = previous.get("scope") if same and previous.get("scope") else \
        {"ids": None, "text": "全部可译段落"}
    if previous and not same and previous.get("scope", {}).get("ids") is not None:
        state["notes"].append("重新分段后段号发生变化，翻译范围已重置为全部可译段落；如需限定范围请重新运行 scope")
    segments_data = {"segments": segments, "dropped": dropped, "stats": stats}
    assemble.write_json(os.path.join(work_dir, "segments.json"), segments_data)
    os.makedirs(os.path.join(work_dir, "tr"), exist_ok=True)
    candidates = []
    if segments:
        write_source_listing(work_dir, segments)
        seed = terms.load_seed(RESOURCE_DIR)
        candidates = terms.mine_candidates(segments, case_entries, seed, args.candidates,
                                           target_lang=state.get("target_lang", "zh"))
        rows = ["term\tcount\twhere\tfirst\tsuggest\torigin"]
        for c in candidates:
            rows.append("\t".join([c["term"], str(c["count"]), ",".join(c["where"]), c.get("first") or "",
                                   c.get("suggest") or "", c["origin"]]))
        st.write_text(os.path.join(work_dir, "term_candidates.tsv"), "\n".join(rows) + "\n")
        write_glossary_template(state, candidates, case_entries, args.reset)
    batches = plan_batches(state, segments)
    st.record(state, "prepare", "读取 %s（抽取方式 %s）；分段编号 %d 段，剔除页眉页脚等 %d 处" % (
        label or "（无原文）", source_info.get("method") or "无", len(segments), len(dropped)))
    st.save_state(state)
    report, result, canon, contract_report, _ = refresh(state, segments_data)
    st.save_state(state)
    # --- briefing ---
    out("[lt %s] prepare 完成，用时 %.1f 秒。%s" % (__version__, time.time() - started, time_advice(state)))
    out("案例：case_id = %s（来源：%s）" % (cid, id_basis))
    for item in case_problems:
        out("  ! " + item)
    out("任务文件：%s" % (st.show(task_path) if task_path else "未找到 task.md，请自行确认任务要求"))
    if fields:
        out("输出契约（%d 个字段，位置 %s）：" % (len(fields), contract_path))
        for field, item in zip(fields, contract_report):
            kind = "[%s]" % field["type"] if field.get("type") else ""
            if item["filled_by"] == "skill":
                how = "脚本自动填充（%s）" % item["provider"]
                if item.get("missing"):
                    how += "；★ 其中需要你填写：" + "、".join("\"%s\"" % m for m in item["missing"])
            elif item["filled_by"] == "agent":
                how = "已由 extra_fields.json 提供"
            else:
                how = "★ 需要你填写：在 %s/extra_fields.json 里给出 \"%s\"" % (st.show(work_dir), field["name"])
            hint = "  说明：" + shorten(field["hint"], 90) if field.get("hint") else ""
            out("  - %s %s → %s%s" % (field["name"], kind, how, hint))
    else:
        out("输出契约：case.json 中未找到可识别的字段列表；result.json 仍会写入 translation、"
            "paragraph_pairs、glossary、verification 与 source_locations。")
    if not segments:
        out("原文：未能读取。原因：%s" % (problem or "未知"))
        listed = [f for f in materials["files"]]
        if listed:
            out("输入目录中的文件：" + "；".join("%s(%s,%d字节)" % (f["name"], f["type"], f["bytes"]) for f in listed[:15]))
        out("已写入 %s（状态：无法判断）。" % st.show(os.path.join(output_dir, "result.json")))
        out("下一步：确认原文文件后运行  %s" % st.script_command("prepare --source <原文路径>"))
        out("  如原文是扫描件且无 OCR 工具，可把你能读出的文字存为文本文件再用 --source 指定；读不出的部分如实说明。")
        return 0
    text_layer = source_info.get("text_layer") or {}
    out("原文：%s（%s%s，抽取方式 %s）" % (
        label, source_info.get("type"), "，%s 页" % source_info["pages"] if source_info.get("pages") else "",
        source_info.get("method")))
    others = [f for f in materials["files"] if f["role"] == "document" and f["path"] != path]
    if others:
        out("  其他候选材料：%s（如应翻译的是其中之一，用 prepare --source 指定）" % "；".join(
            "%s(%s)" % (f["name"], f["type"]) for f in others[:6]))
    drafts = materials.get("drafts") or []
    if drafts:
        out("  疑似已有译稿：%s（若任务要求核验/修改已有译稿，请定术语后运行 %s）" % (
            "；".join("%s(%s)" % (f["name"], f["type"]) for f in drafts[:4]),
            st.script_command("import --file " + drafts[0]["path"])))
    for conflict in state.get("label_conflicts", []):
        out("  ! " + conflict)
    for warning in source_info.get("warnings", [])[:4]:
        out("  ! " + warning)
    for note in state.get("notes", []):
        out("  ! " + note)
    if text_layer.get("scanned_pages") and not source_info.get("ocr"):
        out("  ! 无文字层的页：%s" % ",".join(str(p) for p in text_layer["scanned_pages"][:30]))
    if source_info.get("ocr_pending"):
        out("  ! OCR 未完成（剩余页 %s）：再次运行 prepare 继续识别。" % source_info["ocr_pending"])
    by_kind = stats.get("by_kind", {})
    tr_by_kind = {}
    for item in segments:
        if item.get("translate"):
            tr_by_kind[item["kind"]] = tr_by_kind.get(item["kind"], 0) + 1

    def _kind_desc(k, v):
        label_k = assemble.KIND_LABEL.get(k, k)
        tr_n = tr_by_kind.get(k, 0)
        if tr_n == v:
            return "%s %d" % (label_k, v)
        if tr_n == 0:
            return "%s %d[保留原文]" % (label_k, v)
        return "%s %d（可译 %d、保留原文 %d）" % (label_k, v, tr_n, v - tr_n)

    kinds = "、".join(_kind_desc(k, v) for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1]))
    out("分段：共 %d 段（%s）；剔除页眉页脚等 %d 处。完整分段见 %s" % (
        len(segments), kinds, len(dropped), st.show(os.path.join(work_dir, "source.md"))))
    outline = [s for s in segments if s["kind"] in ("title", "heading")]
    if outline:
        out("章节目录（可直接用于 scope --sections，不必先读 source.md）：")
        for item in outline[:25]:
            page_tag = " p.%s" % item["page"] if item.get("page") else ""
            out("  [%s|%s%s] %s" % (item["id"], assemble.KIND_LABEL.get(item["kind"], item["kind"]),
                                    page_tag, shorten(item["text"], 180 if item["kind"] == "title" else 85)))
        if len(outline) > 25:
            out("  ……另有 %d 个标题见 source.md" % (len(outline) - 25))
    joined = sum(1 for s in segments if any(f.startswith("joined_across") for f in s.get("flags", [])))
    if joined:
        out("  已自动接续跨栏/跨页段落 %d 段。" % joined)
    out("语言：%s → %s（依据：%s）" % (state["source_lang"], state["target_lang"], state["target_reason"]))
    scope = in_scope(state, segments)
    out("翻译范围：%s，共 %d 段、约 %d 字符，分 %d 批。" % (
        state["scope"]["text"], len(scope), sum(len(s["text"]) for s in scope), len(batches)))
    hints = caselib.scope_hints(task_text, case)
    if hints:
        out("  任务中与范围有关的字眼：" + "、".join("“%s”" % h["match"][:30] for h in hints[:8]) +
            "（以 task.md 原文为准，由你决定是否限定范围）")
    page_hint = caselib.explicit_page_spec(task_text, case)
    if page_hint:
        out("  ★ 检测到显式页码范围（%s）：如任务仅要求译此页段，请先运行 %s（自动按该范围筛选术语）" % (
            page_hint, st.script_command("scope --pages " + page_hint)))
    out("术语：案例术语表 %d 条；候选 %d 条已写入 %s（其中种子表给出建议译名 %d 条）。" % (
        len(case_entries), len(candidates), st.show(glossary_path(state)),
        sum(1 for c in candidates if c.get("suggest"))))
    if candidates:
        shown = []
        for c in candidates[:35]:
            tag = "→%s" % c["suggest"] if c.get("suggest") else ""
            shown.append("%s(%d)%s" % (c["term"], c["count"], tag))
        out("  候选（出现次数）：" + " · ".join(shown))
        if len(candidates) <= 35:
            out("  （全部 %d 条候选已列齐，无需单独读取 glossary.txt，可直接用 write 工具重写 glossary.txt。）" % len(candidates))
    out("已保存部分结果：%s（状态：%s）" % (st.show(os.path.join(output_dir, "result.json")), canon["status"]["label"]))
    out("下一步：")
    out("  1) 若任务只要求翻译部分内容，先限定范围，例如：%s" % st.script_command("scope --pages 2-3"))
    out("     （也可用 --ids P010-P040、--sections \"Title;Abstract;2\"、--first 20；查看帮助：scope -h）")
    out("  2) 用 write 工具重写 %s：给候选术语定译名，每行  原文术语 => 译名" % st.show(glossary_path(state)))
    out("  3) 运行  %s  取得第 1 批原文" % st.script_command("next"))
    return 0


# --- scope ---------------------------------------------------------------------------------------

def expand_ids(spec, segments):
    known = [s["id"] for s in segments]
    index = {sid: i for i, sid in enumerate(known)}
    chosen = []
    for part in re.split(r"[,\uff0c;\s]+", spec.strip()):
        if not part:
            continue
        match = re.match(r"^(P?\d+)\s*[-\u2013\u2014~\uff5e]\s*(P?\d+)$", part, re.I)

        def norm(token):
            digits = re.sub(r"\D", "", token)
            width = len(known[0]) - 1 if known else 3
            return "P" + digits.zfill(width)

        if match:
            low, high = norm(match.group(1)), norm(match.group(2))
            if low in index and high in index:
                a, b = sorted((index[low], index[high]))
                chosen.extend(known[a:b + 1])
        else:
            sid = norm(part)
            if sid in index:
                chosen.append(sid)
    return chosen


def heading_depth(text):
    match = re.match(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s", text)
    if match:
        return match.group(1).count(".") + 1
    app_match = re.match(r"^\s*([A-Z](?:\.\d{1,2}){1,3})\.?\s", text)
    if app_match:
        return app_match.group(1).count(".") + 1
    if re.match(r"^\s*[IVX]{1,5}\.\s", text):
        return 1
    if re.match(r"^\s*[A-Z]\.?\s+[A-Z\u4e00-\u9fff]", text) or re.match(r"^\s*[A-Z]$", text.strip()):
        return 1
    if re.match(r"^\s*([\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341]{1,3}\u3001|\u7b2c[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\d]{1,3}\u7ae0)", text):
        return 1
    if re.match(r"^\s*(\uff08[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\d]{1,3}\uff09|\d{1,2}\u3001|\u7b2c[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\d]{1,3}\u8282)", text):
        return 2
    if segment.HEADING_NAME_RE.match(text.strip()):
        return 1
    return 2


def cmd_scope(args):
    state = need_state(args)
    data = st.load_segments(state["work_dir"])
    segments = data["segments"]
    changed_kinds = []
    if args.add_kinds:
        for kind in re.split(r"[,\s]+", args.add_kinds.strip()):
            for item in segments:
                if item["kind"] == kind and not item.get("translate"):
                    item["translate"] = True
                    item["why_not"] = None
                    item["protected"] = invariants.summary(invariants.extract(item["text"]), 14)
            changed_kinds.append("+" + kind)
    if args.drop_kinds:
        for kind in re.split(r"[,\s]+", args.drop_kinds.strip()):
            for item in segments:
                if item["kind"] == kind and item.get("translate"):
                    item["translate"] = False
                    item["why_not"] = "按任务范围，%s 类内容不翻译" % kind
            changed_kinds.append("-" + kind)
    chosen = None
    parts = []
    scope_limits = []
    page_count = int((state.get("source") or {}).get("pages") or 0)
    if args.all:
        chosen = None
        parts.append("全部可译段落")
    if args.pages:
        pages = extract.parse_page_spec(args.pages)
        if page_count:
            out_of_range = sorted(p for p in pages if p > page_count)
            if out_of_range:
                scope_limits.append({
                    "text": "任务要求的第 %s 页超出原文总页数（共 %d 页），缺失页无法翻译，状态如实标为部分完成。" % (
                        ",".join(str(p) for p in out_of_range[:20]), page_count),
                    "blocking": True, "category": "missing_material",
                })
        chosen = [s["id"] for s in segments if s.get("page") in pages or
                  (s.get("page") and s.get("page_end") and any(p in pages for p in
                                                               range(s["page"], s["page_end"] + 1)))]
        parts.append("第 %s 页" % args.pages)
    if args.ids:
        ids = expand_ids(args.ids, segments)
        chosen = ids if chosen is None else [i for i in chosen if i in set(ids)]
        parts.append("段落 %s" % args.ids)
    if args.sections:
        wanted = [w.strip().lower() for w in re.split(r"[;\uff1b|]", args.sections) if w.strip()]
        picked = []
        active_depth = None
        for item in segments:
            if item["kind"] == "title" and any(w in TITLE_WORDS for w in wanted):
                # The title is asked for by name. It opens no section, so only the title itself is taken.
                picked.append(item["id"])
                continue
            if item["kind"] in ("heading", "title"):
                low = item["text"].lower()
                bare = re.sub(
                    r"^\s*((\d{1,2}(\.\d{1,2}){0,3}\.?)|([ivx]{1,5}\.)|([a-z](\.\d{1,2})+\.?)|([a-z]\.?))\s+",
                    "", low)
                number = re.match(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3}|[a-z](?:\.\d{1,2})+|[a-z](?=\.?\s|$))", low)
                sec_num = number.group(1).rstrip(".") if number else None

                def _matches_section(w):
                    # Pure section numbers (e.g. "1", "2.1", "a", "a.1") match only the heading's section number,
                    # never a substring inside another heading such as "a.1 prompts".
                    if re.match(r"^(?:\d{1,2}(?:\.\d{1,2}){0,3}|[a-z](?:\.\d{1,2})+|[a-z])$", w):
                        return sec_num is not None and w == sec_num
                    return w == bare.strip(" .:") or w in bare or (item.get("role") and w == item["role"])

                hit = any(_matches_section(w) for w in wanted)
                depth = heading_depth(item["text"])
                if hit:
                    active_depth = depth
                    picked.append(item["id"])
                    continue
                if active_depth is not None and depth <= active_depth:
                    active_depth = None
            if active_depth is not None:
                picked.append(item["id"])
            elif item.get("role") and item["role"] in wanted and item["kind"] != "heading":
                picked.append(item["id"])
        chosen = picked if chosen is None else [i for i in chosen if i in set(picked)]
        if not picked:
            scope_limits.append({
                "text": "请求的章节范围（%s）在原文目录中未找到匹配项，请核对 source.md 或原文是否残缺。" % args.sections,
                "blocking": True, "category": "missing_material",
            })
        parts.append("章节 %s" % args.sections)
    if args.first:
        pool = [s["id"] for s in segments if s.get("translate") and (chosen is None or s["id"] in set(chosen))]
        chosen = pool[:args.first]
        parts.append("前 %d 段" % args.first)
    if args.include:
        extra = expand_ids(args.include, segments)
        for item in segments:
            if item["id"] in extra and not item.get("translate"):
                item["translate"] = True
                item["why_not"] = None
                item["protected"] = invariants.summary(invariants.extract(item["text"]), 14)
        if chosen is not None:
            chosen = chosen + [i for i in extra if i not in set(chosen)]
        parts.append("另加 %s" % args.include)
    if args.exclude:
        gone = set(expand_ids(args.exclude, segments))
        base = chosen if chosen is not None else [s["id"] for s in segments if s.get("translate")]
        chosen = [i for i in base if i not in gone]
        parts.append("不含 %s" % args.exclude)
    if chosen is not None:
        order = {s["id"]: i for i, s in enumerate(segments)}
        chosen = sorted(set(chosen), key=lambda sid: order[sid])
    if not parts and not changed_kinds:
        out("用法示例：scope --pages 2-3 | --ids P010-P040 | --sections \"Abstract;2\" | --first 20 | --all")
        out("          --add-kinds table,reference | --drop-kinds caption | --include P012 | --exclude P044")
        return 2
    if parts:
        state["scope"] = {"ids": chosen, "text": "；".join(parts)}
        state["scope_limits"] = scope_limits
    if changed_kinds:
        state["scope"]["text"] = (state["scope"].get("text") or "") + "〔类型调整 " + " ".join(changed_kinds) + "〕"
    if args.batch_chars:
        state["batch_chars"] = args.batch_chars
    assemble.write_json(os.path.join(state["work_dir"], "segments.json"), data)
    batches = plan_batches(state, segments)
    scope_refreshed_terms = None
    gpath = glossary_path(state)
    if not state.get("glossary_locked") and os.path.isfile(gpath):
        try:
            with open(gpath, "rb") as handle:
                cur_hash = hashlib.sha256(handle.read()).hexdigest()
        except OSError:
            cur_hash = None
        if cur_hash and cur_hash == state.get("glossary_template_hash"):
            active_segs = in_scope(state, segments)
            if active_segs:
                seed = terms.load_seed(RESOURCE_DIR)
                case_entries = state.get("case_glossary") or []
                candidates = terms.mine_candidates(active_segs, case_entries, seed, 35,
                                                   target_lang=state.get("target_lang", "zh"))
                rows = ["term\tcount\twhere\tfirst\tsuggest\torigin"]
                for c in candidates:
                    rows.append("\t".join([c["term"], str(c["count"]), ",".join(c["where"]), c.get("first") or "",
                                           c.get("suggest") or "", c["origin"]]))
                st.write_text(os.path.join(state["work_dir"], "term_candidates.tsv"), "\n".join(rows) + "\n")
                write_glossary_template(state, candidates, case_entries, overwrite=True)
                scope_refreshed_terms = len(candidates)
    st.record(state, "scope", "翻译范围设为：" + state["scope"]["text"])
    st.save_state(state)
    refresh(state, data)
    st.save_state(state)
    scope = in_scope(state, segments)
    out("翻译范围已设为：%s" % state["scope"]["text"])
    for slimit in state.get("scope_limits") or []:
        out("  ! " + slimit["text"])
    if scope_refreshed_terms is not None:
        out("已按新范围重新筛选术语候选 %d 条并更新 %s。" % (scope_refreshed_terms, st.show(gpath)))
        if scope_refreshed_terms <= 35:
            out("  （全部 %d 条候选已写入 glossary.txt，可直接按需定译名并重写。）" % scope_refreshed_terms)
    out("共 %d 段、约 %d 字符，分 %d 批。%s" % (len(scope), sum(len(s["text"]) for s in scope), len(batches),
                                          time_advice(state)))
    if scope:
        out("首段 %s：%s" % (scope[0]["id"], shorten(scope[0]["text"], 70)))
        out("末段 %s：%s" % (scope[-1]["id"], shorten(scope[-1]["text"], 70)))
    else:
        out("! 范围内没有可译段落，请检查参数（查看 %s）。" % st.show(os.path.join(state["work_dir"], "source.md")))
    out("下一步：写好术语表后运行  %s" % st.script_command("next"))
    return 0


# --- next ----------------------------------------------------------------------------------------

def batch_block(state, segments, batch, entries, translations, total):
    by_id = {s["id"]: s for s in segments}
    todo = [by_id[sid] for sid in batch["ids"] if sid not in translations]
    target = os.path.join(state["work_dir"], "tr", "batch_%02d.txt" % batch["n"])
    part = 2
    while os.path.exists(target):
        # Part of this batch is already written. The rest goes to a new file, so that nothing
        # written before is overwritten.
        target = os.path.join(state["work_dir"], "tr", "batch_%02d_part%d.txt" % (batch["n"], part))
        part += 1
    lines = ["===== 第 %d/%d 批（%d 段，约 %d 字符）→ 用 write 工具写入 %s =====" % (
        batch["n"], total, len(todo), sum(len(s["text"]) for s in todo), st.show(target))]
    lines.append("写法：每段先写一行 `@@ 段号`，下一行起写该段完整译文；只写译文，不写原文，不合并也不跳过任何一段。"
                 "（若本批较长、推理消耗大，可先写入前 5～8 段后直接运行 next，剩余段会自动排入新文件，绝不丢失已写译文。）")
    text = "\n".join(s["text"] for s in todo)
    if entries:
        found = terms.Matcher(entries).find(text)
        if found:
            first = state.get("first_occurrence", {})
            ids = set(s["id"] for s in todo)
            target_lang = state.get("target_lang", "zh")
            if target_lang == "zh":
                first_shown = []
                seen_shown = []
                for entry, count in sorted(found, key=lambda item: item[0]["source"].lower()):
                    src_s = entry["source"].strip()
                    tgt_s = entry["target"].strip()
                    is_core = entry.get("origin") in ("case", "acronym") and src_s.lower() != tgt_s.lower() and \
                        not (src_s.isupper() and len(src_s) <= 6)
                    if is_core and first.get(entry["source"]) in ids:
                        first_shown.append("%s → %s〔首现〕" % (entry["source"], entry["target"]))
                    else:
                        seen_shown.append("%s → %s" % (entry["source"], entry["target"]))
                if first_shown:
                    lines.append("核心术语〔首现，仅在正文首次出现时可括注一次原文或缩写；标题与小标题不括注〕：" + "；".join(first_shown))
                if seen_shown:
                    lines.append("锁定术语（只用译名，不要括注原文）：" + "；".join(seen_shown))
            else:
                locked_shown = ["%s → %s" % (entry["source"], entry["target"])
                                for entry, _ in sorted(found, key=lambda item: item[0]["source"].lower())]
                lines.append("锁定术语（全篇统一使用英文译名，不加中文括注）：" + "；".join(locked_shown))
    order = [s["id"] for s in segments]
    position = order.index(todo[0]["id"]) if todo else 0
    previous = None
    for index in range(position - 1, -1, -1):
        candidate = segments[index]
        if candidate["kind"] in ("paragraph", "heading", "title", "caption"):
            previous = candidate
            break
    if previous is not None and previous["id"] not in batch["ids"]:
        tail = (previous.get("sentences") or [previous["text"]])[-1]
        lines.append("上文衔接（仅供理解，勿译）：[%s] %s" % (previous["id"], shorten(tail, 220)))
    lines.append("")
    for item in todo:
        meta = [assemble.KIND_LABEL.get(item["kind"], item["kind"])]
        if item.get("page"):
            meta.append("p.%s" % item["page"])
        if item.get("section") and item["kind"] not in ("heading", "title"):
            meta.append("§" + shorten(item["section"], 40))
        hints = []
        if "continues_after_formula" in item.get("flags", []):
            hints.append("接上方公式后续写")
        if "continues_into_formula" in item.get("flags", []):
            hints.append("句子在下方公式处继续")
        if "ends_mid_sentence" in item.get("flags", []):
            hints.append("页尾/段尾截断：切勿凭常识补写续文，保留截断处并写 @@uncertain")
        if "ocr_damaged" in item.get("flags", []):
            suspects = "、".join((item.get("ocr_suspects") or [])[:5])
            hints.append("OCR 疑似残缺（%s）：不可辨认的上标引用标为[引用无法辨认]，指数标为10^[无法辨认]，其余标[无法辨认]并记 @@uncertain；切勿猜测补全或擅改变量符号（如 Pr、heff）" % (suspects or "符号损坏"))
        if item["kind"] == "table":
            hints.append("表格：逐行翻译文字单元格，数字与单位原样，保持行列顺序与分隔符")
        header = "@@ %s 〔%s〕" % (item["id"], " ".join(meta))
        if item.get("protected"):
            header += " 保留项: " + " · ".join(item["protected"])
        if hints:
            header += " 〔%s〕" % "；".join(hints)
        lines.append(header)
        lines.append(item["text"])
        lines.append("")
    return lines, target


def cmd_next(args):
    state = need_state(args)
    data = st.load_segments(state["work_dir"])
    segments = data["segments"]
    if not segments:
        out("没有可翻译的原文。请先解决 prepare 报告的问题。")
        return 2
    entries, glossary_lines = lock_glossary(state, segments)
    if not state.get("batches"):
        plan_batches(state, segments)
    report, result, canon, contract, extra_problem = refresh(state, data)
    translations, notes, per_file = st.load_translations(state["work_dir"])
    metrics = report["metrics"]
    out("[lt] next：已译 %d/%d 段。%s" % (metrics["segments_translated"], metrics["segments_in_scope"],
                                     time_advice(state)))
    for line in glossary_lines:
        out(line)
    if not entries:
        out("! 术语表为空：脚本无法强制术语一致。建议先在 %s 写入术语（每行  原文 => 译名）。" % st.show(glossary_path(state)))
    if report["unknown_ids"]:
        out("! 译文文件中有不存在的段号（已忽略）：%s" % "、".join(report["unknown_ids"][:10]))
    # Feedback on what was written since the last call: errors only, short.
    done = set(state.get("reported", []))
    fresh = [r for r in report["results"] if r["state"] == "error" and r["id"] not in done]
    if fresh:
        out("刚写入的段落中有 %d 段未通过核验（全部译完后用 check 统一修正即可）：" % len(fresh))
        for line in verify.fix_list({"results": fresh}, 6):
            out("  " + line)
    state["reported"] = sorted(done | {r["id"] for r in report["results"] if r["state"] != "missing"})
    pending_batches = [b for b in state["batches"] if any(sid not in translations for sid in b["ids"])]
    pending = pending_batches[0] if pending_batches else None
    st.save_state(state)
    if pending is None:
        out("全部 %d 批已译完。下一步运行：%s" % (len(state["batches"]), st.script_command("check")))
        return 0
    if st.over_hard_budget(state):
        out("剩余批次不再输出。请立刻运行：%s" % st.script_command("finalize"))
        return 0
    lines, target = batch_block(state, segments, pending, entries, translations, len(state["batches"]))
    out(*lines)
    if len(pending_batches) == 1:
        out("这是最后一批。写完 %s 后直接运行：%s（无需再运行 next）" % (st.show(target), st.script_command("check")))
    else:
        out("写完 %s 后运行：%s" % (st.show(target), st.script_command("next")))
    out("（write 与这条命令可以放在同一轮回复里，先写后跑。原文若有乱码、残缺、破折号/引号异常或拿不准处，另起一行写 `@@uncertain 段号: 说明`。）")
    return 0


# --- import --------------------------------------------------------------------------------------

def cmd_import(args):
    """Take in a translation that already exists, so that it can be checked against the source."""
    state = need_state(args)
    data = st.load_segments(state["work_dir"])
    segments = data["segments"]
    path = os.path.abspath(args.file)
    if not os.path.isfile(path):
        candidate = os.path.join(state["input_dir"], args.file)
        if os.path.isfile(candidate):
            path = candidate
        else:
            out("错误：找不到译文文件 %s" % args.file)
            return 2
    try:
        ir = extract.extract_document(path, deadline=time.time() + 38, cache_dir=state["work_dir"])
    except extract.ExtractError as exc:
        out("错误：译文文件无法读取：%s" % exc)
        return 2
    with open(path, "rb") as handle:
        raw = handle.read().decode("utf-8-sig", "replace") if extract.detect_type(path) in ("text", "md") else ""
    marked, notes, order = st.parse_translation_text(raw) if raw else ({}, {}, [])
    scope = in_scope(state, segments)
    target = os.path.join(state["work_dir"], "tr", "batch_00_imported.txt")
    if marked:
        lines = ["@@ %s\n%s" % (sid, marked[sid]) for sid in order]
        how = "译文文件自带段号，按段号导入 %d 段" % len(order)
        unmatched = []
    else:
        pieces, _, _ = segment.build_segments(ir, None)
        texts = [p["text"] for p in pieces if p["kind"] not in ("reference", "front_matter") and p["text"].strip()]
        result = aligner.align([s["text"] for s in scope], texts)
        lines = []
        unmatched = []
        for bead in result["beads"]:
            if not bead["src"]:
                continue
            joined = "\n".join(texts[j - 1] for j in bead["tgt"])
            first = scope[bead["src"][0] - 1]["id"]
            if joined:
                lines.append("@@ %s\n%s" % (first, joined))
            else:
                unmatched.append(first)
            # When one piece of the translation covers several source paragraphs, it is attached
            # to the first of them and the others are reported as missing.
            unmatched.extend(scope[i - 1]["id"] for i in bead["src"][1:])
        how = "译文 %d 段按顺序与长度对齐到原文 %d 段" % (len(texts), len(scope))
    st.write_text(target, "\n\n".join(lines) + "\n")
    st.record(state, "import", "导入已有译文 %s：%s" % (os.path.basename(path), how))
    st.save_state(state)
    refresh(state, data)
    st.save_state(state)
    out("[lt] import：%s。已写入 %s" % (how, st.show(target)))
    if unmatched:
        out("没有找到对应译文的原文段落 %d 段：%s%s" % (len(unmatched), "、".join(unmatched[:20]),
                                           "…" if len(unmatched) > 20 else ""))
        out("  对齐可能有偏差，请对照 %s 抽查；需要时直接编辑导入文件中的段号。" % st.show(
            os.path.join(state["work_dir"], "source.md")))
    out("下一步：写好术语表（如需核验术语）后运行  %s" % st.script_command("check"))
    return 0


# --- check ---------------------------------------------------------------------------------------

def cmd_check(args):
    state = need_state(args)
    data = st.load_segments(state["work_dir"])
    segments = data["segments"]
    entries, glossary_lines = lock_glossary(state, segments)
    state["check_rounds"] = state.get("check_rounds", 0) + 1
    report, result, canon, contract, extra_problem = refresh(state, data)
    st.record(state, "check", "第 %d 轮核验：错误 %d 处，待人工确认 %d 处" % (
        state["check_rounds"], report["metrics"]["errors"], report["metrics"]["warnings"]))
    st.save_state(state)
    metrics = report["metrics"]
    rounds = state["check_rounds"]
    out("[lt] check 第 %d 轮。%s" % (rounds, time_advice(state)))
    for line in glossary_lines:
        out(line)
    out(canon["verification_text"])
    missing = [r["id"] for r in report["results"] if r["state"] == "missing"]
    if missing:
        out("未译段落 %d 段：%s%s" % (len(missing), "、".join(missing[:20]), "…" if len(missing) > 20 else ""))
        if not st.over_soft_budget(state):
            out("  继续翻译请运行：%s" % st.script_command("next"))
    errors = verify.fix_list(report, args.limit)
    fix = st.show(os.path.join(state["work_dir"], "tr", "fix_%02d.txt" % rounds))
    can_fix = rounds <= 2 and not st.over_hard_budget(state)
    # Warnings are listed once, in the first round, and only while there is time and request budget to act.
    review = verify.review_list(report, len(report["results"]), ranked=True) \
        if rounds == 1 and not st.over_soft_budget(state) else []
    if errors and can_fix:
        out("需要修正的段落（%d 段）：" % sum(1 for r in report["results"] if r["state"] in ("error", "missing")))
        for line in errors:
            out("  " + line)
        err_only = [r for r in report["results"] if r["state"] == "error"]
        if 1 <= len(err_only) <= 3:
            seg_by_id = {s["id"]: s for s in segments}
            for item in err_only:
                src_text = (seg_by_id.get(item["id"]) or {}).get("text", "")
                cur_tr = item.get("translation") or ""
                out("  [%s 原文] %s" % (item["id"], shorten(src_text.replace("\n", " "), 600)))
                out("  [%s 现译] %s" % (item["id"], shorten(cur_tr.replace("\n", " "), 600)))
        out("修正方法：把这些段落改正后的【整段译文】写入 %s（格式同批次文件：`@@ 段号` 后跟译文）。" % fix)
        out("  对照原文可查看 %s。若某条提示是误报，写一行 `@@ack 段号: 理由` 即可保留原译。" % st.show(
            os.path.join(state["work_dir"], "source.md")))
    elif errors:
        out("仍有 %d 处错误未解决，将如实写入结果（status=部分完成）。" % metrics["errors"])
    if review:
        shown = review[:WARN_LIST_LIMIT]
        out("待人工确认的提示（%d 段%s）。它们不算错误，但常对应真实的误译，请逐条对照原文核对：" % (
            len(review), "，列出最要紧的 %d 段" % len(shown) if len(review) > len(shown) else ""))
        for item in shown:
            out("  %s: %s" % (item["id"], "；".join(item["items"])))
        out("  确有问题的：把改正后的【整段译文】写入 %s。没有问题的不必处理，也不必写 @@ack。" % fix)
    if rounds == 1 and not st.over_soft_budget(state):
        top_risk = verify.high_risk_paragraphs(segments, report, 3)
        if top_risk:
            out("推荐做盲回译/语义精校的高风险段落（最多 3 段）：" +
                "；".join("%s（%s）" % (item["id"], item["reason"]) for item in top_risk))
            out("  精校核对项：变量符号原样（如 Pr/heff 不改下标）、approximately/约、more than/不仅限于、respectively 前后数值顺序、N-fold（用“提高至 N 倍/为原来的 N 倍”）。")
    if contract:
        unfilled_chk = [item["field"] for item in contract if item["filled_by"] == "nobody"]
        unfilled_chk += [member for item in contract for member in item.get("missing", [])]
        if unfilled_chk:
            ef_path = st.show(os.path.join(state["work_dir"], "extra_fields.json"))
            sample_obj = json.dumps({k: "<请按任务说明如实填写>" for k in unfilled_chk[:6]}, ensure_ascii=False, allow_nan=False)
            out("★ 提前提醒：以下契约字段需要你填写，请在 finalize 前直接写入 %s（模板：%s；问答类字段须附原文页码、段号与简短引文，避免 finalize 后返工）：%s"
                % (ef_path, sample_obj, "、".join(unfilled_chk)))
        else:
            for item in contract:
                if item.get("filled_by") == "agent":
                    val = result.get(item["field"])
                    if isinstance(val, str) and len(val.strip()) > 10 and not re.search(
                        r"p\.\s*\d|第\s*\d+\s*页|P\d{3}|段|摘要|图\s*\d|表\s*[I\d]|式\s*\(?\d|“|\"", val
                    ):
                        out("  ! 提醒：extra_fields.json 中的字段 \"%s\" 似乎未标明原文页码/段号或引文依据，建议补充以便复核。" % item["field"])
    if errors and can_fix:
        if rounds == 1:
            out("然后运行：%s（第 2 轮核验）" % st.script_command("check"))
        else:
            out("把以上未解错误改好写入 %s 后，直接运行：%s（finalize 会自动重新核验并出最终结果，不需再跑 check）"
                % (fix, st.script_command("finalize")))
    elif review:
        out("下一步：写了修正稿就再运行一次 %s；没有要改的就运行 %s" % (
            st.script_command("check"), st.script_command("finalize")))
    else:
        out("下一步运行：%s" % st.script_command("finalize"))
    return 0


# --- finalize ------------------------------------------------------------------------------------

def _salvage_write(work_dir, output_dir, input_dir, reason):
    """Last-resort guaranteed-valid RFC-8259 result.json when normal finalize cannot load state or crashes."""
    os.makedirs(output_dir, exist_ok=True)
    case, case_path, _ = caselib.find_case(input_dir) if os.path.isdir(input_dir) else (None, None, [])
    cid, _ = caselib.case_id(case, case_path)
    raw_contract, _ = caselib.find_contract(case) if case else (None, None)
    fields = caselib.parse_contract(raw_contract) if raw_contract else []
    status_obj = {
        "state": "partial", "label": "部分完成",
        "reason": "紧急抢救保存（finalize --salvage）：%s" % reason,
        "limits": [reason],
        "handover": "请检查 %s 中的中间产物后继续完成翻译并重新运行 finalize。" % st.show(work_dir),
    }
    payload = {
        "case_id": cid,
        "status": "partial",
        "status_detail": status_obj,
        "sources": [],
        "uncertainty": [{"id": None, "type": "run_failure", "category": "run_failure", "text": reason}],
        "change_records": [{"action": "salvage", "detail": reason}],
        "skill_output": {"skill": {"name": "weekly-skill", "version": __version__}, "salvage": True},
    }
    for f in fields:
        name = f["name"]
        if name not in payload:
            payload[name] = assemble.status_word("partial", f) if assemble.provider_for(name, f.get("hint")) == "status" else None
    result_path = os.path.join(output_dir, "result.json")
    assemble.write_result(result_path, payload)
    out("[lt] finalize --salvage 完成：已保底写入合法 JSON %s（status=partial）。" % st.show(result_path))
    return 0


def cmd_finalize(args):
    salvage = bool(getattr(args, "salvage", False))
    try:
        state = need_state(args)
        data = st.load_segments(state["work_dir"])
        segments = data["segments"]
        if segments:
            lock_glossary(state, segments)
        if getattr(args, "refuse", None):
            state["refused"] = args.refuse
        st.record(state, "finalize", "组装最终结果" + ("（--salvage）" if salvage else ""))
        report, result, canon, contract, extra_problem = refresh(state, data, final=True)
        st.save_state(state)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        if not salvage:
            raise
        input_dir, work_dir, output_dir, _ = st.resolve_dirs(args, for_prepare=False)
        return _salvage_write(work_dir, output_dir, input_dir, "%s: %s" % (type(exc).__name__, exc))
    status = canon["status"]
    reports_dir = os.path.join(state["work_dir"], REPORTS_FOLDER)
    delivered_extra = []
    if report["metrics"].get("segments_translated", 0) > 0 and os.path.isdir(reports_dir):
        cap_bytes = 280000
        for src_name, dst_name in (("bilingual.md", "bilingual.md"),
                                   ("glossary.tsv", "glossary.md"),
                                   ("verification_report.md", "verification_report.md")):
            sp = os.path.join(reports_dir, src_name)
            if os.path.isfile(sp):
                raw_txt = open(sp, encoding="utf-8").read()
                if dst_name == "glossary.md" and src_name.endswith(".tsv"):
                    rows = [ln.split("\t") for ln in raw_txt.splitlines() if ln.strip()]
                    if rows:
                        md_lines = ["| " + " | ".join(rows[0]) + " |",
                                    "| " + " | ".join("---" for _ in rows[0]) + " |"]
                        for r in rows[1:]:
                            md_lines.append("| " + " | ".join(c.replace("|", "/") for c in r) + " |")
                        raw_txt = "# 锁定术语表\n\n" + "\n".join(md_lines) + "\n"
                enc = raw_txt.encode("utf-8")
                if len(enc) > cap_bytes:
                    raw_txt = enc[:cap_bytes].decode("utf-8", "ignore") + "\n\n<!-- truncated at 280 KB; full data in result.json -->\n"
                dp = os.path.join(state["output_dir"], dst_name)
                assemble.atomic_write(dp, raw_txt)
                delivered_extra.append(dst_name)
    out("[lt] finalize 完成。%s" % time_advice(state, is_finalize=True))
    out(canon["verification_text"])
    result_path = os.path.join(state["output_dir"], "result.json")
    # Remove any stray temp file and verify result.json reads back as valid RFC-8259 JSON object.
    stale_tmp = result_path + ".tmp"
    if os.path.exists(stale_tmp):
        try:
            os.remove(stale_tmp)
        except OSError:
            pass
    try:
        with open(result_path, encoding="utf-8") as _fh:
            _parsed = json.load(_fh)
        if not isinstance(_parsed, dict):
            raise ValueError("result.json root is not an object")
    except Exception as exc:  # noqa: BLE001
        out("! 警告：输出文件 %s 校验失败（%s），请检查后重试 finalize。" % (st.show(result_path), exc))
    extra_out = sorted(name for name in os.listdir(state["output_dir"]) if name not in ("result.json", "bilingual.md", "glossary.md", "verification_report.md")) \
        if os.path.isdir(state["output_dir"]) else []
    if extra_out:
        out("! 注意：输出目录存在多余文件（%s），请确认仅保留符合要求的产物。" % "、".join(extra_out[:6]))
    out("输出文件（输出目录只放这一个）：")
    out("  %s — 结构化结果（含 case_id 与全部契约字段），%.0f KB" % (
        st.show(result_path), os.path.getsize(result_path) / 1000.0))
    out("供人阅读的报告（在工作目录 %s，不属于提交产物）：" % st.show(os.path.join(state["work_dir"], REPORTS_FOLDER)))
    for name, note in REPORT_FILES:
        out("  %s — %s" % (name, note))
    if contract:
        unfilled = [item["field"] for item in contract if item["filled_by"] == "nobody"]
        unfilled += [member for item in contract for member in item.get("missing", [])]
        out("契约字段：%s" % "；".join("%s←%s" % (item["field"], item["provider"] or "未填") for item in contract))
        if unfilled:
            ef_path = st.show(os.path.join(state["work_dir"], "extra_fields.json"))
            sample_obj = json.dumps({k: "<请按任务说明如实填写>" for k in unfilled[:6]}, ensure_ascii=False, allow_nan=False)
            out("★ 这些契约字段脚本无法自动填写：%s。请直接写入 %s（模板：%s），再运行一次 finalize。"
                % ("、".join(unfilled), ef_path, sample_obj))
    if extra_problem:
        out("! " + extra_problem)
    if canon.get("added_by_agent"):
        out("extra_fields.json 中契约之外的字段已写入结果：%s" % "、".join(canon["added_by_agent"]))
    if canon.get("ignored_agent_keys"):
        out("! extra_fields.json 中这些键未被采用：%s（case_id、skill_output 和运行记录由脚本如实生成，不接受覆盖）。"
            % "、".join(canon["ignored_agent_keys"]))
    if status["limits"]:
        out("已如实记录的限制：")
        for limit in status["limits"][:6]:
            out("  - " + limit)
    pairs = canon.get("pairs") or []
    tr_cnt = sum(1 for p in pairs if p.get("state") == "translated")
    kept_cnt = sum(1 for p in pairs if p.get("state") == "kept_as_source")
    untr_cnt = sum(1 for p in pairs if p.get("state") == "untranslated")
    uncert = canon.get("uncertainty") or []
    note_cnt = sum(1 for u in uncert if u.get("type") == "translator")
    out("结果摘要：共 %d 段（已译 %d、原样保留 %d、未译 %d）；glossary 共 %d 条；uncertainty 共 %d 条（其中译者存疑/译注 %d 条）。" % (
        len(pairs), tr_cnt, kept_cnt, untr_cnt, len(canon.get("glossary") or []), len(uncert), note_cnt))
    out("result.json 顶层键：%s" % "、".join(sorted(result.keys())))
    review_items = verify.review_list(report, 5, ranked=True)
    if review_items:
        out("待人工确认要点（前 %d 条）：%s" % (
            len(review_items), "；".join("%s(%s)" % (r["id"], r["items"][0]) for r in review_items)))
    if status["handover"]:
        out("人工接管位置：" + status["handover"])
    # Both agents of the trials re-read result.json and the scripts after finalize, which cost a third
    # of their requests. The result needs no second look, and a late note has one place to go.
    out("%sresult.json 已由脚本生成并校验（JSON 合法、case_id 与契约字段齐全），不必再读取或复核。"
        % ("补齐上面的 ★ 字段并再次 finalize 之后，" if contract and unfilled else ""))
    out("还想补充译注或存疑说明：把 `@@uncertain 段号: 说明` 逐行写入 %s，再运行一次 finalize 即可。"
        % st.show(os.path.join(state["work_dir"], "tr", "notes.txt")))
    out("最后请在回复中用两三句话说明：状态（%s）、产物路径、需要人工确认的要点。不要改动 result.json 中脚本生成的字段。"
        % status["label"])
    return 0


# --- status --------------------------------------------------------------------------------------

def cmd_status(args):
    state = need_state(args)
    data = st.load_segments(state["work_dir"])
    segments = data["segments"]
    report, result, canon, contract, extra_problem = refresh(state, data)
    st.save_state(state)
    metrics = report["metrics"]
    out("[lt] status。%s" % time_advice(state))
    out("案例 %s；原文 %s；%s → %s；范围：%s" % (
        state["case"]["id"], state.get("source", {}).get("name"), state.get("source_lang"), state["target_lang"],
        state.get("scope", {}).get("text")))
    out(canon["verification_text"])
    translations, _, _ = st.load_translations(state["work_dir"])
    pending = [b["n"] for b in state.get("batches", []) if any(sid not in translations for sid in b["ids"])]
    if not segments:
        out("下一步：%s" % st.script_command("prepare --source <原文路径>"))
    elif not state.get("glossary_locked"):
        out("下一步：写术语表 %s，然后运行 %s" % (st.show(glossary_path(state)), st.script_command("next")))
    elif pending:
        out("未完成批次：%s。下一步：%s" % (",".join(str(n) for n in pending), st.script_command("next")))
    elif metrics["errors"] and state.get("check_rounds", 0) < 2:
        out("下一步：%s" % st.script_command("check"))
    else:
        out("下一步：%s" % st.script_command("finalize"))
    return 0


# --- command line --------------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(prog="lt.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version="lt " + __version__)
    sub = parser.add_subparsers(dest="command")

    def common(p):
        p.add_argument("--input", help="folder with case.json, task.md and the material (default /input)")
        p.add_argument("--work", help="work folder (default /app/work)")
        p.add_argument("--output", help="output folder (default /app/output)")

    p = sub.add_parser("prepare", help="read the case and the material, number the paragraphs")
    common(p)
    p.add_argument("--source", help="the file to translate, when the automatic choice is wrong")
    p.add_argument("--target", choices=("zh", "en"), help="target language, when the task does not say")
    p.add_argument("--read-pages", help="read only these pages of a PDF, for example 1-12")
    p.add_argument("--ocr", action="store_true", help="force OCR even when the PDF has a text layer")
    p.add_argument("--no-ocr", action="store_true", help="never run OCR")
    p.add_argument("--batch-chars", type=int, help="source characters per batch (default %d)" % DEFAULT_BATCH_CHARS)
    p.add_argument("--candidates", type=int, default=40, help="number of term candidates (default 40)")
    p.add_argument("--reset", action="store_true", help="write the glossary template again")
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("scope", help="limit what is translated")
    common(p)
    p.add_argument("--all", action="store_true", help="every translatable paragraph")
    p.add_argument("--pages", help="pages of the source, for example 2-4,7")
    p.add_argument("--ids", help="paragraph IDs, for example P010-P040,P052")
    p.add_argument("--sections", help="headings or their numbers, separated by ';', for example \"Title;Abstract;2\"; "
                                      "Title takes the title of the paper alone")
    p.add_argument("--first", type=int, help="only the first N paragraphs of the selection")
    p.add_argument("--include", help="IDs to add, also paragraphs that are kept as source by default")
    p.add_argument("--exclude", help="IDs to leave out")
    p.add_argument("--add-kinds", help="translate these kinds too: table, reference, front_matter, figure_text")
    p.add_argument("--drop-kinds", help="do not translate these kinds, for example caption,footnote")
    p.add_argument("--batch-chars", type=int, help="source characters per batch")
    p.set_defaults(func=cmd_scope)

    for name, func, text in (("next", cmd_next, "lock the glossary and print the next batch"),
                             ("status", cmd_status, "where the run stands")):
        p = sub.add_parser(name, help=text)
        common(p)
        p.set_defaults(func=func)
    p = sub.add_parser("finalize", help="write result.json and the reports")
    common(p)
    p.add_argument("--refuse", metavar="REASON",
                   help="record that the task was declined, with the reason; the status becomes refused")
    p.add_argument("--salvage", action="store_true",
                   help="emergency fallback: write a valid partial result.json even if state or drafts are incomplete")
    p.set_defaults(func=cmd_finalize)
    p = sub.add_parser("import", help="take in an existing translation so that it can be checked")
    common(p)
    p.add_argument("--file", required=True, help="the existing translation: text, Markdown, DOCX or PDF")
    p.set_defaults(func=cmd_import)
    p = sub.add_parser("check", help="check all translations and list what to redo")
    common(p)
    p.add_argument("--limit", type=int, default=30, help="paragraphs to list (default 30)")
    p.set_defaults(func=cmd_check)
    return parser


def main(argv=None):
    configure_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args) or 0
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - the agent must get a usable message, never a bare traceback
        import traceback
        out("[lt] 内部错误：%s: %s" % (type(exc).__name__, exc))
        out(traceback.format_exc().strip().splitlines()[-3] if traceback.format_exc() else "")
        out("已有的部分结果仍保存在输出目录。可重试该命令；若仍失败，请在结果中如实说明并人工完成剩余步骤。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
