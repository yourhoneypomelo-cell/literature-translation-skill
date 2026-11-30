"""Paragraph reconstruction: from extracted lines and blocks to numbered segments.

A segment is one unit of the source in reading order: a title, heading, paragraph, caption, list item,
footnote, table, formula, reference entry or a block that is kept as it is. Every kept segment gets an
ID such as P017. Text that is dropped, for example running headers and page numbers, is listed with the
reason, so a reader can confirm that nothing was lost silently.
"""
import re

from .textutil import (cjk_count, ends_sentence, guess_lang, join_lines, normalize_text, shorten,
                       split_sentences, squeeze, vocabulary, words)

TRANSLATABLE_KINDS = ("title", "heading", "paragraph", "caption", "list_item", "footnote", "table")
VERBATIM_KINDS = ("formula", "code", "figure", "figure_text", "reference", "front_matter")
ALL_KINDS = TRANSLATABLE_KINDS + VERBATIM_KINDS

CAPTION_RE = re.compile(
    r"^\s*(?P<label>(?i:(Supplementary\s+|Supporting\s+|Extended\s+Data\s+)?"
    r"(Fig(?:ure)?s?\.?|Table|Scheme|Chart|Plate|Algorithm|Listing|Box))|\u56fe|\u8868|\u9644\u56fe|\u9644\u8868)"
    r"\s*(?P<num>S?\d+[A-Za-z]?|[IVXLC]+)\s*(?P<sep>[.:|\uff1a\u3002]|\s[-\u2013\u2014]\s|\s(?=[A-Z\u4e00-\u9fff(]))")
AUTHOR_LIST_RE = re.compile(r"(?:\b[A-Z]\.\s?){1,3}[A-Z][A-Za-z'\-]+")


def _author_list(text):
    """True for a line of names with initials, such as "A. Author, B. Writer and C. Scholar"."""
    names = AUTHOR_LIST_RE.findall(text)
    return len(names) >= 2 and ("," in text or " and " in text) and len(text) < 400 and \
        not ends_sentence(text)
NUM_HEADING_RE = re.compile(
    r"^\s*((\d{1,2}(\.\d{1,2}){0,3}\.?)|([IVX]{1,5}\.)|([A-Z]\.)|(\d{1,2}\)))\s+(?=[A-Z\u4e00-\u9fff])")
HEADING_NAME_RE = re.compile(
    r"^(abstract|summary|introduction|background|related works?|preliminar(y|ies)|theory|"
    r"methods?|methodology|materials and methods|experimental( section| details| methods)?|experiments?|"
    r"computational (details|methods)|results?|results and discussions?|discussions?|conclusions?|"
    r"concluding remarks|outlook|acknowledge?ments?|references|bibliography|literature cited|"
    r"notes and references|appendix( [a-z])?|supplementary (information|materials?)|"
    r"supporting information|keywords?|data availability( statement)?|code availability|"
    r"author contributions?|competing interests?|conflicts? of interest|funding|limitations|"
    r"ethics statement|nomenclature|"
    r"\u6458\s*\u8981|\u5f15\s*\u8a00|\u524d\s*\u8a00|\u7eea\s*\u8bba|\u65b9\s*\u6cd5|"
    r"\u5b9e\u9a8c(\u90e8\u5206|\u65b9\u6cd5)?|\u7ed3\s*\u679c|\u7ed3\u679c\u4e0e\u8ba8\u8bba|\u8ba8\s*\u8bba|"
    r"\u7ed3\s*\u8bba|\u7ed3\s*\u8bed|\u81f4\s*\u8c22|\u53c2\u8003\u6587\u732e|\u9644\s*\u5f55|"
    r"\u5173\u952e\u8bcd)\s*[:\uff1a.]?$", re.I)
REFERENCES_RE = re.compile(
    r"^(references( and notes)?|bibliography|literature cited|notes and references|works cited|"
    r"\u53c2\u8003\u6587\u732e)\s*[:\uff1a.]?$", re.I)
AFTER_REFERENCES_RE = re.compile(
    r"^(appendix|appendices|supplementary|supporting information|acknowledge?ments?|author contributions?|"
    r"methods|extended data|\u9644\s*\u5f55|\u81f4\s*\u8c22)", re.I)
REF_ENTRY_RE = re.compile(r"^\s*(\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}[.)]\s|[\u00b9\u00b2\u00b3\u2070-\u2079]{1,3})")
LIST_RE = re.compile(r"^\s*([\u2022\u25cf\u25aa\u25e6\u2023\u2043\u2219\u00b7*\-\u2013]\s+|"
                     r"\(?([a-z]|[ivx]{1,4}|\d{1,2})\)\s+)")
PAGE_NUMBER_RE = re.compile(
    r"^\W*(page\s*)?(\d{1,4}|[ivxlc]{1,7})(\s*(of|/)\s*\d{1,4})?\W*$", re.I)
FRONT_MATTER_RE = re.compile(
    r"@|\buniversity\b|\binstitut|\bdepartment\b|\blaborator|\bcollege\b|\bschool of\b|\bacademy\b|"
    r"\bfaculty\b|\bcent(er|re) for\b|\bdated:|\breceived\b|\bcorrespond|\bequally\b|e-?mail|orcid|"
    r"\bco\.,? ?ltd|\binc\.|\bgmbh\b|\bp\.?o\.? box|\bresearch\b.*\b(china|usa|u\.s\.a|korea|japan|"
    r"germany|france|u\.k\.|india)\b|\u5927\u5b66|\u5b66\u9662|\u7814\u7a76\u6240|\u901a\u8baf\u4f5c\u8005",
    re.I)
MATH_SYMBOLS = set("=+\u2212\u00d7\u00b7\u2211\u222b\u221a\u2264\u2265\u2248\u221d\u2202\u2207|\u27e9\u27e8"
                   "^_{}\u2208\u2209\u2282\u2286\u222a\u2229\u2192\u2190\u2194\u21d2\u2261\u2260\u00b1\u2297"
                   "\u2295\u221e\u03a3\u03a0\u2225\u2020")
EQ_NUMBER_RE = re.compile(r"\(\s*(?:[A-Z]\.?)?\d{1,3}(\.\d{1,3})?[a-z]?\s*\)\s*$")
OPEN_END_WORDS = {
    "of", "the", "and", "in", "by", "with", "to", "a", "an", "for", "from", "that", "which", "is", "are",
    "was", "were", "as", "at", "on", "or", "than", "into", "between", "its", "their", "this", "these",
    "be", "been", "can", "may", "has", "have", "via", "per", "using", "where", "when", "while", "but",
}
def _merge_same_row(lines):
    """Merge the fragments of one block that sit on the same visual row into one line.

    Extractors cut a row into fragments at wide word gaps, at inline formulas and at the limits of a
    sum. A fragment joins a row when at least half of its height lies inside the row.
    """
    if not lines or any(line.get("y0") is None for line in lines):
        return [dict(line) for line in lines]
    rows = []
    for line in lines:
        if line.get("rotated"):
            rows.append({"parts": [dict(line)], "y0": line["y0"], "y1": line["y1"], "rotated": True})
            continue
        height = max(1.0, line["y1"] - line["y0"])
        target = None
        for row in reversed(rows[-4:]):
            if row.get("rotated"):
                continue
            overlap = min(row["y1"], line["y1"]) - max(row["y0"], line["y0"])
            if overlap >= 0.5 * height or overlap >= 0.5 * max(1.0, row["y1"] - row["y0"]):
                target = row
                break
        if target is None:
            rows.append({"parts": [dict(line)], "y0": line["y0"], "y1": line["y1"]})
        else:
            target["parts"].append(dict(line))
            target["y0"] = min(target["y0"], line["y0"])
            target["y1"] = max(target["y1"], line["y1"])
    merged = []
    for row in rows:
        parts = sorted(row["parts"], key=lambda part: part["x0"])
        first = dict(parts[0])
        chars = len(first["text"])
        size_votes = {first.get("size") or 0.0: chars}
        math = (first.get("math") or 0.0) * chars
        for part in parts[1:]:
            gap = part["x0"] - first["x1"]
            glue = "" if gap < 0.12 * max(first.get("size") or 10.0, 1.0) and \
                not first["text"].endswith(" ") else " "
            count = len(part["text"])
            first["text"] = squeeze(first["text"] + glue + part["text"])
            first["x1"] = max(first["x1"], part["x1"])
            first["x0"] = min(first["x0"], part["x0"])
            first["bold"] = first["bold"] and part["bold"]
            size_votes[part.get("size") or 0.0] = size_votes.get(part.get("size") or 0.0, 0) + count
            math += (part.get("math") or 0.0) * count
            chars += count
        first["y0"] = row["y0"]
        first["y1"] = row["y1"]
        first["size"] = max(size_votes.items(), key=lambda item: item[1])[0]
        first["math"] = round(math / max(1, chars), 2)
        merged.append(first)
    return merged


def _flatten(ir):
    """All lines of a layout IR in reading order, each with its page and block number."""
    lines = []
    for page in ir.get("pages", []):
        for block_index, block in enumerate(page["blocks"]):
            for line in _merge_same_row(block["lines"]):
                line["page"] = page["number"]
                line["block"] = (page["number"], block_index)
                line["page_width"] = page.get("width") or 0.0
                line["page_height"] = page.get("height") or 0.0
                line["text"] = squeeze(line["text"])
                if line["text"]:
                    lines.append(line)
    return lines


def _margin_key(text):
    return re.sub(r"\d+", "#", squeeze(text).lower())


def _drop_margins(lines, page_count, dropped):
    """Remove rotated stamps, running headers and footers, and page numbers."""
    kept = []
    geometry = any(line.get("y0") is not None for line in lines)
    counts = {}
    if geometry:
        for line in lines:
            height = line["page_height"] or 0.0
            if not height or line.get("rotated"):
                continue
            if line["y1"] < 0.09 * height or line["y0"] > 0.925 * height:
                counts.setdefault(_margin_key(line["text"]), set()).add(line["page"])
    else:
        by_page = {}
        for line in lines:
            by_page.setdefault(line["page"], []).append(line)
        for page_lines in by_page.values():
            for line in (page_lines[0], page_lines[-1]):
                counts.setdefault(_margin_key(line["text"]), set()).add(line["page"])
            page_lines[0]["edge"] = True
            page_lines[-1]["edge"] = True
    threshold = max(2, int(0.3 * page_count + 0.999)) if page_count >= 3 else 99
    repeated = {key for key, pages in counts.items() if len(pages) >= threshold and len(key) <= 160}
    # Page numbers: short numeric lines near the top or bottom whose value runs along with the pages.
    offsets = {}
    numbered = []
    for line in lines:
        text = line["text"]
        if len(text) > 14 or not PAGE_NUMBER_RE.match(text) or line.get("rotated"):
            continue
        digits = re.search(r"\d{1,4}", text)
        if not digits:
            continue
        height = line.get("page_height") or 0.0
        if geometry and height and not (line["y1"] < 0.16 * height or line["y0"] > 0.86 * height):
            continue
        if not geometry and not line.get("edge"):
            continue
        offset = int(digits.group(0)) - line["page"]
        offsets.setdefault(offset, set()).add(line["page"])
        numbered.append((line, offset))
    need = 3 if page_count >= 6 else 2
    running = {offset for offset, pages in offsets.items() if len(pages) >= need}
    page_numbers = {id(line) for line, offset in numbered if offset in running}
    for line in lines:
        reason = None
        text = line["text"]
        if id(line) in page_numbers:
            dropped.append({"page": line["page"], "text": shorten(text, 120), "reason": "页码"})
            continue
        width = line.get("page_width") or 0.0
        if line.get("rotated") and width and line.get("x0") is not None and \
                (line["x1"] < 0.09 * width or line["x0"] > 0.91 * width):
            reason = "页边的竖排文字（如预印本编号戳）"
        elif geometry and line["page_height"]:
            height = line["page_height"]
            in_margin = line["y1"] < 0.09 * height or line["y0"] > 0.925 * height
            in_edge = line["y1"] < 0.065 * height or line["y0"] > 0.945 * height
            if in_margin and _margin_key(text) in repeated:
                reason = "多页重复出现的页眉或页脚"
            elif in_margin and PAGE_NUMBER_RE.match(text) and len(text) <= 14 and \
                    (in_edge or re.sub(r"\D", "", text) == str(line["page"])):
                reason = "页码"
        elif line.get("edge"):
            if _margin_key(text) in repeated:
                reason = "多页重复出现的页眉或页脚"
            elif PAGE_NUMBER_RE.match(text) and len(text) <= 14:
                reason = "页码"
        if reason:
            dropped.append({"page": line["page"], "text": shorten(text, 120), "reason": reason})
        else:
            kept.append(line)
    return kept


def _body_size(lines):
    weights = {}
    for line in lines:
        size = line.get("size") or 0.0
        if size <= 0:
            continue
        key = round(size * 2) / 2.0
        weights[key] = weights.get(key, 0) + len(line["text"])
    if not weights:
        return 0.0
    return max(weights.items(), key=lambda item: item[1])[0]


def _leading(lines):
    gaps = []
    for prev, cur in zip(lines, lines[1:]):
        if prev.get("y0") is None or cur.get("y0") is None or prev["page"] != cur["page"]:
            continue
        if prev.get("rotated") or cur.get("rotated"):
            continue
        height = max(1.0, prev["y1"] - prev["y0"])
        gap = cur["y0"] - prev["y1"]
        if cur["y0"] > prev["y0"] and -0.5 * height < gap < 1.0 * height and \
                abs((cur.get("size") or 0) - (prev.get("size") or 0)) < 0.4 and \
                min(prev["x1"], cur["x1"]) - max(prev["x0"], cur["x0"]) > 0:
            gaps.append(gap)
    if not gaps:
        return 2.0
    gaps.sort()
    return gaps[len(gaps) // 2]


def _column_right(lines):
    """For each line, the right edge of the column it sits in, estimated from its page."""
    by_page = {}
    for line in lines:
        if line.get("x0") is not None:
            by_page.setdefault(line["page"], []).append(line)
    for page_lines in by_page.values():
        upright = [line for line in page_lines if not line.get("rotated")] or page_lines
        for line in page_lines:
            center = (line["x0"] + line["x1"]) / 2.0
            width = line["page_width"] or 600.0
            near = [other for other in upright
                    if abs((other["x0"] + other["x1"]) / 2.0 - center) < 0.22 * width] or [line]
            line["col_right"] = max(other["x1"] for other in near)
            line["col_left"] = min(other["x0"] for other in near)
            size = max(line.get("size") or 10.0, 6.0)
            # A line of running text starts at the left edge of its column and, unless it is the last
            # line of a paragraph, runs to the right edge. A display formula does neither.
            line["at_left"] = line["x0"] <= line["col_left"] + 2.6 * size
            line["at_right"] = line["x1"] >= line["col_right"] - 2.2 * size


def _mathy_line(line):
    """True for a line that is mostly formula, by its fonts or its symbols."""
    text = line["text"]
    alpha = len([w for w in words(text) if len(w) >= 3])
    math = line.get("math") or 0.0
    if line.get("at_left") and line.get("at_right") and alpha >= 2 and not EQ_NUMBER_RE.search(text):
        return False                     # a full line of running text with inline mathematics
    if (math >= 0.35 and alpha <= 2) or (math >= 0.6 and alpha <= 4):
        return True
    if not text:
        return False
    symbols = sum(1 for c in text if c in MATH_SYMBOLS) / float(len(text))
    return symbols >= 0.14 and alpha <= 3


def _starts_continuation(text):
    return bool(re.match(r"[a-z\u03b1-\u03c9(\[\u2264\u2265=<>+\-\u2212\u00d7,;\u2208\u2286\u2282]", text.strip()[:1] or "X"))


def _group_layout(lines, leading, line_blocks):
    """Group the lines of a layout IR into paragraphs. Returns a list of paragraph dicts."""
    paragraphs = []
    current = None

    def new(line, why):
        return {"lines": [line], "break": why}

    for line in lines:
        if current is None:
            current = new(line, "start")
            continue
        prev = current["lines"][-1]
        why = None
        geometry = prev.get("y0") is not None and line.get("y0") is not None
        if not geometry:
            if prev["block"] != line["block"]:
                why = "flow" if prev["page"] != line["page"] else "block"
        else:
            same_flow = (prev["page"] == line["page"] and line["y0"] >= prev["y0"] - 1.0 and
                         min(prev["x1"], line["x1"]) - max(prev["x0"], line["x0"]) > 0)
            height = max(1.0, prev["y1"] - prev["y0"])
            size = max(prev.get("size") or 10.0, 6.0)
            if not same_flow:
                why = "flow"
            else:
                gap = line["y0"] - prev["y1"]
                rest = current["lines"][1:] or current["lines"]
                left = min(l["x0"] for l in rest)
                indent = line["x0"] - left
                sentence_done = ends_sentence(prev["text"])
                short_prev = prev["x1"] < prev.get("col_right", prev["x1"]) - 2.2 * size
                if gap > leading + max(2.5, 0.5 * height):
                    why = "gap"
                elif abs((line.get("size") or 0) - (prev.get("size") or 0)) > 0.8 and \
                        min(len(prev["text"]), len(line["text"])) > 3:
                    why = "size"
                elif _mathy_line(prev) != _mathy_line(line) and \
                        max(len(_alpha_words(prev["text"])), len(_alpha_words(line["text"]))) >= 4 and \
                        (prev["block"] != line["block"] or gap > leading + 1.5 or
                         EQ_NUMBER_RE.search(prev["text"]) or EQ_NUMBER_RE.search(line["text"])):
                    why = "math"
                elif sentence_done and 0.8 * size < indent < 6 * size:
                    why = "indent"
                elif sentence_done and short_prev and (line_blocks or prev["block"] != line["block"]):
                    why = "short"
                elif prev["block"] != line["block"] and not line_blocks:
                    # A new block starts a new paragraph, unless the sentence is plainly unfinished:
                    # the last line runs to the right edge, or the next line starts in lower case.
                    unfinished = not sentence_done and (_starts_continuation(line["text"]) or
                                                        (prev.get("at_right") and gap <= leading + 2.5))
                    if not unfinished:
                        why = "block"
                elif prev["bold"] != line["bold"] and len(current["lines"]) == 1 and \
                        len(prev["text"]) <= 90 and not sentence_done and prev["bold"] and \
                        short_prev and not prev["text"].endswith("-") and \
                        not line["text"][:1].islower() and \
                        not re.search(r"[.:]\s+[A-Z][a-z]*(\s+[A-Za-z]+)+$", prev["text"]):
                    # A bold line of its own is a heading. A bold run-in opener that fills the line,
                    # or whose sentence goes on in the next line, stays with its paragraph.
                    why = "style"
        if why:
            paragraphs.append(current)
            current = new(line, why)
        else:
            current["lines"].append(line)
    if current:
        paragraphs.append(current)
    return paragraphs


def _symbol_ratio(text):
    if not text:
        return 0.0
    return sum(1 for c in text if c in MATH_SYMBOLS) / float(len(text))


def _alpha_words(text):
    return [w for w in words(text) if len(w) >= 3]


def _looks_formula(text, math_ratio, line_count):
    alpha = _alpha_words(text)
    if len(text) > 400 or not text.strip():
        return False
    if re.match(r"^(\$\$|\\\[|\\begin\{)", text.strip()):
        return True
    has_number = bool(EQ_NUMBER_RE.search(text))
    symbols = _symbol_ratio(text)
    if has_number and len(alpha) <= 6 and (symbols > 0.02 or math_ratio > 0.1 or len(alpha) <= 2):
        return True
    if math_ratio >= 0.3 and len(alpha) <= 8 and not ends_sentence(text.rstrip(",;")):
        return True
    if symbols >= 0.12 and len(alpha) <= 5:
        return True
    if len(alpha) == 0 and len(text) <= 60 and re.search(r"[=+\u2212\u221a\u2211\u222b^|]", text):
        return True
    if "=" in text and len(alpha) <= 3 and len(text) <= 60 and not ends_sentence(text) and line_count <= 2:
        return True
    return False


_OPERATOR_START_RE = re.compile(r"^\s*[=+\u2212\u00d7\u2248\u2264\u2265\u2261\u221d<>\u2260]\s*\S")
_LEADING_EQ_NUMBER_RE = re.compile(r"^\s*(\(\s*(?:[A-Z]\.?)?\d{1,3}(?:\.\d{1,3})?[a-z]?\s*\))\s+(?=[a-z])")


def _absorb_formula_pieces(records):
    """A stray piece next to a display formula, such as a denominator, belongs to that formula."""
    for index, record in enumerate(records):
        if record["kind"] not in ("paragraph", "heading", "list_item"):
            continue
        text = record["text"]
        before = records[index - 1] if index else None
        if before is not None and before["kind"] == "formula":
            number = _LEADING_EQ_NUMBER_RE.match(text)
            if number:
                # An equation number that the layout put in front of the next line of text.
                before["text"] = before["text"] + " " + number.group(1)
                record["text"] = text[number.end():]
                text = record["text"]
            if _OPERATOR_START_RE.match(text) and len(_alpha_words(text)) <= 4 and len(text) <= 120:
                record["kind"] = "formula"
                continue
            if not re.search(r"[A-Za-z0-9\u4e00-\u9fff]", text):
                record["kind"] = "formula"   # a lone punctuation mark that closes the formula
                continue
        if len(text) > 40 or len(_alpha_words(text)) > 2 or ends_sentence(text):
            continue
        neighbours = [records[i] for i in (index - 1, index + 1) if 0 <= i < len(records)]
        if any(n["kind"] == "formula" and n["page_end"] == record["page"] or
               n["kind"] == "formula" and n["page"] == record["page"] for n in neighbours):
            if not (NUM_HEADING_RE.match(text) or HEADING_NAME_RE.match(text.strip())):
                record["kind"] = "formula"


def _looks_heading(text, size, bold, body, line_count):
    stripped = text.strip()
    if not stripped or len(stripped) > 160 or line_count > 3:
        return False
    if stripped.endswith((".", ",", ";", "\u3002", "\uff0c")) and not NUM_HEADING_RE.match(stripped):
        return False
    if stripped.endswith(".") and len(stripped) > 60:
        return False
    if _author_list(stripped):
        return False
    alpha = words(stripped)
    cjk = cjk_count(stripped)
    if not alpha and not cjk:
        return False
    if _symbol_ratio(stripped) > 0.08:
        return False
    bare = re.sub(r"^\s*((\d{1,2}(\.\d{1,2}){0,3}\.?)|([IVX]{1,5}\.)|([A-Z]\.))\s+", "", stripped)
    if HEADING_NAME_RE.match(bare.strip()):
        return True
    count = len(alpha) + cjk / 2.0
    if count > 16:
        return False
    if body and size >= body + 0.9:
        return True
    if bold and count <= 14 and not stripped.endswith("."):
        return True
    if NUM_HEADING_RE.match(stripped) and count <= 14 and not ends_sentence(stripped):
        return True
    letters = [c for c in stripped if c.isalpha()]
    if letters and len(stripped) <= 80 and len(alpha) <= 10 and all(c.isupper() for c in letters) and len(letters) >= 4:
        return True
    return False


def _fragmentary(paragraph):
    """True for a block of short pieces, as found inside tables and figures."""
    lines = paragraph["lines"]
    lengths = sorted(len(line["text"]) for line in lines)
    median = lengths[len(lengths) // 2]
    text = " ".join(line["text"] for line in lines)
    if len(lines) >= 2 and median < 26:
        return True
    if len(lines) == 1 and len(text) < 26 and not ends_sentence(text):
        return True
    digits = sum(1 for c in text if c.isdigit())
    return len(text) > 0 and digits / float(len(text)) > 0.3 and median < 60


def _paragraph_record(paragraph, vocab):
    lines = paragraph["lines"]
    chars = sum(len(line["text"]) for line in lines) or 1
    record = {
        "text": join_lines([line["text"] for line in lines], vocab),
        "page": lines[0]["page"], "page_end": lines[-1]["page"],
        "size": round(sum((line.get("size") or 0.0) * len(line["text"]) for line in lines) / chars, 2),
        "bold": all(line.get("bold") for line in lines),
        "math": round(sum((line.get("math") or 0.0) * len(line["text"]) for line in lines) / chars, 2),
        "lines": len(lines), "break": paragraph.get("break"),
        "y0": min((l["y0"] for l in lines if l.get("y0") is not None), default=None),
        "y1": max((l["y1"] for l in lines if l.get("y1") is not None), default=None),
        "x0": min((l["x0"] for l in lines if l.get("x0") is not None), default=None),
        "x1": max((l["x1"] for l in lines if l.get("x1") is not None), default=None),
        "page_height": lines[0].get("page_height") or 0.0,
        "fragmentary": _fragmentary(paragraph), "flags": [], "kind": None, "source_ref": None, "level": None,
    }
    last = lines[-1]
    if last.get("x1") is not None and last.get("col_right") is not None:
        # A last line that reaches the right edge of its column was cut by the column or page end.
        record["full_last"] = bool(last.get("at_right"))
        # Lines shaped like running text: all start at the left edge, all but the last reach the right.
        record["prose_shape"] = all(l.get("at_left") for l in lines) and \
            all(l.get("at_right") for l in lines[:-1]) and (len(lines) > 1 or bool(last.get("at_right")))
    else:
        record["full_last"] = False
        record["prose_shape"] = False
    return record


def _classify_layout(records, body):
    """Give every paragraph record of a layout IR a kind."""
    title_done = False
    first_page = records[0]["page"] if records else 1
    largest = max((r["size"] for r in records if r["page"] == first_page and len(r["text"]) >= 12),
                  default=0.0)
    for record in records:
        text = record["text"]
        prose = record.get("prose_shape") and len(_alpha_words(text)) >= 2 and not EQ_NUMBER_RE.search(text)
        if CAPTION_RE.match(text) and len(text) >= 8:
            record["kind"] = "caption"
        elif not prose and _looks_formula(text, record["math"], record["lines"]):
            record["kind"] = "formula"
        elif (not title_done and record["page"] == first_page and record["size"] >= body + 2.0 and
              record["size"] >= largest - 0.3 and len(text) >= 12 and not ends_sentence(text.rstrip(":"))):
            record["kind"] = "title"
            title_done = True
        elif _looks_heading(text, record["size"], record["bold"], body, record["lines"]):
            record["kind"] = "heading"
        elif LIST_RE.match(text) and len(text) < 600:
            record["kind"] = "list_item"
        elif (body and record["size"] and record["size"] <= body - 1.2 and record["page_height"] and
              record["y0"] is not None and record["y0"] > 0.72 * record["page_height"] and
              re.match(r"^[\*\u2020\u2021\u00a7\u00b6#\u00b9\u00b2\u00b3\u2070-\u2079\d]", text)):
            record["kind"] = "footnote"
        else:
            record["kind"] = "paragraph"
        if body and record["size"] and record["size"] <= body - 1.0 and record["kind"] == "paragraph":
            record["flags"].append("small_font")
    if not title_done:
        for record in records[:6]:
            if record["page"] == first_page and record["kind"] == "heading" and len(record["text"]) >= 15 and \
                    not HEADING_NAME_RE.match(record["text"].strip()) and \
                    not NUM_HEADING_RE.match(record["text"]):
                record["kind"] = "title"
                break


def _front_matter(records):
    """Mark author lines, affiliations and similar text between the title and the first content."""
    if not records:
        return
    first_page = records[0]["page"]
    start = next((i for i, r in enumerate(records) if r["kind"] == "title"), None)
    if start is None:
        return
    for record in records[start + 1:]:
        if record["page"] != first_page:
            break
        if record["kind"] == "heading":
            if FRONT_MATTER_RE.search(record["text"]) or re.search(r"\b(and|,)\b", record["text"]) and \
                    not HEADING_NAME_RE.match(record["text"].strip()) and not NUM_HEADING_RE.match(record["text"]):
                record["kind"] = "front_matter"
                continue
            break
        if record["kind"] in ("paragraph", "footnote", "list_item"):
            text = record["text"]
            tokens = words(text)
            total = max(1, len(tokens))
            lower = sum(1 for w in tokens if w[:1].islower() and len(w) > 3) / float(total)
            hits = len(FRONT_MATTER_RE.findall(text))
            # Running prose has many lower-case words; author lists and addresses have few.
            if len(tokens) >= 30 and lower >= 0.5 and hits <= 1:
                break
            if hits or lower < 0.4 or len(tokens) < 18 or _author_list(text):
                record["kind"] = "front_matter"
            else:
                break
    for record in records:
        if record["kind"] in ("paragraph", "footnote", "list_item") and len(record["text"]) < 400 and \
                re.search(r"(e-?mail|correspond(ing|ence) author|@[a-z0-9.\-]+\.[a-z]{2,})", record["text"], re.I) \
                and record["page"] <= first_page + 1 and len(words(record["text"])) < 40:
            record["kind"] = "front_matter"


def _floats(records, body):
    """Attach the pieces of tables and figures to the nearest caption and mark them verbatim.

    The text inside a figure or a table arrives as many short pieces next to the caption. A piece is
    taken when it is light: set in a smaller size than the body, or at most two lines that do not form
    a full sentence of body text. The walk stops at the first solid paragraph or real heading.
    """
    for index, record in enumerate(records):
        if record["kind"] != "caption":
            continue
        is_table = bool(re.match(r"^\s*(table|\u8868)", record["text"], re.I))
        target = "table" if is_table else "figure_text"
        geometry = record.get("y0") is not None and record.get("x0") is not None
        reach = 0.62 * (record.get("page_height") or 800.0)
        for step in ((-1, 1) if is_table else (-1,)):
            position = index + step
            hops = 0
            while 0 <= position < len(records) and hops < 80:
                other = records[position]
                if other["page"] != record["page"] or other["kind"] in ("caption", "title", "front_matter",
                                                                      "table", "figure_text"):
                    break
                if geometry and other.get("y0") is not None:
                    # The piece must sit in the column of the caption, above it for a figure and on
                    # either side for a table, and not further away than a figure is tall.
                    overlap = min(other["x1"], record["x1"]) - max(other["x0"], record["x0"])
                    if overlap <= 0:
                        break
                    if step == -1 and (other["y1"] > record["y0"] + 6 or record["y0"] - other["y0"] > reach):
                        break
                    if step == 1 and (other["y0"] < record["y1"] - 6 or other["y1"] - record["y1"] > reach):
                        break
                text = other["text"]
                small = bool(body and other["size"] and other["size"] <= body - 0.4)
                body_sized = bool(body and other["size"] and abs(other["size"] - body) <= 0.3)
                named = bool(NUM_HEADING_RE.match(text) or HEADING_NAME_RE.match(text.strip()))
                if other["kind"] == "heading" and named and not small:
                    break
                digits = sum(1 for c in text if c.isdigit()) / float(max(1, len(text)))
                sentence = ends_sentence(text) and len(words(text)) >= 8
                solid = body_sized and (other["lines"] >= 3 or sentence or
                                        (other.get("prose_shape") and other["lines"] >= 2))
                if step == -1:
                    light = not solid and (small or other["lines"] <= 2 or other["fragmentary"])
                else:
                    # Below a caption only clear table pieces are taken, because prose usually follows.
                    light = not solid and (small or other["fragmentary"] or digits > 0.25)
                if not light:
                    break
                other["kind"] = target
                position += step
                hops += 1


def _merge_fragments(records, kinds):
    """Merge neighbouring records of the same verbatim kind into one."""
    merged = []
    for record in records:
        if merged and record["kind"] in kinds and merged[-1]["kind"] == record["kind"] and \
                merged[-1]["page_end"] == record["page"]:
            prev = merged[-1]
            glue = "\n" if record["kind"] in ("table", "figure_text") else " "
            prev["text"] = prev["text"] + glue + record["text"]
            prev["page_end"] = record["page_end"]
            prev["lines"] += record["lines"]
            prev["y1"] = record["y1"]
        else:
            merged.append(record)
    return merged


def _continuations(records, vocab):
    """Join a paragraph that stops in mid-sentence at a column or page end with its continuation."""
    out = []
    index = 0
    skip_kinds = ("caption", "table", "figure_text", "footnote", "front_matter")
    consumed = set()
    while index < len(records):
        if index in consumed:
            index += 1
            continue
        record = records[index]
        if record["kind"] in ("paragraph", "list_item"):
            while True:
                text = record["text"].rstrip()
                open_end = not ends_sentence(text)
                if not open_end:
                    break
                position = index + 1
                hops = 0
                while position < len(records) and (position in consumed or
                                                   (records[position]["kind"] in skip_kinds and hops < 6)):
                    if position not in consumed:
                        hops += 1
                    position += 1
                if position >= len(records):
                    break
                nxt = records[position]
                if nxt["kind"] != "paragraph" or nxt.get("break") not in ("flow", "block", "short", "gap"):
                    break
                if nxt.get("break") == "gap" and position == index + 1 and nxt["page"] == record["page_end"]:
                    break
                if abs((nxt["size"] or 0) - (record["size"] or 0)) > 0.7:
                    break
                start = nxt["text"].lstrip()
                last_word = (words(text[-24:]) or [""])[-1].lower()
                hyphen = bool(re.search(r"[A-Za-z]-$", text))
                operator_end = bool(re.search(r"[=+\u2212\u00d7(\[\u2070\u00b9\u00b2\u00b3\u2074-\u2079/<>\u2264\u2265]$", text))
                cut_by_flow = bool(record.get("full_last")) and nxt.get("break") in ("flow", "block")
                joins = hyphen or operator_end or _starts_continuation(start) or text.endswith(",") or \
                    last_word in OPEN_END_WORDS or cut_by_flow
                if not joins:
                    break
                record["text"] = join_lines([text, start], vocab)
                if nxt["page_end"] != record["page_end"]:
                    record["flags"].append("joined_across_pages")
                else:
                    record["flags"].append("joined_across_columns")
                record.setdefault("joins", []).append({"from_page": record["page_end"], "to_page": nxt["page"],
                                                       "skipped": hops})
                record["page_end"] = nxt["page_end"]
                record["lines"] += nxt["lines"]
                record["full_last"] = nxt.get("full_last", False)
                consumed.add(position)
        out.append(record)
        index += 1
    return out


def _split_references(records):
    """Mark the reference list and split it into entries."""
    out = []
    in_refs = False
    for record in records:
        if record["kind"] == "heading":
            bare = re.sub(r"^\s*((\d{1,2}(\.\d{1,2}){0,3}\.?)|([IVX]{1,5}\.)|([A-Z]\.))\s+", "", record["text"]).strip()
            if REFERENCES_RE.match(bare):
                in_refs = True
                out.append(record)
                continue
            if in_refs and AFTER_REFERENCES_RE.match(bare):
                in_refs = False
        if in_refs and record["kind"] in ("paragraph", "list_item", "footnote", "formula", "heading", "table",
                                          "figure_text"):
            pieces = re.split(r"(?<=\S)\s+(?=\[\d{1,3}\]\s)", record["text"])
            if len(pieces) == 1:
                pieces = re.split(r"(?<=[.\d)])\s+(?=\(\d{1,3}\)\s+[A-Z])", record["text"])
            for piece in pieces:
                piece = piece.strip()
                if not piece:
                    continue
                entry = dict(record)
                entry["text"] = piece
                entry["kind"] = "reference"
                entry["flags"] = list(record["flags"])
                out.append(entry)
        else:
            out.append(record)
    return out


def _records_from_logical(ir):
    records = []
    for block in ir.get("blocks", []):
        text = squeeze(block["text"]) if block.get("kind_hint") not in ("code", "formula", "table") \
            else block["text"].strip()
        if not text:
            continue
        hint = block.get("kind_hint")
        kind = hint if hint in ALL_KINDS else None
        if kind is None:
            if CAPTION_RE.match(text) and len(text) >= 8:
                kind = "caption"
            elif _looks_formula(text, 0.0, 1) and len(text) < 200:
                kind = "formula"
            elif LIST_RE.match(text) and len(text) < 600:
                kind = "list_item"
            elif len(text) <= 120 and (NUM_HEADING_RE.match(text) or HEADING_NAME_RE.match(text.strip())) and \
                    not ends_sentence(text):
                kind = "heading"
            else:
                kind = "paragraph"
        records.append({"text": text, "page": block.get("page"), "page_end": block.get("page"), "size": 0.0,
                        "bold": False, "math": 0.0, "lines": text.count("\n") + 1, "break": "block",
                        "y0": None, "y1": None, "x0": None, "x1": None, "page_height": 0.0,
                        "fragmentary": False, "flags": [], "kind": kind,
                        "source_ref": block.get("source_ref"), "level": block.get("level")})
    # The first line of a document is its title when it reads like one and no title is marked.
    if records and not any(r["kind"] == "title" for r in records):
        first = records[0]
        top_headings = sum(1 for r in records if r["kind"] == "heading" and r.get("level") in (None, 1))
        if first["kind"] == "heading" and first.get("level") in (None, 1) and \
                not HEADING_NAME_RE.match(first["text"].strip()) and not NUM_HEADING_RE.match(first["text"]) and \
                (top_headings == 1 or any(r["kind"] == "heading" and r.get("level") not in (None, 1)
                                          for r in records)):
            first["kind"] = "title"
        elif first["kind"] == "paragraph" and len(first["text"]) <= 200 and not ends_sentence(first["text"]) \
                and len(records) > 2 and len(words(first["text"])) >= 2:
            first["kind"] = "title"
    return records


def _role(heading_text):
    low = re.sub(r"^\s*((\d{1,2}(\.\d{1,2}){0,3}\.?)|([ivx]{1,5}\.)|([a-z]\.))\s+", "", heading_text.lower()).strip(" .:")
    table = (
        ("abstract", r"abstract|summary|\u6458\s*\u8981"),
        ("introduction", r"introduction|background|\u5f15\s*\u8a00|\u524d\s*\u8a00|\u7eea\s*\u8bba"),
        ("methods", r"method|experimental|materials|computational|approach|\u65b9\s*\u6cd5|\u5b9e\u9a8c"),
        ("results", r"result|\u7ed3\s*\u679c"),
        ("discussion", r"discussion|\u8ba8\s*\u8bba"),
        ("conclusion", r"conclu|outlook|\u7ed3\s*\u8bba|\u7ed3\s*\u8bed"),
        ("references", r"references|bibliography|literature cited|\u53c2\u8003\u6587\u732e"),
        ("acknowledgments", r"acknowledg|\u81f4\s*\u8c22"),
        ("appendix", r"appendix|supplementary|supporting|\u9644\s*\u5f55"),
    )
    for name, pattern in table:
        if re.search(pattern, low):
            return name
    return None


def _garbled(text):
    if not text:
        return False
    bad = text.count("\ufffd") + 6 * len(re.findall(r"\(cid:\d+\)", text))
    if bad / float(len(text)) > 0.05:
        return True
    letters = [c for c in text.lower() if "a" <= c <= "z"]
    if len(letters) >= 60:
        vowels = sum(1 for c in letters if c in "aeiou")
        ratio = vowels / float(len(letters))
        if ratio < 0.2 or ratio > 0.62:
            return True
    return False


def build_segments(ir, target_lang=None):
    """Turn an IR into numbered segments.

    Returns (segments, dropped, stats). `dropped` lists removed text with page and reason.
    """
    dropped = []
    stats = {"body_size": 0.0, "line_blocks": False, "leading": 0.0}
    if ir.get("layout"):
        lines = _flatten(ir)
        lines = _drop_margins(lines, len(ir.get("pages", [])), dropped)
        vocab = vocabulary([line["text"] for line in lines])
        body = _body_size(lines)
        blocks = {}
        for line in lines:
            entry = blocks.setdefault(line["block"], [0, 0])
            entry[0] += 1
            entry[1] += len(line["text"])
        total_chars = sum(entry[1] for entry in blocks.values()) or 1
        multi_chars = sum(entry[1] for entry in blocks.values() if entry[0] >= 3)
        # Some PDF writers put every line in a block of its own. Blocks then say nothing about paragraphs.
        line_blocks = len(blocks) >= 8 and multi_chars < 0.3 * total_chars
        leading = _leading(lines)
        _column_right(lines)
        paragraphs = _group_layout(lines, leading, line_blocks)
        records = [_paragraph_record(p, vocab) for p in paragraphs]
        records = [r for r in records if r["text"]]
        _classify_layout(records, body)
        _front_matter(records)
        _floats(records, body)
        _absorb_formula_pieces(records)
        records = _merge_fragments(records, ("formula", "table", "figure_text"))
        records = _continuations(records, vocab)
        for index, record in enumerate(records):
            if record["kind"] != "paragraph":
                continue
            before = records[index - 1] if index else None
            after = records[index + 1] if index + 1 < len(records) else None
            if before is not None and before["kind"] == "formula" and _starts_continuation(record["text"]):
                record["flags"].append("continues_after_formula")
            if after is not None and after["kind"] == "formula" and not ends_sentence(record["text"]):
                record["flags"].append("continues_into_formula")
        records = _split_references(records)
        stats.update({"body_size": body, "line_blocks": line_blocks, "leading": round(leading, 2)})
        if ir.get("ocr"):
            for record in records:
                record["flags"].append("ocr")
    else:
        vocab = set()
        records = _records_from_logical(ir)
        records = _split_references(records)
    segments = []
    section = None
    role = None
    width = 4 if len(records) > 999 else 3
    first_content = True
    for record in records:
        text = normalize_text(record["text"]).strip()
        if not text:
            continue
        kind = record["kind"]
        if kind == "heading":
            section = text
            role = _role(text) or role
            if _role(text) is None and record.get("level") in (None, 1, 2):
                role = None if not re.match(r"^\s*\d{1,2}\.\d", text) else role
        lang = guess_lang(text)
        flags = list(dict.fromkeys(record["flags"]))
        if kind in ("paragraph", "caption", "list_item") and _garbled(text):
            flags.append("garbled")
        segment = {
            "id": "P%0*d" % (width, len(segments) + 1), "kind": kind,
            "page": record["page"], "page_end": record["page_end"], "section": section, "role": role,
            "text": text, "lang": lang, "flags": flags, "source_ref": record.get("source_ref"),
            "translate": kind in TRANSLATABLE_KINDS, "why_not": None,
        }
        if record.get("joins"):
            segment["joins"] = record["joins"]
        if kind in VERBATIM_KINDS:
            segment["why_not"] = {
                "formula": "行间公式，原样保留",
                "code": "代码或原样文本块，原样保留",
                "figure": "图片占位，原样保留",
                "figure_text": "图内文字，原样保留",
                "reference": "参考文献条目，按学术惯例保留原文",
                "front_matter": "作者、单位或联系方式，保留原文",
            }[kind]
        elif kind == "table" and ir.get("layout"):
            segment["translate"] = False
            segment["why_not"] = "由版面抽取得到的表体，行列结构不可靠，原样保留"
        elif target_lang and lang == target_lang and kind != "heading" and len(text) >= 20:
            segment["translate"] = False
            segment["why_not"] = "原文已是目标语言，无需翻译"
            segment["flags"].append("already_target")
        elif lang == "none":
            segment["translate"] = False
            segment["why_not"] = "没有需要翻译的文字"
        if kind in ("paragraph", "caption", "list_item", "footnote") and lang in ("en", "zh", "mixed"):
            segment["sentences"] = split_sentences(text, lang)
        else:
            segment["sentences"] = [text]
        if kind == "paragraph" and first_content and role is None and segment["page"] in (None, 1) and \
                len(words(text)) >= 60 and not any(s["kind"] == "heading" for s in segments):
            segment["role"] = "abstract"
        if kind == "paragraph":
            first_content = False
        segments.append(segment)
    stats["segments"] = len(segments)
    stats["by_kind"] = {}
    for segment in segments:
        stats["by_kind"][segment["kind"]] = stats["by_kind"].get(segment["kind"], 0) + 1
    stats["dropped"] = len(dropped)
    return segments, dropped, stats
