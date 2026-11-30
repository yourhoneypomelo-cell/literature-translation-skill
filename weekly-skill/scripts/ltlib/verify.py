"""The checks that compare each translated paragraph with its source.

Checked per paragraph
    coverage      a paragraph in scope has a translation, and no translation names an unknown paragraph
    glossary      a locked term in the source has its locked translation in the target
    protected     numbers, units, citation markers, labels of figures, tables and equations, inline
                  formulas, links and identifiers are kept
    logic         cues of negation, limits, hedging, cause and concession have a counterpart
    residue       the target holds no long run of untranslated source text
    length        the target is not much shorter or longer than the source
    sentences     the sentences of both sides can be aligned without an orphan

An "error" must be fixed or acknowledged. A "warn" goes to the list for a person to confirm.
"""
import re

from . import align as aligner
from . import invariants, terms
from .textutil import cjk_count, guess_lang, split_sentences, words

_LATIN_RUN_RE = re.compile(r"(?:[A-Za-z][A-Za-z'\-]*[\s,;:]+){6,}[A-Za-z][A-Za-z'\-]*")


def _issue(level, kind, message, raw="", cue=None):
    issue = {"level": level, "kind": kind, "message": message, "raw": raw}
    if cue:
        issue["cue"] = cue
    return issue


def _residue(source, target, target_lang):
    issues = []
    if target_lang == "zh":
        longest = 0
        sample = ""
        for match in _LATIN_RUN_RE.finditer(target):
            run = match.group(0)
            count = len(words(run))
            # A run that is a list of names with years is a citation, not untranslated text.
            if re.search(r"(?:19|20)\d{2}", target[match.start():match.end() + 8]) and \
                    re.search(r"et al|and|&", run):
                continue
            if count > longest:
                longest = count
                sample = run
        if longest >= 10:
            issues.append(_issue("error", "residue", "连续 %d 个原文单词未翻译" % longest, sample[:60]))
        elif longest >= 7:
            issues.append(_issue("warn", "residue", "连续 %d 个原文单词保留未译，请确认是否有意保留" % longest,
                                 sample[:60]))
        if len(words(source)) >= 6 and cjk_count(target) == 0 and guess_lang(source) == "en":
            issues.append(_issue("error", "residue", "整段未翻译"))
    elif target_lang == "en":
        left = cjk_count(target)
        if left >= 6:
            issues.append(_issue("error", "residue", "译文中残留 %d 个未翻译的汉字" % left))
    return issues


def _length(source, target, target_lang):
    issues = []
    source_lang = guess_lang(source)
    if source_lang == "en" and target_lang == "zh":
        source_units = len(words(source))
        target_units = cjk_count(target) + 0.6 * len(words(target))
        low_error, low_warn, high_warn = 0.55, 0.9, 4.2
    elif source_lang == "zh" and target_lang == "en":
        source_units = cjk_count(source)
        target_units = len(words(target)) + 0.3 * cjk_count(target)
        low_error, low_warn, high_warn = 0.22, 0.38, 1.6
    else:
        return issues, None
    if source_units < 12:
        return issues, None
    ratio = target_units / float(source_units)
    if ratio < low_error:
        issues.append(_issue("error", "length",
                             "译文远短于原文（长度比 %.2f）：有内容被漏译或被概括" % ratio))
    elif ratio < low_warn:
        issues.append(_issue("warn", "length", "译文相对原文偏短（长度比 %.2f），请确认无漏译" % ratio))
    elif ratio > high_warn:
        issues.append(_issue("warn", "length", "译文相对原文偏长（长度比 %.2f），请确认无增译" % ratio))
    return issues, round(ratio, 2)


def check_segment(segment, translation, matcher, target_lang, notes=None, key_acronyms=None):
    """Check one segment. Returns a result dict; `result["translation"]` may hold a backfilled text.

    `key_acronyms` are the abbreviations the document uses often. Only those are reported when a
    translation drops them; a one-off abbreviation may be rendered in words.
    """
    result = {"id": segment["id"], "kind": segment["kind"], "issues": [], "terms": [], "changes": [],
              "translation": translation, "protected": {"total": 0, "kept": 0, "by_kind": {}},
              "alignment": None, "ratio": None}
    if not segment.get("translate"):
        result["state"] = "verbatim"
        return result
    if translation is None or not translation.strip():
        result["state"] = "missing"
        result["issues"].append(_issue("error", "coverage", "该段没有译文"))
        return result
    source = segment["text"]
    new_text, term_results, changes = terms.enforce(matcher.entries, source, translation, matcher) \
        if matcher is not None else (translation, [], [])
    result["translation"] = new_text
    result["terms"] = term_results
    result["changes"] = changes
    for term in term_results:
        if term["state"] == "missing":
            result["issues"].append(_issue(
                "error", "term", "术语“%s”须译为“%s”" % (term["source"], term["target"]), term["source"]))
        elif term["count"] >= 2 and term["target_count"] * 2 <= term["count"]:
            # The term is present, yet much rarer than in the source: another rendering may be in use
            # at the other places. A pronoun is a legitimate reason, so a person decides.
            result["issues"].append(_issue(
                "warn", "term_count", "术语“%s”在原文出现 %d 次，译名“%s”只出现 %d 次，请确认其余位置没有换用别的译法"
                % (term["source"], term["count"], term["target"], term["target_count"]), term["source"]))
    tokens = invariants.extract(source)
    covered = [term["source"] for term in term_results]
    findings = [f for f in invariants.compare(tokens, new_text, covered)
                if f["kind"] != "acronym" or key_acronyms is None or f["raw"].rstrip("s") in key_acronyms]
    counted = [t for t in tokens if t["kind"] not in ("acronym",)]
    lost = {}
    for finding in findings:
        if finding["kind"] != "unit":
            lost[finding["kind"]] = lost.get(finding["kind"], 0) + 1
        result["issues"].append(_issue(finding["level"], finding["kind"], finding["message"], finding["raw"]))
    by_kind = {}
    for token in counted:
        entry = by_kind.setdefault(token["kind"], {"total": 0, "kept": 0})
        entry["total"] += 1
    for kind, entry in by_kind.items():
        entry["kept"] = max(0, entry["total"] - lost.get(kind, 0))
    result["protected"] = {"total": sum(e["total"] for e in by_kind.values()),
                           "kept": sum(e["kept"] for e in by_kind.values()), "by_kind": by_kind}
    if guess_lang(source) == "en":
        for finding in invariants.negation_findings(source, new_text):
            result["issues"].append(_issue(finding["level"], finding["kind"], finding["message"], finding["raw"],
                                           finding.get("cue")))
    result["issues"].extend(_residue(source, new_text, target_lang))
    length_issues, ratio = _length(source, new_text, target_lang)
    result["issues"].extend(length_issues)
    result["ratio"] = ratio
    if segment["kind"] in ("paragraph", "caption", "list_item", "footnote"):
        source_sentences = segment.get("sentences") or [source]
        target_sentences = split_sentences(new_text, target_lang if target_lang in ("zh", "en") else None)
        alignment = aligner.align(source_sentences, target_sentences)
        alignment["source_sentences"] = len(source_sentences)
        alignment["target_sentences"] = len(target_sentences)
        result["alignment"] = alignment
        orphans = [bead["src"][0] for bead in alignment["beads"] if bead["src"] and not bead["tgt"]]
        if orphans:
            result["issues"].append(_issue(
                "warn", "sentences", "原文第 %s 句在译文中找不到对应句，请确认无漏译"
                % "、".join(str(n) for n in orphans)))
        elif len(source_sentences) >= 4 and len(target_sentences) < 0.5 * len(source_sentences):
            result["issues"].append(_issue(
                "warn", "sentences", "原文 %d 句在译文中合并为 %d 句，请确认无漏译"
                % (len(source_sentences), len(target_sentences))))
    acknowledged = set()
    for note in notes or []:
        if note.get("type") == "ack":
            acknowledged.add("all")
    if "all" in acknowledged:
        for issue in result["issues"]:
            if issue["level"] == "error":
                issue["level"] = "warn"
                issue["acknowledged"] = True
    levels = {issue["level"] for issue in result["issues"]}
    result["state"] = "error" if "error" in levels else "warn" if "warn" in levels else "ok"
    return result


def check_all(segments, translations, entries, target_lang, notes=None, scope=None):
    """Check every segment in scope.

    `translations` maps segment IDs to text. `scope` is a set of IDs to translate, or None for all
    translatable segments. Returns a report with per-segment results and document metrics.
    """
    matcher = terms.Matcher(entries) if entries else None
    notes = notes or {}
    known = {segment["id"] for segment in segments}
    frequency = {}
    for segment in segments:
        if segment["kind"] in ("title", "heading", "paragraph", "caption", "list_item"):
            for match in re.finditer(r"(?<![A-Za-z0-9\-])[A-Z][A-Z0-9]{2,}s?(?![A-Za-z0-9])", segment["text"]):
                base = match.group(0).rstrip("s")
                frequency[base] = frequency.get(base, 0) + 1
    key_acronyms = {base for base, count in frequency.items() if count >= 3}
    results = []
    for segment in segments:
        in_scope = segment.get("translate") and (scope is None or segment["id"] in scope)
        if not in_scope:
            continue
        results.append(check_segment(segment, translations.get(segment["id"]), matcher, target_lang,
                                     notes.get(segment["id"]), key_acronyms))
    unknown = sorted(set(translations) - known)
    return {"results": results, "unknown_ids": unknown, "metrics": metrics(results, unknown)}


def metrics(results, unknown=()):
    """Rates a reader can check: coverage, term consistency, protected tokens, alignment."""
    in_scope = len(results)
    translated = sum(1 for r in results if r["state"] not in ("missing",))
    term_pairs = sum(len(r["terms"]) for r in results)
    term_ok = sum(1 for r in results for t in r["terms"] if t["state"] in ("ok", "backfilled"))
    backfilled = sum(1 for r in results for t in r["terms"] if t["state"] == "backfilled")
    protected = {}
    for result in results:
        for kind, entry in result["protected"]["by_kind"].items():
            total = protected.setdefault(kind, {"total": 0, "kept": 0})
            total["total"] += entry["total"]
            total["kept"] += entry["kept"]
    protected_total = sum(e["total"] for e in protected.values())
    protected_kept = sum(e["kept"] for e in protected.values())
    aligned = [r["alignment"] for r in results if r.get("alignment")]
    confidence = {"high": 0, "medium": 0, "low": 0}
    for alignment in aligned:
        confidence[alignment["confidence"]] += 1
    issues = {"error": 0, "warn": 0}
    by_kind = {}
    for result in results:
        for issue in result["issues"]:
            issues[issue["level"]] += 1
            by_kind[issue["kind"]] = by_kind.get(issue["kind"], 0) + 1

    def rate(part, whole):
        return round(part / float(whole), 4) if whole else None

    return {
        "segments_in_scope": in_scope, "segments_translated": translated,
        "coverage_rate": rate(translated, in_scope),
        "term_checks": term_pairs, "term_checks_passed": term_ok, "term_backfilled": backfilled,
        "term_consistency_rate": rate(term_ok, term_pairs),
        "protected_tokens": protected_total, "protected_tokens_kept": protected_kept,
        "protected_rate": rate(protected_kept, protected_total), "protected_by_kind": protected,
        "aligned_paragraphs": len(aligned), "alignment_confidence": confidence,
        "sentence_alignment_rate": rate(confidence["high"] + confidence["medium"], len(aligned)),
        "errors": issues["error"], "warnings": issues["warn"], "issues_by_kind": by_kind,
        "unknown_ids": list(unknown),
    }


def fix_list(report, limit=40):
    """Lines that tell the translator which paragraphs to redo, errors first."""
    lines = []
    errors = [r for r in report["results"] if r["state"] in ("error", "missing")]
    for result in errors:
        parts = []
        for issue in result["issues"]:
            if issue["level"] != "error":
                continue
            text = issue["message"]
            if issue.get("raw") and issue["raw"] not in text:
                text += " [%s]" % issue["raw"]
            parts.append(text)
        lines.append("%s: %s" % (result["id"], "; ".join(parts)))
    shown = lines[:limit]
    if len(lines) > limit:
        shown.append("……另有 %d 段存在错误" % (len(lines) - limit))
    return shown


# Cues whose loss most often changes what a sentence states. The other cues, such as hedging and
# cause, have many legitimate renderings and are confirmed last.
_STRONG_CUES = ("negation", "restriction", "exception", "lower bound", "upper bound", "less than", "more than",
                "respectively")
_WARN_RANK = {"unit": 1, "term_count": 1, "sentences": 2, "length": 2, "residue": 3, "ident": 4, "acronym": 4}


def _warn_rank(issue):
    if issue["kind"] == "logic":
        return 0 if issue.get("cue") in _STRONG_CUES else 3
    return _WARN_RANK.get(issue["kind"], 3)


def review_list(report, limit=60, ranked=False):
    """Warnings the translator can still look at, one entry per paragraph.

    An error the translator acknowledged is left out: it was looked at already. With `ranked`, the
    paragraphs whose warnings most often mean a changed fact come first, so that a short list holds
    them; otherwise the entries follow the document.
    """
    entries = []
    for result in report["results"]:
        warns = [issue for issue in result["issues"] if issue["level"] == "warn" and not issue.get("acknowledged")]
        if not warns:
            continue
        if ranked:
            warns = sorted(warns, key=_warn_rank)
        entries.append({"id": result["id"], "rank": min(_warn_rank(issue) for issue in warns), "items": [
            (issue["message"] + (" [%s]" % issue["raw"] if issue.get("raw") and issue["raw"] not in
                                 issue["message"] else "")) for issue in warns]})
    if ranked:
        entries.sort(key=lambda entry: entry["rank"])
    return entries[:limit]
