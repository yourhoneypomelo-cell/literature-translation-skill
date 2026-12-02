"""Text normalization, language detection, sentence splitting, and DP sentence alignment.

Only the Python standard library is required.
"""
import math
import re

__version__ = "1.6.1-hybrid2"
SKILL_NAME = "weekly-skill"


# ===========================================================================
# textutil: normalization, language detection, sentence splitting
# ===========================================================================

LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
    "\ufb05": "ft", "\ufb06": "st",
}
SPACE_CHARS = "\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000"
INVISIBLE = "\u00ad\u200b\u200c\u200d\u2060\ufeff"
SUPERSCRIPT = {
    "0": "\u2070", "1": "\u00b9", "2": "\u00b2", "3": "\u00b3", "4": "\u2074", "5": "\u2075",
    "6": "\u2076", "7": "\u2077", "8": "\u2078", "9": "\u2079", "+": "\u207a", "-": "\u207b",
    "\u2212": "\u207b", "\u2013": "\u207b", "=": "\u207c", "(": "\u207d", ")": "\u207e",
    "n": "\u207f", "i": "\u2071",
}
SUPERSCRIPT_REVERSE = {v: k for k, v in SUPERSCRIPT.items() if k not in ("\u2212", "\u2013")}
SUBSCRIPT_REVERSE = {
    "\u2080": "0", "\u2081": "1", "\u2082": "2", "\u2083": "3", "\u2084": "4",
    "\u2085": "5", "\u2086": "6", "\u2087": "7", "\u2088": "8", "\u2089": "9",
    "\u208a": "+", "\u208b": "-",
}

_SPACE_TABLE = {ord(c): " " for c in SPACE_CHARS}
_INVISIBLE_TABLE = {ord(c): None for c in INVISIBLE}
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTISPACE_RE = re.compile(r"[ \t]+")

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*[A-Za-z]|[A-Za-z]")
CJK_PUNCT = "\u3002\uff01\uff1f\uff1b\uff0c\u3001\uff1a\u201c\u201d\u2018\u2019\uff08\uff09\u300a\u300b\u3010\u3011"


def normalize_text(text):
    """Clean text taken from a document without changing its meaning.

    Ligatures become letters, odd spaces become plain spaces, invisible characters and control
    characters are removed. Superscripts, Greek letters and symbols stay as they are.
    """
    if not text:
        return ""
    for lig, plain in LIGATURES.items():
        if lig in text:
            text = text.replace(lig, plain)
    text = text.translate(_SPACE_TABLE).translate(_INVISIBLE_TABLE)
    text = _CONTROL_RE.sub("", text)
    return text


def squeeze(text):
    """Collapse runs of spaces and tabs, strip the ends."""
    return _MULTISPACE_RE.sub(" ", text).strip()


def to_superscript(text):
    """Return text in Unicode superscripts, or `^{text}` when a character has no superscript form."""
    if text and all(c in SUPERSCRIPT or c in ", " for c in text):
        return "".join(SUPERSCRIPT.get(c, c) for c in text).replace(" ", "")
    return "^{" + text + "}"


def fold_scripts(text):
    """Map Unicode superscripts and subscripts back to plain characters, for comparisons only."""
    out = []
    for c in text:
        if c in SUPERSCRIPT_REVERSE:
            out.append(SUPERSCRIPT_REVERSE[c])
        elif c in SUBSCRIPT_REVERSE:
            out.append(SUBSCRIPT_REVERSE[c])
        else:
            out.append(c)
    return "".join(out)


def halfwidth(text):
    """Convert full-width ASCII variants to half-width, for comparisons only."""
    out = []
    for c in text:
        code = ord(c)
        if 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        elif code == 0x3000:
            out.append(" ")
        else:
            out.append(c)
    return "".join(out)


def cjk_count(text):
    return len(CJK_RE.findall(text))


def latin_letter_count(text):
    return sum(1 for c in text if ("a" <= c <= "z") or ("A" <= c <= "Z"))


def guess_lang(text):
    """Return 'zh', 'en', 'mixed' or 'none' for a piece of text."""
    cjk = cjk_count(text)
    latin = latin_letter_count(text)
    if cjk == 0 and latin == 0:
        return "none"
    # One Chinese character carries about as much as four to five Latin letters.
    weight_cjk = cjk * 4.5
    share = weight_cjk / (weight_cjk + latin)
    if share >= 0.7:
        return "zh"
    if share <= 0.12:
        return "en"
    return "mixed"


def words(text):
    return LATIN_WORD_RE.findall(text)


def text_units(text):
    """Size of a text for length comparisons: English words plus Chinese characters."""
    return len(words(text)) + cjk_count(text)


# --- sentence splitting -------------------------------------------------------------------------

_ABBREVIATIONS = {
    "e.g", "i.e", "fig", "figs", "eq", "eqs", "eqn", "eqns", "ref", "refs", "vs", "cf", "dr", "prof",
    "mr", "mrs", "ms", "no", "nos", "approx", "ca", "resp", "tab", "sec", "secs", "sect", "vol", "pp",
    "p", "inc", "ltd", "co", "corp", "st", "jr", "sr", "viz", "ed", "eds", "dept", "univ", "suppl",
    "supp", "ch", "chap", "al", "etc", "wt", "at", "mol", "min", "max", "temp", "conc", "calc",
    "exp", "obs", "lit", "cal", "anal", "found", "sat", "aq", "sol", "soln", "equiv", "av", "avg",
    "std", "dev", "var", "est", "nr", "nat", "phys", "chem", "rev", "lett", "sci", "proc", "trans",
    "int", "j", "am", "soc", "appl", "mater", "res", "commun", "biol", "med", "eng", "technol",
}
_SENTENCE_STARTERS = {
    "the", "this", "these", "those", "that", "in", "we", "it", "however", "here", "our", "their",
    "they", "a", "an", "for", "to", "as", "on", "at", "by", "with", "when", "while", "although",
    "moreover", "furthermore", "therefore", "thus", "then", "after", "before", "since", "because",
    "both", "all", "each", "such", "there", "from", "if", "based", "using", "recently", "finally",
    "first", "second", "third", "next", "note", "similar", "similarly", "consequently", "hence",
    "additionally", "another", "one", "two", "several", "many", "most", "some", "no", "not",
}
_SUPER_RUN = "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207b\u207a"
_EN_BOUNDARY_RE = re.compile(
    r"([.!?]+)([\"'\u201d\u2019)\]]*(?:[" + _SUPER_RUN + r"][" + _SUPER_RUN + r",]*)?(?:\[[\d,\-\u2013 ]+\])?)"
    r"(\s+)(?=(?:[\"'\u201c\u2018(\[]*[A-Z0-9\u0391-\u03a9]|\((?:[ivx]{1,4}|[a-z])\)\s|\[[A-Za-z][A-Za-z0-9_\-]{0,15}\]))")
_ZH_BOUNDARY_RE = re.compile(r"([\u3002\uff01\uff1f!?]+[\u201d\u2019\u300d\u300f\uff09)\]\u3011]*)")
_WORD_BEFORE_RE = re.compile(r"([A-Za-z][A-Za-z.]*)$")


def _is_abbreviation_end(left, next_text):
    """Decide whether the period at the end of `left` belongs to an abbreviation, not a sentence."""
    match = _WORD_BEFORE_RE.search(left)
    if not match:
        return False
    token = match.group(1).rstrip(".")
    low = token.lower()
    next_word = re.match(r"[\"'\u201c\u2018(\[]*([A-Za-z]+)", next_text)
    next_low = next_word.group(1).lower() if next_word else ""
    if low in ("et al", "al", "etc"):
        # "et al." ends a sentence only when a typical sentence opener follows.
        return next_low not in _SENTENCE_STARTERS
    if low in _ABBREVIATIONS or low.replace(".", "") in ("eg", "ie"):
        return True
    # A single capital letter is an initial, as in "J. Smith", unless it is a unit after a number or a
    # degree sign, as in "300 K." and "25 °C.", or a typical sentence opener follows.
    if len(token) == 1 and token.isupper():
        before = left[:match.start()].rstrip()
        if before.endswith("\u00b0") or re.search(r"\d$", before) or next_low in _SENTENCE_STARTERS:
            return False
        return True
    # Dotted abbreviations such as "U.S." or "a.u.".
    if "." in token and all(len(part) <= 2 for part in token.split(".")):
        return True
    return False


def split_sentences_en(text):
    """Split English prose into sentences. Abbreviations, initials and decimals do not split."""
    text = text.strip()
    if not text:
        return []
    sentences = []
    start = 0
    for match in _EN_BOUNDARY_RE.finditer(text):
        end = match.end(2)
        left = text[start:match.start(1)]
        if match.group(1) == "." and _is_abbreviation_end(left, text[match.end():]):
            continue
        # A number followed by a period and a digit is an enumeration such as "1. 2".
        piece = text[start:end].strip()
        if len(piece) < 2:
            continue
        sentences.append(piece)
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def split_sentences_zh(text):
    """Split Chinese prose into sentences at full stops, question marks and exclamation marks."""
    text = text.strip()
    if not text:
        return []
    parts = _ZH_BOUNDARY_RE.split(text)
    sentences = []
    buffer = ""
    for part in parts:
        if not part:
            continue
        if _ZH_BOUNDARY_RE.fullmatch(part):
            buffer += part
            if buffer.strip():
                sentences.append(buffer.strip())
            buffer = ""
        else:
            buffer += part
    if buffer.strip():
        sentences.append(buffer.strip())
    merged = []
    for sentence in sentences:
        # A fragment without any letter or character belongs to the previous sentence.
        if merged and not (CJK_RE.search(sentence) or LATIN_WORD_RE.search(sentence)):
            merged[-1] += sentence
        else:
            merged.append(sentence)
    return merged


def split_sentences(text, lang=None):
    lang = lang or guess_lang(text)
    if lang == "zh":
        return split_sentences_zh(text)
    if lang == "mixed":
        out = []
        for part in split_sentences_zh(text):
            out.extend(split_sentences_en(part) if guess_lang(part) == "en" else [part])
        return out
    return split_sentences_en(text)


_TERMINAL_RE = re.compile(
    r"[.!?\u3002\uff01\uff1f:\uff1a;\uff1b][\"'\u201d\u2019)\]\u300d\uff09]*"
    r"(\s*(\[[\d,\-\u2013\u2014 ]+\]|[" + _SUPER_RUN + r"][" + _SUPER_RUN + r",\uff0c]*))?\s*$")


def ends_sentence(text):
    """True when the text ends with sentence-final punctuation.

    A closing quote or bracket and a citation marker such as `[12]` or a superscript run may follow.
    """
    return bool(_TERMINAL_RE.search(text))


def shorten(text, limit=80):
    text = squeeze(text.replace("\n", " "))
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "\u2026"


# --- joining lines ------------------------------------------------------------------------------

HYPHEN_PREFIXES = {
    "self", "well", "high", "low", "long", "short", "two", "three", "four", "five", "six", "first", "second",
    "third", "cross", "non", "state", "real", "large", "small", "fine", "full", "half", "single", "double",
    "multi", "many", "all", "post", "pre", "quasi", "semi", "near", "far", "open", "closed", "in", "on",
    "off", "out", "up", "down", "top", "bottom", "back", "front", "room", "time", "space", "zero", "one", "per",
}
_HYPHEN_SUFFIXES = {
    "based", "style", "level", "free", "wide", "like", "driven", "aware", "guided", "specific", "dependent",
    "induced", "mediated", "assisted", "related", "oriented", "scale", "term", "order", "step", "stage",
    "dimensional", "exploiting", "preserving", "returning", "returned", "using",
}
CLOSED_COMPOUNDS = {
    "understand", "understanding", "understood", "without", "within", "however", "moreover", "therefore",
    "overall", "output", "outputs", "input", "inputs", "background", "framework", "frameworks", "network",
    "networks", "workflow", "throughput", "breakdown", "wavelength", "wavelengths", "bandgap", "somewhat",
    "otherwise", "furthermore", "nevertheless", "nonetheless", "whereas", "throughout", "although",
    "together", "another", "become", "becomes", "between", "because", "before", "behavior", "benchmark",
    "benchmarks", "database", "databases", "dataset", "datasets", "feedback", "forward", "backward",
    "upward", "downward", "afterward", "outcome", "outcomes", "overlap", "overview", "overcome",
    "underlying", "undergo", "undertake", "upstream", "downstream", "widespread", "worldwide", "today",
    "towards", "toward", "update", "updated", "upper", "into", "onto", "upon", "cannot", "whether",
    "itself", "themselves", "herein", "thereby", "thereafter", "whereby", "meanwhile", "likewise",
    "straightforward", "standpoint", "baseline", "baselines", "pipeline", "pipelines", "outline", "online",
    "offline", "guideline", "guidelines", "timeline", "nanoparticle", "nanoparticles", "nanowire",
    "nanowires", "nanotube", "nanotubes", "nanosheet", "nanosheets", "nanostructure", "nanostructures",
    "microstructure", "microscopy", "heterostructure", "heterostructures", "superconductor", "semiconductor",
    "semiconductors", "photocatalyst", "photocatalytic", "electrochemical", "electrocatalyst",
    "thermodynamic", "thermodynamics", "ferroelectric", "ferromagnetic", "antiferromagnetic",
    "biomolecule", "biomarker", "biomarkers", "hydrogen", "hydroxide", "oxidation", "viewpoint",
    "counterpart", "counterparts", "drawback", "drawbacks", "shortcoming", "trade", "layout", "setup",
    "inside", "outside", "beside", "besides", "anything", "everything", "nothing", "something", "sometimes",
    "anywhere", "everywhere", "moreover", "notwithstanding", "nowadays", "whatever", "whenever", "wherever",
    "albeit", "henceforth", "hereafter", "inasmuch", "insofar", "whereupon", "wherein",
    "perform", "performed", "performing", "performance", "performances", "percent", "percentage", "perfect",
    "period", "periodic", "permanent", "permit", "permits", "permitted", "persist", "persuade", "perceive",
}


def dehyphenate(left, right, vocab):
    """Join `left` that ends with a hyphen at a line end with `right`, the start of the next line."""
    match_left = re.search(r"([A-Za-z]+(?:-[A-Za-z]+)*)-$", left)
    match_right = re.match(r"([a-z]+)", right)
    if not match_left or not match_right:
        return left + right
    first = match_left.group(1)
    second = match_right.group(1)
    head = first.split("-")[-1]
    joined = (head + second).lower()
    pair = head.lower() + "-" + second
    keep = False
    if "-" in first:
        keep = True                      # "state-of-the-" + "art"
    elif pair in vocab:
        keep = True                      # the compound is written with a hyphen elsewhere in the text
    elif joined in CLOSED_COMPOUNDS or joined in vocab:
        keep = False                     # the joined word is a known word
    elif len(head) == 1 and len(second) >= 3:
        keep = True                      # "d-" + "electrons", "n-" + "type"
    elif head.isupper() and len(head) >= 2:
        keep = True                      # "RAG-" + "style", "LLM-" + "based"
    elif head.lower() == "on" and second == "top":
        keep = True                      # "on-" + "top"
    elif second in _HYPHEN_SUFFIXES and len(head) >= 2:
        keep = True                      # "format-" + "exploiting", "sample-" + "level"
    elif head.lower() in HYPHEN_PREFIXES and second in vocab:
        keep = True                      # "low-" + "power", "per-" + "sample"
    elif len(head) >= 4 and len(second) >= 4 and head.lower() in vocab and second in vocab:
        keep = True                      # "energy-" + "efficient"
    if keep:
        return left + right
    return left[:-1] + right


def join_lines(texts, vocab=()):
    """Join the lines of one paragraph into running text."""
    out = ""
    for text in texts:
        piece = text.strip()
        if not piece:
            continue
        if not out:
            out = piece
        elif out.endswith("-") and re.search(r"[A-Za-z]-$", out) and re.match(r"^(?:and|or|nor)\b", piece):
            out = out + " " + piece      # suspended hyphen: "singlet-" + "and triplet"
        elif out.endswith("-") and re.search(r"[A-Za-z]-$", out) and piece[:1].islower():
            out = dehyphenate(out, piece, vocab)
        elif out.endswith("-") and re.search(r"[A-Za-z0-9]-$", out) and (piece[:1].isupper() or piece[:1].isdigit()):
            left_caps = re.search(r"\b([A-Z]{2,})-$", out)
            right_caps = re.match(r"^([A-Z]{2,})\b", piece)
            if left_caps and right_caps and (left_caps.group(1) + right_caps.group(1)).lower() in vocab and \
                    (left_caps.group(1) + "-" + right_caps.group(1)).lower() not in vocab:
                out = out[:-1] + piece   # broken acronym such as "SI-" + "GIR" -> "SIGIR"
            else:
                out = out + piece        # "CSF-" + "ROKS": a hyphenated name split at the line end
        elif out.endswith(".-") and piece[:1].isupper():
            out = out + piece            # hyphenated initials such as "G. K.-" + "L."
        elif out.endswith("\u2013") and re.search(r"[A-Za-z0-9]\u2013$", out) and re.match(r"^[A-Za-z0-9]", piece):
            out = out + piece            # en-dash compound or page range: "Clebsch–Gordan", "2309–2322"
        elif re.search(r"(?:https?://|//[\w.\-]+/)\S*[/.:\-_]$", out):
            out = out + piece            # URL wrapped at a slash, dot or dash
        elif out.endswith(("\u2010", "\u2011")) and piece[:1].islower():
            out = out[:-1] + piece
        elif cjk_count(out[-1:]) and cjk_count(piece[:1]):
            out += piece
        else:
            out += " " + piece
    return squeeze(out)


def vocabulary(lines):
    """Words of four letters or more, and hyphenated compounds, that the text itself writes out."""
    vocab = set()
    prev_cut = False
    for text in lines:
        body = text.rstrip()
        cut = body.endswith("-")
        scan = re.sub(r"^\s*[a-z]+", "", body) if prev_cut else body
        tokens = re.findall(r"[A-Za-z]{4,}", scan)
        if cut and tokens:
            tokens = tokens[:-1]
        for token in tokens:
            vocab.add(token.lower())
        for pair in re.findall(r"\b([A-Za-z]{2,})-([a-z]{2,})\b", scan):
            vocab.add(pair[0].lower() + "-" + pair[1])
        prev_cut = cut
    return vocab


# ===========================================================================
# align: sentence alignment inside one paragraph pair
# ===========================================================================

BEADS = (
    (1, 1, 0.0),
    (1, 2, 2.3), (2, 1, 2.3),
    (2, 2, 4.2),
    (1, 3, 3.6), (3, 1, 3.6),
    (1, 0, 5.6), (0, 1, 5.6),
)
_ANCHOR_RE = re.compile(r"\d+(?:\.\d+)?|[A-Za-z][A-Za-z0-9\-]{2,}")
_VARIANCE = 9.0


def _sent_length(text):
    return max(1, len(re.sub(r"\s+", "", text)))


def _anchors(text, keep_words):
    found = set()
    for token in _ANCHOR_RE.findall(text):
        if token[0].isdigit():
            found.add(token)
        elif keep_words:
            found.add(token.lower())
    return found


def _length_cost(src_len, tgt_len, ratio):
    if src_len == 0 and tgt_len == 0:
        return 0.0
    mean = (src_len + tgt_len / ratio) / 2.0
    delta = (tgt_len - src_len * ratio) / math.sqrt(max(1.0, mean) * _VARIANCE * ratio * ratio)
    tail = 1.0 - 0.5 * (1.0 + math.erf(abs(delta) / math.sqrt(2.0)))
    return -math.log(max(2.0 * tail, 1e-12))


def align(source_sentences, target_sentences):
    """Align two lists of sentences.

    Returns {"beads": [{"src": [1], "tgt": [1, 2]}, ...], "confidence": "high" | "medium" | "low"}.
    Sentence numbers start at 1.
    """
    n = len(source_sentences)
    m = len(target_sentences)
    if n == 0 or m == 0:
        return {"beads": [{"src": list(range(1, n + 1)), "tgt": list(range(1, m + 1))}] if (n or m) else [],
                "confidence": "low"}
    src_len = [_sent_length(s) for s in source_sentences]
    tgt_len = [_sent_length(s) for s in target_sentences]
    ratio = float(sum(tgt_len)) / float(sum(src_len))
    ratio = min(max(ratio, 0.05), 20.0)
    # Words in Latin letters inside the translation are names, abbreviations or identifiers that
    # were kept; they anchor a target sentence to the source sentence that holds the same word.
    target_words = set()
    for sentence in target_sentences:
        target_words |= _anchors(sentence, True)
    src_anchor = []
    for sentence in source_sentences:
        anchors = _anchors(sentence, True)
        src_anchor.append({a for a in anchors if a[0].isdigit() or a in target_words})
    tgt_anchor = [_anchors(s, True) for s in target_sentences]
    infinity = float("inf")
    cost = [[infinity] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if cost[i][j] == infinity:
                continue
            for di, dj, penalty in BEADS:
                ni, nj = i + di, j + dj
                if ni > n or nj > m:
                    continue
                s_len = sum(src_len[i:ni])
                t_len = sum(tgt_len[j:nj])
                step = _length_cost(s_len, t_len, ratio) + penalty
                if di and dj:
                    s_anchor = set().union(*src_anchor[i:ni])
                    t_anchor = set().union(*tgt_anchor[j:nj])
                    shared = len(s_anchor & t_anchor)
                    lost = len(s_anchor - t_anchor)
                    step -= min(4.0, 0.9 * shared)
                    step += min(3.0, 0.6 * lost)
                total = cost[i][j] + step
                if total < cost[ni][nj]:
                    cost[ni][nj] = total
                    back[ni][nj] = (i, j)
    beads = []
    i, j = n, m
    while (i, j) != (0, 0) and back[i][j] is not None:
        pi, pj = back[i][j]
        beads.append({"src": list(range(pi + 1, i + 1)), "tgt": list(range(pj + 1, j + 1))})
        i, j = pi, pj
    beads.reverse()
    if not beads:
        beads = [{"src": list(range(1, n + 1)), "tgt": list(range(1, m + 1))}]
    if any(not bead["src"] or not bead["tgt"] for bead in beads):
        confidence = "low"
    elif all(len(bead["src"]) == 1 and len(bead["tgt"]) == 1 for bead in beads):
        confidence = "high"
    else:
        confidence = "medium"
    return {"beads": beads, "confidence": confidence}


"""Document extraction (PDF, DOCX, HTML, LaTeX, Markdown, text, JSON, OCR) and segmentation.

Only the Python standard library is required; optional PDF tools are used when present.
"""
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

# ===========================================================================
# extract: PDF, DOCX, HTML, LaTeX, Markdown, plain text, JSON and OCR
# ===========================================================================

PDF_EXT = {".pdf"}
TEXT_EXT = {".txt", ".text"}
MD_EXT = {".md", ".markdown", ".mkd", ".rst"}
TEX_EXT = {".tex", ".latex"}
HTML_EXT = {".html", ".htm", ".xhtml"}
XML_EXT = {".xml", ".nxml", ".jats"}
DOCX_EXT = {".docx"}
JSON_EXT = {".json"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
DOC_EXT = PDF_EXT | TEXT_EXT | MD_EXT | TEX_EXT | HTML_EXT | XML_EXT | DOCX_EXT | IMAGE_EXT

_RESOURCES_YAML_CACHE = None
_PATH_TOKEN_RE = re.compile(r"(?:^|[\s:\"'=])(/(?:[A-Za-z0-9._+\-]+/)+[A-Za-z0-9._+\-]+)")


def _resources_yaml_paths():
    """Read declared tool/bin paths from environment/resources.yaml when present in the container."""
    global _RESOURCES_YAML_CACHE
    if _RESOURCES_YAML_CACHE is not None:
        return _RESOURCES_YAML_CACHE
    candidates = [
        os.environ.get("LT_RESOURCES_YAML", ""),
        os.path.join(os.getcwd(), "environment", "resources.yaml"),
        "/app/environment/resources.yaml",
        "/input/environment/resources.yaml",
        "/environment/resources.yaml",
    ]
    found = []
    seen = set()
    for cfg in candidates:
        if not cfg or not os.path.isfile(cfg):
            continue
        try:
            with open(cfg, encoding="utf-8", errors="replace") as handle:
                text = handle.read(65536)
        except OSError:
            continue
        for raw in _PATH_TOKEN_RE.findall(text):
            cleaned = raw.rstrip(",;)]}\"'")
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                found.append(cleaned)
    _RESOURCES_YAML_CACHE = found
    return found


def _find_tool(name):
    """Locate an external CLI tool on PATH first, then via environment/resources.yaml paths."""
    if shutil.which(name):
        return name
    for declared in _resources_yaml_paths():
        base = os.path.basename(declared)
        if base == name or (os.name == "nt" and base.lower() in (name.lower(), name.lower() + ".exe")):
            if os.path.isfile(declared) and os.access(declared, os.X_OK):
                return declared
        if os.path.isdir(declared):
            for suffix in ("", ".exe") if os.name == "nt" else ("",):
                candidate = os.path.join(declared, name + suffix)
                if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                    return candidate
        parent = os.path.dirname(declared)
        if parent and os.path.isdir(parent):
            for suffix in ("", ".exe") if os.name == "nt" else ("",):
                candidate = os.path.join(parent, name + suffix)
                if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                    return candidate
    return None

MATH_FONT_RE = re.compile(
    r"cmmi|cmsy|cmex|msbm|msam|symbol|mtsy|mtex|mtmi|rmtmi|mathematicalpi|cambria\s*math|stix.*math|"
    r"lmmath|math|rsfs|eufm|wasy|stmary|txsy|pxsy|esint|euex", re.I)
SUPER_CORE_RE = re.compile(r"^[0-9,\-\u2013\u2212+ ]+$")
_CMEX_MAP = {
    "P": "\u2211", "X": "\u2211",
    "\x00": "(", "\x01": ")", "\x02": "[", "\x03": "]",
    "\x10": "(", "\x11": ")", "\x12": "(", "\x13": ")",
}
_CMEX_PUA_RE = re.compile(r"[\uf8eb-\uf8f8]")


def _remap_cmex(text):
    """Map TeX CMEX math extension glyphs (sum P/X, tall delimiters) before control-char stripping."""
    out = "".join(_CMEX_MAP.get(ch, ch) for ch in text)
    return _CMEX_PUA_RE.sub("", out)


def _format_fitz_line(spans):
    """Assemble line text and metadata from PyMuPDF spans with vertical superscript/CMEX checks."""
    non_empty = [s for s in spans if (s.get("text") or "").strip()]
    largest = max((float(s.get("size") or 0.0) for s in non_empty), default=0.0)
    # Reference baseline y from full-size spans so raised superscripts and lowered subscripts stay distinct.
    base_ys = []
    for s in non_empty:
        sz = float(s.get("size") or 0.0)
        if sz > 0.82 * largest:
            orig = s.get("origin")
            y_val = float(orig[1]) if orig else float(s["bbox"][3])
            base_ys.extend([y_val] * max(1, len((s.get("text") or "").strip())))
    ref_y = sorted(base_ys)[len(base_ys) // 2] if base_ys else None

    items = []
    total = 0
    bold = 0
    math = 0
    sizes = {}
    for span in spans:
        raw_text = span.get("text") or ""
        if not raw_text:
            continue
        flags = int(span.get("flags") or 0)
        font = span.get("font") or ""
        if "cmex" in font.lower():
            raw_text = _remap_cmex(raw_text)
        core = raw_text.strip()
        count = len(core)
        sz = float(span.get("size") or 0.0)
        orig = span.get("origin")
        orig_y = float(orig[1]) if orig else float((span.get("bbox") or (0, 0, 0, 0))[3])
        if ref_y is not None and largest > 0:
            raised = bool(core) and sz <= 0.82 * largest and orig_y <= ref_y - 0.12 * largest
        else:
            raised = bool(core) and bool(flags & 1) and sz <= 0.82 * largest
        items.append({"text": raw_text, "core": core, "raised": raised, "orig_y": orig_y, "size": sz})
        total += count
        if not raised and count:
            key = round(sz, 1)
            sizes[key] = sizes.get(key, 0) + count
        if flags & 16 or "bold" in font.lower() or font.lower().endswith(("-b", ".b", "-bd")):
            bold += count
        if MATH_FONT_RE.search(font):
            math += count

    parts = []
    idx = 0
    seen_non_space = False
    while idx < len(items):
        item = items[idx]
        if not item["raised"]:
            parts.append(item["text"])
            if item["core"]:
                seen_non_space = True
            idx += 1
            continue
        # Group contiguous raised small spans at the same vertical level (e.g. 2^{m-1} or citations).
        group = [item]
        j = idx + 1
        while j < len(items):
            nxt = items[j]
            if nxt["raised"] and abs(nxt["orig_y"] - item["orig_y"]) <= max(1.8, 0.25 * largest):
                group.append(nxt)
                j += 1
            elif not nxt["core"] and j + 1 < len(items) and items[j + 1]["raised"] and \
                    abs(items[j + 1]["orig_y"] - item["orig_y"]) <= max(1.8, 0.25 * largest):
                group.append(nxt)
                j += 1
            else:
                break
        combined = "".join(g["text"] for g in group)
        lead_ws = combined[: len(combined) - len(combined.lstrip())]
        trail_ws = combined[len(combined.rstrip()):]
        run = combined.strip()
        next_non_empty = next((items[k] for k in range(j, len(items)) if items[k]["core"]), None)
        if not seen_non_space and re.match(r"^\d{1,2}$", run) and next_non_empty and not next_non_empty["raised"] \
                and re.match(r"^(?:https?://|[A-Z][a-z])", next_non_empty["core"]):
            # Footnote marker glued to the first word or URL ("1https://...", "2We...").
            parts.append(lead_ws + to_superscript(run) + " ")
        elif run and len(run) <= 14 and SUPER_CORE_RE.match(run):
            parts.append(lead_ws + to_superscript(run) + trail_ws)
        elif run and len(run) <= 14 and re.search(r"[0-9\-\u2212+]", run) and re.search(r"[A-Za-z]", run):
            # Mixed algebraic exponent such as m-1 in 2^{m-1}: preserve whole exponent instead of 2m⁻¹.
            parts.append(lead_ws + "^{" + run + "}" + trail_ws)
        else:
            parts.append(combined)
        seen_non_space = True
        idx = j

    text = normalize_text("".join(parts))
    dominant = max(sizes.items(), key=lambda entry: entry[1])[0] if sizes else round(largest, 1)
    return text, dominant, total, bold, math


class ExtractError(Exception):
    """Raised when one extractor cannot read a file. The chain then tries the next one."""


def _time_left(deadline):
    return deadline is None or time.time() < deadline


def detect_type(path):
    """Return 'pdf', 'docx', 'html', 'xml', 'tex', 'md', 'json', 'image' or 'text' for a file."""
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "rb") as handle:
            head = handle.read(2048)
    except OSError:
        head = b""
    if head.startswith(b"%PDF-") or ext in PDF_EXT:
        return "pdf"
    if ext in DOCX_EXT or (head.startswith(b"PK") and ext in ("", ".docx")):
        return "docx"
    if ext in IMAGE_EXT:
        return "image"
    if ext in HTML_EXT:
        return "html"
    if ext in XML_EXT:
        return "xml"
    if ext in TEX_EXT:
        return "tex"
    if ext in MD_EXT:
        return "md"
    if ext in JSON_EXT:
        return "json"
    low = head.lstrip().lower()
    if low.startswith(b"<!doctype html") or low.startswith(b"<html"):
        return "html"
    if low.startswith(b"<?xml") or low.startswith(b"<article"):
        return "xml"
    if b"\\documentclass" in head or b"\\begin{document}" in head:
        return "tex"
    return "text"


def read_text_file(path):
    """Read a text file as UTF-8, falling back to GB18030 and Latin-1. Returns (text, encoding)."""
    with open(path, "rb") as handle:
        data = handle.read()
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            if encoding == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "latin-1"


# --- PDF: PyMuPDF --------------------------------------------------------------------------------

def _pdf_fitz(path, pages, deadline):
    try:
        import fitz  # PyMuPDF
    except Exception as exc:  # noqa: BLE001 - optional dependency
        raise ExtractError("PyMuPDF not importable: %s" % exc)
    try:
        doc = fitz.open(path)
    except Exception as exc:  # noqa: BLE001
        raise ExtractError("PyMuPDF cannot open the file: %s" % exc)
    if getattr(doc, "needs_pass", False):
        raise ExtractError("the PDF is encrypted")
    out_pages = []
    warnings = []
    for index in range(doc.page_count):
        number = index + 1
        if pages and number not in pages:
            continue
        if not _time_left(deadline):
            warnings.append("time limit reached after page %d of %d" % (number - 1, doc.page_count))
            break
        page = doc[index]
        raw = page.get_text("dict")
        width = float(raw.get("width") or page.rect.width)
        height = float(raw.get("height") or page.rect.height)
        blocks = []
        image_area = 0.0
        for raw_block in raw.get("blocks", []):
            if raw_block.get("type") == 1:
                x0, y0, x1, y1 = raw_block["bbox"]
                image_area += max(0.0, x1 - x0) * max(0.0, y1 - y0)
                continue
            lines = []
            for raw_line in raw_block.get("lines", []):
                direction = raw_line.get("dir") or (1.0, 0.0)
                text, dominant, total, bold, math = _format_fitz_line(raw_line.get("spans", []))
                if not text.strip():
                    continue
                x0, y0, x1, y1 = raw_line["bbox"]
                lines.append({
                    "text": text.rstrip(), "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "size": dominant,
                    "bold": bool(total and bold >= 0.6 * total),
                    "math": round(math / total, 2) if total else 0.0,
                    "rotated": abs(direction[0]) < 0.9,
                })
            if lines:
                x0, y0, x1, y1 = raw_block["bbox"]
                blocks.append({"page": number, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "lines": lines})
        chars = sum(len(line["text"]) for block in blocks for line in block["lines"])
        area = width * height or 1.0
        out_pages.append({
            "number": number, "width": width, "height": height, "chars": chars,
            "image_ratio": round(min(1.0, image_area / area), 3),
            "blocks": blocks,
        })
    _order_document_pages(out_pages)
    return {"method": "pymupdf", "layout": True, "page_count": doc.page_count, "pages": out_pages,
            "warnings": warnings, "meta": dict(doc.metadata or {})}


# --- PDF: pdftotext -bbox-layout -----------------------------------------------------------------

def _run(cmd, timeout):
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise ExtractError("%s is not installed" % cmd[0])
    except subprocess.TimeoutExpired:
        raise ExtractError("%s timed out after %d s" % (cmd[0], timeout))
    if proc.returncode != 0:
        raise ExtractError("%s exited %d: %s" % (cmd[0], proc.returncode,
                                                 proc.stderr.decode("utf-8", "replace")[:200]))
    return proc.stdout


def _timeout(deadline, cap=45):
    if deadline is None:
        return cap
    return max(3, min(cap, int(deadline - time.time())))


def _merge_same_row_blocks(blocks, width):
    """Join adjacent single-line blocks on the same row (e.g. pdftotext splitting '1' and 'Introduction')."""
    if len(blocks) < 2:
        return blocks
    ordered = sorted(blocks, key=lambda b: (round(b["y0"] / 3.0), b["x0"]))
    mid = width / 2.0 if width else 300.0
    out = []
    for block in ordered:
        if out and len(block["lines"]) == 1 and len(out[-1]["lines"]) == 1:
            prev = out[-1]
            l1, l2 = prev["lines"][0], block["lines"][0]
            if not l1.get("rotated") and not l2.get("rotated"):
                h1 = max(1.0, l1["y1"] - l1["y0"])
                h2 = max(1.0, l2["y1"] - l2["y0"])
                overlap = min(l1["y1"], l2["y1"]) - max(l1["y0"], l2["y0"])
                gap = l2["x0"] - l1["x1"]
                same_half = (l1["x1"] <= mid + 12 and l2["x1"] <= mid + 12) or \
                    (l1["x0"] >= mid - 12 and l2["x0"] >= mid - 12)
                short_prefix = len(l1["text"]) <= 12 and gap <= 32.0
                # Single-column lines crossing the page midpoint still join closely spaced inline tails
                # (e.g. CJK line + "[1]。" or "3.2%。") without ever bridging a two-column gutter (>= 18 pt).
                tight_inline = gap <= 14.0
                if overlap >= 0.5 * min(h1, h2) and -4.0 <= gap <= 42.0 and (same_half or short_prefix or tight_inline):
                    glue = "" if gap < 0.12 * max(l1.get("size") or 8.0, 1.0) else " "
                    l1["text"] = squeeze(l1["text"] + glue + l2["text"])
                    l1["x0"] = min(l1["x0"], l2["x0"])
                    l1["x1"] = max(l1["x1"], l2["x1"])
                    l1["y0"] = min(l1["y0"], l2["y0"])
                    l1["y1"] = max(l1["y1"], l2["y1"])
                    if l2.get("size") and (not l1.get("size") or len(l2["text"]) > len(l1["text"]) // 2):
                        l1["size"] = l2["size"]
                    prev["x0"] = min(prev["x0"], block["x0"])
                    prev["x1"] = max(prev["x1"], block["x1"])
                    prev["y0"] = min(prev["y0"], block["y0"])
                    prev["y1"] = max(prev["y1"], block["y1"])
                    continue
        out.append(block)
    return out


_CHECKMARK_ONLY_RE = re.compile(r"^[\u2713\u2714\u2715\u2716\u2717\u2718\u00d7\u2014\-\s]+$")
_CHECKMARK_HAS_RE = re.compile(r"[\u2713\u2714\u2715\u2716\u2717\u2718\u00d7]")


def _join_rotated_header_chunks(chunks):
    """Join Poppler word fragments along one 45-degree rotated table column header (bottom-to-top)."""
    # Sort bottom-to-top (descending y1), tie-breaking left-to-right (ascending x0).
    ordered = sorted(chunks, key=lambda c: (-c["y1"], c["x0"]))
    out = ""
    prev = None
    for item in ordered:
        txt = item["text"].strip()
        if not txt:
            continue
        if not out:
            out = txt
            prev = item
            continue
        # Poppler splits single rotated words into tiny overlapping chunks ("Fo"+"rm"+"al o"+"bj.");
        # insert a space only on a clear word boundary (e.g. after standalone "No" or wide gap).
        gap_y = prev["y0"] - item["y1"]
        same_line_space = abs(item["y1"] - prev["y1"]) <= 1.8 and (item["x0"] - prev["x1"]) >= 1.2
        prev_word = out.rsplit(" ", 1)[-1]
        if prev_word.lower() in ("no", "not", "pre", "non") and not txt.startswith("-"):
            out = out + " " + txt
        elif same_line_space or (gap_y > 3.5 and not out.endswith("-") and not txt.startswith("-")):
            out = out + " " + txt
        else:
            out = out + txt
        prev = item
    # Clean artifacts where Poppler broke a word before a hyphen ("Pr e-LLM" -> "Pre-LLM")
    # or glued a lowercase letter to an uppercase acronym ("extraLLM" -> "extra LLM").
    out = re.sub(r"\b([A-Za-z]{2})\s+([a-z])(?=-)", r"\1\2", out)
    out = re.sub(r"([a-z])([A-Z]{2,})\b", r"\1 \2", out)
    out = re.sub(r"\s*-\s*", "-", out)
    return squeeze(out)


def _reconstruct_pdftotext_checkmark_tables(blocks):
    """Reconstruct checkmark-grid tables (including 45-degree rotated headers) from pdftotext-bbox blocks."""
    # Identify narrow vertical columns containing only ✓/× symbols.
    col_indices = []
    for idx, blk in enumerate(blocks):
        lines = blk.get("lines") or []
        if len(lines) < 2 or (blk["x1"] - blk["x0"]) > 24.0:
            continue
        if all(_CHECKMARK_ONLY_RE.match(ln["text"].strip()) for ln in lines) and \
                any(_CHECKMARK_HAS_RE.search(ln["text"]) for ln in lines):
            col_indices.append(idx)
    if len(col_indices) < 2:
        return blocks

    # Group checkmark columns that share the same vertical table band.
    used_cols = set()
    groups = []
    for idx in sorted(col_indices, key=lambda i: blocks[i]["x0"]):
        if idx in used_cols:
            continue
        base = blocks[idx]
        grp = [idx]
        used_cols.add(idx)
        for other in sorted(col_indices, key=lambda i: blocks[i]["x0"]):
            if other in used_cols:
                continue
            ob = blocks[other]
            if abs(ob["y0"] - base["y0"]) <= 12.0 and abs(ob["y1"] - base["y1"]) <= 12.0 and \
                    ob["x0"] - blocks[grp[-1]]["x1"] <= 85.0:
                grp.append(other)
                used_cols.add(other)
        if len(grp) >= 2:
            groups.append(grp)
    if not groups:
        return blocks

    consumed = set()
    replacements = []
    for grp in groups:
        cols = [blocks[i] for i in grp]
        data_y0 = min(c["y0"] for c in cols)
        data_y1 = max(c["y1"] for c in cols)
        first_x0 = cols[0]["x0"]
        last_x1 = cols[-1]["x1"]

        # Find row-label block(s) immediately left of the checkmark columns.
        label_indices = [
            i for i, b in enumerate(blocks)
            if i not in grp and i not in consumed
            and b["x1"] <= first_x0 + 6.0 and b["x0"] >= first_x0 - 180.0
            and b["y0"] >= data_y0 - 6.0 and b["y1"] <= data_y1 + 6.0
            and len(b["lines"]) >= 2
        ]
        if not label_indices:
            continue
        stub_x0 = min(blocks[i]["x0"] for i in label_indices)

        # Build aligned data rows by matching y-midpoints across row labels and checkmark columns.
        label_lines = []
        for li in label_indices:
            for ln in blocks[li]["lines"]:
                txt = re.sub(r"([A-Za-z0-9])\s+-\s+([A-Za-z0-9])", r"\1-\2", ln["text"].strip())
                label_lines.append({"ymid": 0.5 * (ln["y0"] + ln["y1"]), "y0": ln["y0"], "y1": ln["y1"],
                                    "x0": ln["x0"], "x1": ln["x1"], "size": ln["size"], "text": txt})
        label_lines.sort(key=lambda r: r["ymid"])
        data_rows = []
        for row in label_lines:
            marks = []
            for col in cols:
                best = min(col["lines"], key=lambda cl: abs(0.5 * (cl["y0"] + cl["y1"]) - row["ymid"]))
                if abs(0.5 * (best["y0"] + best["y1"]) - row["ymid"]) <= 6.0:
                    marks.append(best["text"].strip())
            if len(marks) < len(cols) - 1:
                continue
            row_text = (row["text"] + " " + " ".join(marks)).strip()
            data_rows.append({"text": row_text, "x0": stub_x0, "y0": row["y0"], "x1": last_x1,
                              "y1": row["y1"], "size": row["size"] or 8.0, "bold": False,
                              "math": 0.0, "rotated": False})
        if len(data_rows) < 2:
            continue

        # Collect upright stub header (e.g. "Method") and 45-degree rotated header chunks above the grid.
        header_indices = []
        stub_headers = []
        col_buckets = {ci: [] for ci in range(len(cols))}
        y_base = data_y0 - 8.0
        col_anchors = [c["x0"] - 10.0 for c in cols]
        for i, b in enumerate(blocks):
            if i in grp or i in label_indices or i in consumed:
                continue
            if b["y1"] > data_y0 + 3.0 or b["y0"] < data_y0 - 82.0:
                continue
            if b["x0"] < stub_x0 - 8.0 or b["x0"] > last_x1 + 35.0:
                continue
            btxt = " ".join(ln["text"].strip() for ln in b["lines"])
            if len(btxt) > 40 or (ends_sentence(btxt) and len(words(btxt)) >= 5):
                continue
            if b["x1"] <= first_x0 - 2.0 and b["y1"] >= data_y0 - 22.0:
                stub_headers.append(btxt)
                header_indices.append(i)
                continue
            if b["x0"] >= first_x0 - 18.0:
                # Project block bottom-left to find nearest checkmark column anchor.
                bx_proj = b["x0"] - 0.65 * max(0.0, y_base - b["y1"])
                best_ci = min(range(len(cols)), key=lambda ci: abs(col_anchors[ci] - bx_proj))
                if abs(col_anchors[best_ci] - bx_proj) <= 18.0:
                    for ln in b["lines"]:
                        col_buckets[best_ci].append({"text": ln["text"], "x0": ln["x0"], "y0": ln["y0"],
                                                     "x1": ln["x1"], "y1": ln["y1"]})
                    header_indices.append(i)

        header_cells = []
        if stub_headers:
            header_cells.append(squeeze(" ".join(stub_headers)))
        col_headers = [_join_rotated_header_chunks(col_buckets[ci]) for ci in range(len(cols))]
        if sum(1 for h in col_headers if h) >= max(2, len(cols) - 1):
            header_cells.extend(h or "?" for h in col_headers)
            hdr_y0 = min([blocks[i]["y0"] for i in header_indices] or [data_y0 - 20.0])
            header_line = {"text": " | ".join(header_cells), "x0": stub_x0, "y0": hdr_y0,
                           "x1": last_x1, "y1": data_y0 - 2.0, "size": data_rows[0]["size"],
                           "bold": False, "math": 0.0, "rotated": False}
            all_lines = [header_line] + data_rows
        else:
            all_lines = data_rows

        all_used = set(grp) | set(label_indices) | set(header_indices)
        consumed.update(all_used)
        bx0 = min(blocks[i]["x0"] for i in all_used)
        by0 = min(blocks[i]["y0"] for i in all_used)
        bx1 = max(blocks[i]["x1"] for i in all_used)
        by1 = max(blocks[i]["y1"] for i in all_used)
        replacements.append({"page": cols[0]["page"], "x0": bx0, "y0": by0, "x1": bx1, "y1": by1,
                             "lines": all_lines})

    if not replacements:
        return blocks
    result = [b for i, b in enumerate(blocks) if i not in consumed]
    result.extend(replacements)
    return result


def _repair_small_caps(content):
    """Collapse spurious Poppler inter-CJK spaces and IEEE small-caps splits (e.g. 'I NTRODUCTION')."""
    content = re.sub(
        r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])",
        "", content)
    content = re.sub(
        r"(?<![A-Za-z])([B-HJ-Z])\s+([A-Z]{4,})\b",
        lambda m: m.group(1) + m.group(2), content)
    content = re.sub(
        r"\b([AI])\s+(BSTRACT|CKNOWLEDGMENTS?|PPENDIX|NALYSIS|PPLICATIONS?|NTRODUCTION|MPLEMENTATION)\b",
        lambda m: m.group(1) + m.group(2), content)
    return content


def _pdf_pdftotext_bbox(path, pages, deadline):
    tool = _find_tool("pdftotext")
    if not tool:
        raise ExtractError("pdftotext is not installed")
    data = _run([tool, "-bbox-layout", "-enc", "UTF-8", path, "-"], _timeout(deadline))
    text = data.decode("utf-8", "replace")
    text = re.sub(r"<!DOCTYPE[^>]*>", "", text)
    text = re.sub(r'\sxmlns="[^"]+"', "", text, count=1)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ExtractError("pdftotext output is not valid XML: %s" % exc)
    out_pages = []
    number = 0
    for page in root.iter("page"):
        number += 1
        if pages and number not in pages:
            continue
        width = float(page.get("width") or 0)
        height = float(page.get("height") or 0)
        blocks = []
        for block in page.iter("block"):
            lines = []
            for line in block.iter("line"):
                word_texts = []
                word_heights = []
                raw_words = []
                for w in line.iter("word"):
                    wt = w.text or ""
                    if not wt:
                        continue
                    word_texts.append(wt)
                    wx0 = float(w.get("xMin") or 0)
                    wy0 = float(w.get("yMin") or 0)
                    wx1 = float(w.get("xMax") or 0)
                    wy1 = float(w.get("yMax") or 0)
                    raw_words.append({"text": wt, "x0": wx0, "y0": wy0, "x1": wx1, "y1": wy1})
                    stripped = wt.strip()
                    if re.match(r"^[A-Za-z\u4e00-\u9fff]{2,}$", stripped):
                        wh = wy1 - wy0
                        if wh > 0:
                            word_heights.extend([wh] * len(stripped))
                content = _repair_small_caps(normalize_text(" ".join(word_texts)))
                if not content.strip():
                    continue
                y0 = float(line.get("yMin") or 0)
                y1 = float(line.get("yMax") or 0)
                x0 = float(line.get("xMin") or 0)
                x1 = float(line.get("xMax") or 0)
                # A line much taller than wide is text set sideways, such as a preprint stamp.
                rotated = (y1 - y0) > 2.5 * max(1.0, x1 - x0) and len(content) >= 6
                if rotated:
                    est_size = 0.0
                elif word_heights:
                    word_heights.sort()
                    est_size = round(word_heights[len(word_heights) // 2] * 0.75, 2)
                else:
                    est_size = round((y1 - y0) * 0.75, 2)
                lines.append({"text": content, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                              "size": est_size, "bold": False,
                              "math": 0.0, "rotated": rotated, "_words": raw_words})
            if lines:
                blocks.append({"page": number, "x0": float(block.get("xMin") or 0),
                               "y0": float(block.get("yMin") or 0), "x1": float(block.get("xMax") or 0),
                               "y1": float(block.get("yMax") or 0), "lines": lines})
        blocks = _reconstruct_pdftotext_checkmark_tables(blocks)
        for blk in blocks:
            for ln in blk["lines"]:
                ln.pop("_words", None)
        blocks = _merge_same_row_blocks(blocks, width)
        chars = sum(len(line["text"]) for block in blocks for line in block["lines"])
        out_pages.append({"number": number, "width": width, "height": height, "chars": chars,
                          "image_ratio": 0.0, "blocks": blocks})
    _order_document_pages(out_pages)
    return {"method": "pdftotext-bbox", "layout": True, "estimated_size": True, "page_count": number,
            "pages": out_pages, "warnings": ["font sizes are estimated from line heights"], "meta": {}}


# --- PDF: plain text extractors ------------------------------------------------------------------

_STAMP_RE = re.compile(r"arXiv:\d{4}\.\d{4,5}(?:v\d+)?\s*\[[\w.\-]+\]\s*\d{1,2}\s+[A-Z][a-z]{2}\s+\d{4}")


def plain_page_to_blocks(text, number):
    """Turn the plain text of one page into blocks without geometry."""
    # Without geometry the sideways preprint stamp lands in the middle of the running text.
    text = _STAMP_RE.sub(" ", text)
    lines = [normalize_text(line).rstrip() for line in text.replace("\r", "").split("\n")]
    blocks = []
    current = []

    def flush():
        if current:
            blocks.append({"page": number, "x0": None, "y0": None, "x1": None, "y1": None,
                           "lines": [{"text": t, "x0": None, "y0": None, "x1": None, "y1": None,
                                      "size": 0.0, "bold": False, "math": 0.0, "rotated": False}
                                     for t in current]})
            del current[:]

    filled = [line for line in lines if line.strip()]
    has_blank = any(not line.strip() for line in lines[1:-1]) if len(lines) > 2 else False
    lengths = sorted(len(line) for line in filled)
    median = lengths[len(lengths) // 2] if lengths else 0
    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if current and not has_blank:
            previous = current[-1]
            short_previous = len(previous) < 0.75 * median
            starts_new = bool(re.match(r"(\d{1,2}(\.\d{1,2}){0,3}\.?\s+[A-Z]|[\u2022\-\u2013*]\s|"
                                       r"(Fig(ure)?\.?|Table|Scheme)\s*S?\d)", stripped))
            if (ends_sentence(previous) and (short_previous or starts_new)) or \
                    (len(previous) < 0.5 * median and not ends_sentence(previous) and previous[:1].isupper()
                     and len(previous.split()) <= 10):
                flush()
        current.append(stripped)
    flush()
    return blocks


def _plain_ir(method, page_texts, page_count, warnings=None):
    out_pages = []
    for number, text in page_texts:
        blocks = plain_page_to_blocks(text, number)
        out_pages.append({"number": number, "width": 0.0, "height": 0.0,
                          "chars": sum(len(l["text"]) for b in blocks for l in b["lines"]),
                          "image_ratio": 0.0, "blocks": blocks})
    notes = ["no geometry: reading order and headings rely on the text alone"]
    return {"method": method, "layout": True, "geometry": False, "page_count": page_count,
            "pages": out_pages, "warnings": notes + list(warnings or []), "meta": {}}


def _pdf_pdfplumber(path, pages, deadline):
    try:
        import pdfplumber
    except Exception as exc:  # noqa: BLE001
        raise ExtractError("pdfplumber not importable: %s" % exc)
    texts = []
    warnings = []
    try:
        with pdfplumber.open(path) as pdf:
            count = len(pdf.pages)
            for index, page in enumerate(pdf.pages):
                number = index + 1
                if pages and number not in pages:
                    continue
                if not _time_left(deadline):
                    warnings.append("time limit reached after page %d of %d" % (number - 1, count))
                    break
                texts.append((number, page.extract_text() or ""))
    except Exception as exc:  # noqa: BLE001
        raise ExtractError("pdfplumber failed: %s" % exc)
    return _plain_ir("pdfplumber", texts, count, warnings)


def _pdf_pypdf(path, pages, deadline):
    reader_cls = None
    for module in ("pypdf", "PyPDF2"):
        try:
            reader_cls = __import__(module).PdfReader
            break
        except Exception:  # noqa: BLE001
            continue
    if reader_cls is None:
        raise ExtractError("pypdf not importable")
    texts = []
    warnings = []
    try:
        reader = reader_cls(path)
        count = len(reader.pages)
        for index in range(count):
            number = index + 1
            if pages and number not in pages:
                continue
            if not _time_left(deadline):
                warnings.append("time limit reached after page %d of %d" % (number - 1, count))
                break
            texts.append((number, reader.pages[index].extract_text() or ""))
    except Exception as exc:  # noqa: BLE001
        raise ExtractError("pypdf failed: %s" % exc)
    return _plain_ir("pypdf", texts, count, warnings)


def _pdf_pdftotext_plain(path, pages, deadline):
    tool = _find_tool("pdftotext")
    if not tool:
        raise ExtractError("pdftotext is not installed")
    data = _run([tool, "-enc", "UTF-8", path, "-"], _timeout(deadline))
    parts = data.decode("utf-8", "replace").split("\f")
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    texts = [(i + 1, part) for i, part in enumerate(parts) if not pages or (i + 1) in pages]
    return _plain_ir("pdftotext", texts, len(parts))


def _pdf_mutool(path, pages, deadline):
    tool = _find_tool("mutool")
    if not tool:
        raise ExtractError("mutool is not installed")
    data = _run([tool, "draw", "-F", "txt", "-o", "-", path], _timeout(deadline))
    parts = data.decode("utf-8", "replace").split("\f")
    texts = [(i + 1, part) for i, part in enumerate(parts) if part.strip() and (not pages or (i + 1) in pages)]
    return _plain_ir("mutool", texts, len(parts))


# Best first. PyMuPDF and `pdftotext -bbox-layout` give geometry, so columns, headings and floats can
# be told apart. The others give plain text in the order the tool chooses; pdfplumber comes last
# because its plain text mixes the columns of a two-column page.
PDF_CHAIN = (
    ("pymupdf", _pdf_fitz),
    ("pdftotext-bbox", _pdf_pdftotext_bbox),
    ("pdftotext", _pdf_pdftotext_plain),
    ("pypdf", _pdf_pypdf),
    ("mutool", _pdf_mutool),
    ("pdfplumber", _pdf_pdfplumber),
)


# --- reading order -------------------------------------------------------------------------------

def _is_margin_rotated(block, width):
    """True for a sideways stamp in the left or right page margin (e.g. arXiv preprint ID), not table headers."""
    if not all(l.get("rotated") for l in block.get("lines", [])):
        return False
    return bool(width and (block["x1"] < 0.09 * width or block["x0"] > 0.91 * width))


def _column_split_info(blocks, width, doc_two_col=False):
    """Detect whether body blocks on a page form two columns. Returns (two_columns, middle, is_wide)."""
    upright = [b for b in blocks if not _is_margin_rotated(b, width)]
    if len(upright) < 2:
        return False, (width or 600.0) / 2.0, lambda b: False
    left_edge = min(b["x0"] for b in upright)
    right_edge = max(b["x1"] for b in upright)
    content = max(1.0, right_edge - left_edge)
    middle = (left_edge + right_edge) / 2.0
    slack = 0.03 * content

    def weight(block):
        return sum(len(line["text"]) for line in block["lines"])

    def is_wide(block):
        return (block["x1"] - block["x0"]) > 0.62 * content or \
            (block["x0"] < middle - slack and block["x1"] > middle + slack and
             (block["x1"] - block["x0"]) > 0.45 * content)

    narrow = [b for b in upright if not is_wide(b)]
    left = [b for b in narrow if b["x1"] <= middle + slack]
    right = [b for b in narrow if b["x0"] >= middle - slack]
    left_weight = sum(weight(b) for b in left)
    right_weight = sum(weight(b) for b in right)
    left_lines = sum(len(b["lines"]) for b in left)
    right_lines = sum(len(b["lines"]) for b in right)
    clean_gutter = bool(left and right and max(b["x1"] for b in left) <= min(b["x0"] for b in right) + slack)
    strong = (len(left) >= 1 and len(right) >= 1 and
              ((len(left) >= 2 and len(right) >= 2) or (min(left_lines, right_lines) >= 4 and clean_gutter)) and
              min(left_weight, right_weight) >= 0.18 * max(left_weight, right_weight) and
              (len(left) + len(right)) >= 0.7 * len(narrow))
    sparse_prior = bool(doc_two_col and left and right and clean_gutter and
                        (len(left) + len(right)) >= 0.7 * len(narrow))
    return (strong or sparse_prior), middle, is_wide


def _order_document_pages(pages):
    """Order blocks on every page, sharing a document-level two-column prior for sparse tail pages."""
    votes = 0
    for page in pages:
        two_col, _, _ = _column_split_info(page["blocks"], page.get("width") or 0.0, doc_two_col=False)
        if two_col:
            votes += 1
    doc_two_col = votes >= max(2, len(pages) // 3)
    for page in pages:
        page["blocks"] = order_blocks(page["blocks"], page.get("width") or 0.0,
                                      page.get("height") or 0.0, doc_two_col=doc_two_col)


def _merge_rotated_header_row(col_blocks):
    """Order rotated table column headers (e.g. 45/90-deg headers sharing a bottom baseline) left-to-right by x0."""
    if len(col_blocks) < 2:
        return col_blocks
    rot_idxs = [
        i for i, b in enumerate(col_blocks)
        if len(b.get("lines") or ()) == 1 and b["lines"][0].get("rotated") and len(b["lines"][0]["text"]) <= 45
    ]
    if len(rot_idxs) < 2:
        return col_blocks
    used = set()
    merged_groups = []
    for idx in rot_idxs:
        if idx in used:
            continue
        base_y1 = col_blocks[idx]["y1"]
        cluster = [j for j in rot_idxs if j not in used and abs(col_blocks[j]["y1"] - base_y1) <= 6.5]
        if len(cluster) < 2:
            continue
        min_rx0 = min(col_blocks[j]["x0"] for j in cluster)
        # Include a short upright row-stub header (e.g. 'Method') sitting immediately to the left on the same baseline.
        for j, blk in enumerate(col_blocks):
            if j in used or j in cluster:
                continue
            if len(blk.get("lines") or ()) == 1 and not blk["lines"][0].get("rotated") and \
                    len(blk["lines"][0]["text"]) <= 28 and abs(blk["y1"] - base_y1) <= 6.5 and \
                    blk["x1"] <= min_rx0 + 6.0 and min_rx0 - blk["x1"] <= 90.0:
                cluster.append(j)
        cluster_blocks = sorted((col_blocks[j] for j in cluster), key=lambda b: b["x0"])
        header_text = " | ".join(squeeze(b["lines"][0]["text"]) for b in cluster_blocks if b["lines"][0]["text"].strip())
        first_line = dict(cluster_blocks[0]["lines"][0])
        first_line.update({
            "text": header_text,
            "x0": min(b["x0"] for b in cluster_blocks),
            "y0": min(b["y0"] for b in cluster_blocks),
            "x1": max(b["x1"] for b in cluster_blocks),
            "y1": max(b["y1"] for b in cluster_blocks),
            "rotated": False,
        })
        new_blk = {
            "page": cluster_blocks[0]["page"],
            "x0": first_line["x0"], "y0": first_line["y0"],
            "x1": first_line["x1"], "y1": first_line["y1"],
            "lines": [first_line],
        }
        used.update(cluster)
        merged_groups.append(new_blk)
    if not merged_groups:
        return col_blocks
    rest = [b for i, b in enumerate(col_blocks) if i not in used]
    return sorted(rest + merged_groups, key=lambda b: (b["y0"], b["x0"]))


def order_blocks(blocks, width, height, doc_two_col=False):
    """Order the text blocks of one page: full-width blocks by height, columns left before right."""
    blocks = [b for b in blocks if b.get("x0") is not None]
    if len(blocks) < 2:
        return blocks
    rotated = [b for b in blocks if _is_margin_rotated(b, width)]
    upright = [b for b in blocks if not _is_margin_rotated(b, width)]
    two_columns, middle, is_wide = _column_split_info(upright, width, doc_two_col=doc_two_col)
    if not two_columns:
        return _merge_rotated_header_row(sorted(upright, key=lambda b: (round(b["y0"] / 3.0), b["x0"]))) + rotated
    ordered = []
    band = []

    def flush():
        band_left = _merge_rotated_header_row(
            sorted((b for b in band if (b["x0"] + b["x1"]) / 2.0 < middle), key=lambda b: b["y0"]))
        band_right = _merge_rotated_header_row(
            sorted((b for b in band if (b["x0"] + b["x1"]) / 2.0 >= middle), key=lambda b: b["y0"]))
        ordered.extend(band_left)
        ordered.extend(band_right)
        del band[:]

    for block in sorted(upright, key=lambda b: (b["y0"], b["x0"])):
        if is_wide(block):
            # A wide block ends the band only when the band lies above it.
            if band and max(b["y1"] for b in band) > block["y0"] + 2:
                above = [b for b in band if b["y1"] <= block["y0"] + 2]
                below = [b for b in band if b["y1"] > block["y0"] + 2]
                del band[:]
                band.extend(above)
                flush()
                ordered.append(block)
                band.extend(below)
            else:
                flush()
                ordered.append(block)
        else:
            band.append(block)
    flush()
    ordered.extend(rotated)
    return ordered


# --- OCR -----------------------------------------------------------------------------------------

def ocr_available():
    """Return a description of the OCR route that can run here, or None."""
    renderer = None
    try:
        import fitz  # noqa: F401
        renderer = "pymupdf"
    except Exception:  # noqa: BLE001
        if _find_tool("pdftoppm"):
            renderer = "pdftoppm"
        elif _find_tool("mutool"):
            renderer = "mutool"
    engine = None
    if _find_tool("tesseract"):
        engine = "tesseract"
    else:
        try:
            import pytesseract  # noqa: F401
            engine = "pytesseract"
        except Exception:  # noqa: BLE001
            engine = None
    if not engine:
        return None
    return {"renderer": renderer, "engine": engine}


def _tesseract_langs():
    tool = _find_tool("tesseract") or "tesseract"
    try:
        out = subprocess.run([tool, "--list-langs"], capture_output=True, timeout=10)
    except Exception:  # noqa: BLE001
        return []
    text = (out.stdout + out.stderr).decode("utf-8", "replace")
    return [line.strip() for line in text.splitlines()[1:] if line.strip()]


def _ocr_image(image_path, lang, work_dir=None):
    """Recognize the text of one image with tesseract.

    tesseract is started inside the folder of the image and given the bare file name. On Windows it
    cannot open a path with characters outside the console code page, such as a Chinese folder name,
    and a relative ASCII name always works. An image whose own name is not ASCII is copied first.
    """
    folder, name = os.path.split(os.path.abspath(image_path))
    copied = None
    try:
        name.encode("ascii")
    except UnicodeEncodeError:
        copied = os.path.join(work_dir or folder, "ocr_input" + os.path.splitext(name)[1].lower())
        shutil.copyfile(image_path, copied)
        folder, name = os.path.split(copied)
    try:
        tool = _find_tool("tesseract") or "tesseract"
        out = subprocess.run([tool, name, "stdout", "-l", lang, "--psm", "3"],
                             capture_output=True, timeout=55, cwd=folder)
        if out.returncode == 0:
            return out.stdout.decode("utf-8", "replace")
        raise ExtractError("tesseract exited %d: %s" % (
            out.returncode, " ".join(out.stderr.decode("utf-8", "replace").split())[:200]))
    except FileNotFoundError:
        pass
    except subprocess.TimeoutExpired:
        raise ExtractError("tesseract timed out on %s" % os.path.basename(image_path))
    finally:
        if copied and os.path.exists(copied):
            try:
                os.remove(copied)
            except OSError:
                pass
    try:
        import pytesseract
        from PIL import Image
        return pytesseract.image_to_string(Image.open(image_path), lang=lang)
    except Exception as exc:  # noqa: BLE001
        raise ExtractError("no usable OCR engine: %s" % exc)


def ocr_document(path, pages, deadline, cache_dir, kind="pdf"):
    """OCR a scanned PDF or an image. Results are cached per page so repeated calls continue."""
    route = ocr_available()
    if not route:
        raise ExtractError("no OCR engine (tesseract) is installed")
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = os.path.join(cache_dir, "ocr_cache.json")
    cache = {}
    if os.path.exists(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as handle:
                cache = json.load(handle)
        except (OSError, ValueError):
            cache = {}
    key = "%s:%d" % (os.path.abspath(path), int(os.path.getmtime(path)))
    done = cache.get(key, {})
    langs = _tesseract_langs()
    lang = "eng+chi_sim" if "chi_sim" in langs else "eng"
    warnings = ["text comes from OCR (%s, language %s) and may contain recognition errors"
                % (route["engine"], lang)]
    page_count = 1
    todo = []
    if kind == "image":
        todo = [(1, path)]
    else:
        try:
            import fitz
            doc = fitz.open(path)
            page_count = doc.page_count
            for index in range(page_count):
                number = index + 1
                if pages and number not in pages:
                    continue
                todo.append((number, None))
        except Exception:  # noqa: BLE001
            doc = None
            pdftoppm_tool = _find_tool("pdftoppm")
            if not pdftoppm_tool:
                raise ExtractError("no renderer for OCR: PyMuPDF and pdftoppm are both missing")
            pdfinfo_tool = _find_tool("pdfinfo")
            info = subprocess.run([pdfinfo_tool, path], capture_output=True, timeout=20) \
                if pdfinfo_tool else None
            match = re.search(rb"Pages:\s+(\d+)", info.stdout) if info else None
            page_count = int(match.group(1)) if match else 1
            todo = [(n, None) for n in range(1, page_count + 1) if not pages or n in pages]
    pending = []
    failed = []
    for number, image in todo:
        if str(number) in done:
            continue
        if not _time_left(deadline):
            pending.append(number)
            continue
        image_path = image
        try:
            if image_path is None:
                image_path = os.path.join(cache_dir, "ocr_page_%04d.png" % number)
                if doc is not None:
                    pix = doc[number - 1].get_pixmap(dpi=200)
                    pix.save(image_path)
                else:
                    prefix = os.path.join(cache_dir, "ocr_page_%04d" % number)
                    _run([_find_tool("pdftoppm") or "pdftoppm", "-r", "200", "-png", "-f", str(number), "-l", str(number),
                          "-singlefile", path, prefix], _timeout(deadline, 40))
                    image_path = prefix + ".png"
            done[str(number)] = _ocr_image(image_path, lang, cache_dir)
        except ExtractError as exc:
            # A page that failed is not cached, so that the next call tries it again.
            warnings.append("OCR failed on page %d: %s" % (number, exc))
            failed.append(number)
        finally:
            if image is None and image_path and os.path.exists(image_path):
                try:
                    os.remove(image_path)
                except OSError:
                    pass
        cache[key] = done
        with open(cache_path, "w", encoding="utf-8") as handle:
            json.dump(cache, handle, ensure_ascii=False)
    texts = [(number, done.get(str(number), "")) for number, _ in todo if str(number) in done]
    if not any(text.strip() for _, text in texts) and not pending:
        reason = warnings[1] if len(warnings) > 1 else "the engine returned no text"
        raise ExtractError("OCR recognized no text on %d page(s): %s" % (len(todo), reason))
    ir = _plain_ir("ocr-" + route["engine"], texts, page_count, warnings)
    ir["ocr"] = True
    ir["ocr_pending_pages"] = pending
    ir["ocr_failed_pages"] = failed
    if pending:
        ir["warnings"].append("OCR stopped at the time limit; pages still to do: %s. Run prepare again."
                              % _compact_numbers(pending))
    return ir


def _compact_numbers(numbers):
    numbers = sorted(set(numbers))
    out = []
    start = prev = None
    for n in numbers:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(str(start) if start == prev else "%d-%d" % (start, prev))
            start = prev = n
    if start is not None:
        out.append(str(start) if start == prev else "%d-%d" % (start, prev))
    return ",".join(out)


# --- logical sources -----------------------------------------------------------------------------

def _block(text, kind_hint=None, level=None, page=None, source_ref=None):
    return {"text": text, "kind_hint": kind_hint, "level": level, "page": page, "source_ref": source_ref}


_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_MD_LIST_RE = re.compile(r"^\s*([-*+\u2022]|\d{1,3}[.)])\s+")
_MD_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_MD_TABLE_RE = re.compile(r"^\s*\|.*\|\s*$")
_MD_IMAGE_RE = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")


def _is_md_pipe_row(line):
    """True for a bordered (| a | b |) or borderless (a | b | c) Markdown table row."""
    if _MD_TABLE_RE.match(line):
        return True
    if "|" not in line:
        return False
    stripped = line.strip()
    if stripped.startswith(("#", ">", "```", "~~~")):
        return False
    cells = [c.strip() for c in stripped.split("|")]
    return len(cells) >= 2 and sum(1 for c in cells if c) >= 2
_HARD_HEADING_RE = re.compile(
    r"^(\d{1,2}(\.\d{1,2}){0,3}\.?\s+\S|(abstract|introduction|methods?|results?|discussion|"
    r"conclusions?|references|acknowledge?ments?|keywords?)\s*:?\s*$)", re.I)


def _heading_line(line):
    """True for a line of plain text that reads as a heading: short, no full stop, numbered or named."""
    stripped = line.strip()
    if not stripped or len(stripped) > 100 or ends_sentence(stripped):
        return False
    if _HARD_HEADING_RE.match(stripped):
        return True
    letters = [c for c in stripped if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters) and len(stripped.split()) <= 8


def logical_from_text(text, markdown=True):
    """Blocks from Markdown or plain text. Paragraphs are separated by blank lines."""
    blocks = []
    lines = normalize_text(text.replace("\r\n", "\n").replace("\r", "\n")).split("\n")
    vocab = vocabulary(lines)
    non_empty_lines = [l.strip() for l in lines if l.strip()]
    has_blank = any(not l.strip() for l in lines[1:-1]) if len(lines) > 2 else False
    median_len = sorted(len(l) for l in non_empty_lines)[len(non_empty_lines) // 2] if non_empty_lines else 0
    paragraph = []
    index = 0

    def _join_wrapped(parts):
        return join_lines(parts, vocab)

    def flush():
        if paragraph:
            # In plain text a heading often sits right on top of its paragraph, with no blank line.
            if not markdown and len(paragraph) >= 2 and _heading_line(paragraph[0]):
                blocks.append(_block(paragraph[0].strip(), "heading"))
                del paragraph[0]
            joined = _join_wrapped(paragraph)
            if joined:
                hint = None
                if not markdown and len(paragraph) == 1 and _heading_line(joined):
                    hint = "heading"
                blocks.append(_block(joined, hint))
            del paragraph[:]

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if markdown and _MD_FENCE_RE.match(line):
            flush()
            fence = _MD_FENCE_RE.match(line).group(1)
            body = [line]
            index += 1
            while index < len(lines):
                body.append(lines[index])
                if lines[index].strip().startswith(fence):
                    break
                index += 1
            blocks.append(_block("\n".join(body), "code"))
            index += 1
            continue
        if stripped.startswith("$$") or stripped.startswith("\\["):
            flush()
            closer = "$$" if stripped.startswith("$$") else "\\]"
            body = [stripped]
            if not (stripped.endswith(closer) and len(stripped) > len(closer) + 1):
                index += 1
                while index < len(lines):
                    body.append(lines[index].strip())
                    if lines[index].strip().endswith(closer):
                        break
                    index += 1
            blocks.append(_block("\n".join(body), "formula"))
            index += 1
            continue
        if not stripped:
            flush()
            index += 1
            continue
        if markdown:
            heading = _MD_HEADING_RE.match(line)
            if heading:
                flush()
                blocks.append(_block(heading.group(2), "heading", len(heading.group(1))))
                index += 1
                continue
            if index + 1 < len(lines) and re.match(r"^\s*(=+|-{3,})\s*$", lines[index + 1]) and \
                    not paragraph and len(stripped) <= 120:
                level = 1 if lines[index + 1].strip().startswith("=") else 2
                blocks.append(_block(stripped, "heading", level))
                index += 2
                continue
            if _MD_TABLE_RE.match(line) or (
                _is_md_pipe_row(line) and index + 1 < len(lines) and _is_md_pipe_row(lines[index + 1])
            ):
                flush()
                rows = []
                while index < len(lines) and _is_md_pipe_row(lines[index]):
                    rows.append(lines[index].strip())
                    index += 1
                blocks.append(_block("\n".join(rows), "table"))
                continue
            if _MD_IMAGE_RE.match(line):
                flush()
                blocks.append(_block(stripped, "figure"))
                index += 1
                continue
            if _MD_LIST_RE.match(line):
                flush()
                item = [stripped]
                index += 1
                while index < len(lines) and lines[index].strip() and not _MD_LIST_RE.match(lines[index]) \
                        and lines[index].startswith((" ", "\t")):
                    item.append(lines[index])
                    index += 1
                blocks.append(_block(_join_wrapped(item), "list_item"))
                continue
        elif not has_blank and paragraph:
            prev = paragraph[-1].strip()
            starts_struct = (
                _heading_line(stripped) or
                bool(re.match(r"^(?:Fig(?:ure)?\.?|Table|Scheme|Algorithm|\[?\d{1,3}\]?\.?\s+[A-Z]|[\u2022\-*]\s)",
                              stripped))
            )
            short_prev = median_len > 0 and len(prev) < 0.78 * median_len
            prev_heading = _heading_line(prev) or (len(paragraph) == 1 and len(blocks) == 0 and
                                                   len(prev) <= 120 and not ends_sentence(prev))
            if starts_struct or prev_heading or (ends_sentence(prev) and short_prev):
                flush()
        paragraph.append(line)
        index += 1
    flush()
    return blocks


def _match_brace(text, start):
    """Return the index after the brace group that opens at `start`, or -1."""
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return -1


_TEX_SECTION_RE = re.compile(r"\\(part|chapter|section|subsection|subsubsection|paragraph)\*?\s*(\[[^\]]*\])?\s*\{")
_TEX_MATH_ENVS = ("equation", "align", "gather", "multline", "eqnarray", "displaymath", "flalign", "alignat",
                  "math", "split")
_TEX_LEVEL = {"part": 1, "chapter": 1, "section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}


def logical_from_tex(text):
    """Blocks from LaTeX source. Commands inside paragraphs stay as they are."""
    text = text.replace("\r\n", "\n")
    text = re.sub(r"(?<!\\)%.*", "", text)
    blocks = []
    title = re.search(r"\\title\s*(\[[^\]]*\])?\s*\{", text)
    if title:
        end = _match_brace(text, title.end() - 1)
        if end > 0:
            blocks.append(_block(squeeze(text[title.end():end - 1].replace("\n", " ")), "title"))
    for author in re.finditer(r"\\author\s*(\[[^\]]*\])?\s*\{", text):
        end = _match_brace(text, author.end() - 1)
        if end > 0:
            cleaned = re.sub(r"\\and\b", ", ", text[author.end():end - 1])
            cleaned = squeeze(cleaned.replace("\n", " "))
            if cleaned:
                blocks.append(_block(cleaned, "front_matter"))
    begin = text.find("\\begin{document}")
    if begin >= 0:
        text = text[begin + len("\\begin{document}"):]
    end_doc = text.find("\\end{document}")
    if end_doc >= 0:
        text = text[:end_doc]
    text = re.sub(r"\\maketitle|\\tableofcontents|\\newpage|\\clearpage|\\noindent", "", text)
    position = 0
    token_re = re.compile(
        r"\\begin\{(?P<env>[a-zA-Z*]+)\}|\\\[|\$\$|" + _TEX_SECTION_RE.pattern + r"|\\bibitem\b")
    paragraph_text = []

    def flush_text(chunk):
        for part in re.split(r"\n\s*\n", chunk):
            joined = squeeze(part.replace("\n", " "))
            if joined and not re.fullmatch(r"(\\[a-zA-Z]+(\{[^{}]*\})*\s*)+", joined):
                blocks.append(_block(joined, None))

    while position < len(text):
        match = token_re.search(text, position)
        if not match:
            flush_text(text[position:])
            break
        flush_text(text[position:match.start()])
        token = match.group(0)
        if token.startswith("\\begin"):
            env = match.group("env")
            closer = "\\end{%s}" % env
            end = text.find(closer, match.end())
            if end < 0:
                end = len(text)
            body = text[match.end():end]
            base = env.rstrip("*")
            if base in _TEX_MATH_ENVS:
                blocks.append(_block(text[match.start():end + len(closer)].strip(), "formula"))
            elif base == "abstract":
                blocks.append(_block("Abstract", "heading", 1))
                flush_text(body)
            elif base in ("figure", "table", "wrapfigure", "sidewaystable", "scheme"):
                if base.endswith("table") or "\\begin{tabular" in body:
                    tabular = re.search(r"\\begin\{tabular[x*]?\}.*?\\end\{tabular[x*]?\}", body, re.S)
                    if tabular:
                        blocks.append(_block(tabular.group(0).strip(), "table"))
                for caption in re.finditer(r"\\caption\s*(\[[^\]]*\])?\s*\{", body):
                    stop = _match_brace(body, caption.end() - 1)
                    if stop > 0:
                        label = "Table" if base.endswith("table") else "Figure"
                        blocks.append(_block(squeeze(body[caption.end():stop - 1].replace("\n", " ")),
                                             "caption", source_ref=label))
            elif base in ("itemize", "enumerate", "description"):
                for item in re.split(r"\\item\b", body)[1:]:
                    joined = squeeze(item.replace("\n", " "))
                    if joined:
                        blocks.append(_block(joined, "list_item"))
            elif base == "thebibliography":
                blocks.append(_block("References", "heading", 1))
                for item in re.split(r"\\bibitem\b", body)[1:]:
                    joined = re.sub(r"^\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}\s*", "", item)
                    joined = squeeze(joined.replace("\n", " "))
                    if joined:
                        blocks.append(_block(joined, "reference"))
            elif base in ("verbatim", "lstlisting", "minted", "algorithm", "algorithmic"):
                blocks.append(_block(text[match.start():end + len(closer)].strip(), "code"))
            else:
                flush_text(body)
            position = end + len(closer)
        elif token in ("\\[", "$$"):
            closer = "\\]" if token == "\\[" else "$$"
            end = text.find(closer, match.end())
            if end < 0:
                end = len(text)
            blocks.append(_block(text[match.start():end + len(closer)].strip(), "formula"))
            position = end + len(closer)
        elif token.startswith("\\bibitem"):
            end = text.find("\\bibitem", match.end())
            if end < 0:
                end = len(text)
            joined = re.sub(r"^\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}\s*", "", text[match.end():end])
            joined = squeeze(joined.replace("\n", " "))
            if joined:
                blocks.append(_block(joined, "reference"))
            position = end
        else:
            name = re.match(r"\\([a-z]+)", token).group(1)
            end = _match_brace(text, match.end() - 1)
            if end < 0:
                position = match.end()
                continue
            blocks.append(_block(squeeze(text[match.end():end - 1].replace("\n", " ")), "heading",
                                 _TEX_LEVEL.get(name, 2)))
            position = end
    del paragraph_text[:]
    return blocks


class _HtmlBlocks(html.parser.HTMLParser):
    """Collect the block-level text of an HTML or JATS XML document."""

    BLOCK = {"p", "li", "blockquote", "pre", "dd", "dt", "figcaption", "caption", "tr", "abstract-p"}
    HEADING = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6, "article-title": 0}
    SKIP = {"script", "style", "nav", "noscript", "svg", "form", "button", "select", "iframe", "head",
            "object-id", "journal-meta", "contrib-group", "aff", "permissions", "history", "pub-date"}
    REFERENCE = {"ref", "mixed-citation", "element-citation", "citation"}

    def __init__(self):
        html.parser.HTMLParser.__init__(self, convert_charrefs=True)
        self.blocks = []
        self.stack = []
        self.buffer = []
        self.skip_depth = 0
        self.kind = None
        self.level = None
        self.sup = 0
        self.in_sec_title = False
        self.cells = []

    def _open(self, kind, level=None):
        self._close()
        self.kind = kind
        self.level = level
        self.buffer = []

    def _close(self):
        text = squeeze(normalize_text("".join(self.buffer)).replace("\n", " "))
        if text and self.kind:
            self.blocks.append(_block(text, self.kind if self.kind != "paragraph" else None, self.level))
        self.buffer = []
        self.kind = None
        self.level = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        self.stack.append(tag)
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.HEADING:
            self._open("title" if self.HEADING[tag] == 0 else "heading", self.HEADING[tag] or None)
        elif tag == "title" and "sec" in self.stack[:-1]:
            self._open("heading", min(4, self.stack.count("sec")))
        elif tag == "title" and "abstract" in self.stack[:-1]:
            self._open("heading", 1)
        elif tag == "title" and "head" not in self.stack:
            self._open("heading", 1)
        elif tag in self.REFERENCE:
            if self.kind != "reference":
                self._open("reference")
        elif tag in ("figcaption", "caption"):
            self._open("caption")
        elif tag == "tr":
            self._open("table")
            self.cells = []
        elif tag in ("td", "th"):
            if self.buffer and self.kind == "table":
                self.buffer.append(" | ")
        elif tag == "li":
            self._open("list_item")
        elif tag in ("p", "blockquote", "dd", "dt", "pre"):
            if self.kind not in ("caption", "reference", "list_item", "table"):
                self._open("paragraph")
        elif tag == "sup":
            self.sup += 1
        elif tag == "br":
            self.buffer.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass
        if tag in self.SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag == "sup":
            self.sup = max(0, self.sup - 1)
        elif tag in self.HEADING or tag == "title" or tag in ("p", "li", "blockquote", "dd", "dt", "pre",
                                                             "figcaption", "caption", "tr") \
                or tag in self.REFERENCE:
            if tag == "p" and self.kind in ("caption", "reference", "list_item"):
                self.buffer.append(" ")
                return
            if tag in ("mixed-citation", "element-citation", "citation") and "ref" in self.stack:
                return
            self._close()

    def handle_data(self, data):
        if self.skip_depth or not data:
            return
        if self.kind is None:
            if not data.strip():
                return
            self._open("paragraph")
        if self.sup and SUPER_CORE_RE.match(data.strip() or "x"):
            data = to_superscript(data.strip())
        self.buffer.append(data)

    def close(self):
        html.parser.HTMLParser.close(self)
        self._close()


def logical_from_html(text):
    parser = _HtmlBlocks()
    parser.feed(text)
    parser.close()
    merged = []
    for block in parser.blocks:
        # Rows of one table arrive one by one; put them back together.
        if block["kind_hint"] == "table" and merged and merged[-1]["kind_hint"] == "table":
            merged[-1]["text"] += "\n" + block["text"]
        else:
            merged.append(block)
    return merged


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_paragraph(node):
    parts = []
    for run in node.iter(_W + "r"):
        props = run.find(_W + "rPr")
        superscript = False
        if props is not None:
            align = props.find(_W + "vertAlign")
            superscript = align is not None and align.get(_W + "val") == "superscript"
        piece = []
        for child in run:
            if child.tag == _W + "t":
                piece.append(child.text or "")
            elif child.tag == _W + "tab":
                piece.append("\t")
            elif child.tag in (_W + "br", _W + "cr"):
                piece.append(" ")
        text = "".join(piece)
        if superscript and SUPER_CORE_RE.match(text.strip() or "x"):
            text = to_superscript(text.strip())
        parts.append(text)
    return squeeze(normalize_text("".join(parts)))


def logical_from_docx(path):
    try:
        with zipfile.ZipFile(path) as archive:
            data = archive.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ExtractError("not a readable DOCX file: %s" % exc)
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ExtractError("DOCX XML cannot be parsed: %s" % exc)
    body = root.find(_W + "body")
    blocks = []
    if body is None:
        return blocks
    for child in body:
        if child.tag == _W + "p":
            text = _docx_paragraph(child)
            if not text:
                continue
            style = ""
            props = child.find(_W + "pPr")
            if props is not None:
                style_node = props.find(_W + "pStyle")
                if style_node is not None:
                    style = (style_node.get(_W + "val") or "").lower()
                if props.find(_W + "numPr") is not None and not style:
                    style = "listparagraph"
            hint = None
            level = None
            if style.startswith("title"):
                hint = "title"
            elif style.startswith("heading") or re.match(r"^\d$", style):
                hint = "heading"
                digits = re.search(r"(\d)", style)
                level = int(digits.group(1)) if digits else 1
            elif "caption" in style:
                hint = "caption"
            elif "list" in style:
                hint = "list_item"
            blocks.append(_block(text, hint, level))
        elif child.tag == _W + "tbl":
            rows = []
            for row in child.iter(_W + "tr"):
                cells = []
                for cell in row.iter(_W + "tc"):
                    cells.append(" ".join(filter(None, (_docx_paragraph(p) for p in cell.iter(_W + "p")))))
                rows.append(" | ".join(cells))
            if rows:
                blocks.append(_block("\n".join(rows), "table"))
    return blocks


_TEXT_KEYS = ("text", "content", "source", "source_text", "paragraph", "para", "sentence", "line",
              "en", "src", "original", "body", "value", "caption")
_ID_KEYS = ("id", "pid", "para_id", "paragraph_id", "segment_id", "index", "no", "idx")
_KIND_KEYS = ("kind", "type", "role", "tag", "category")
_VALID_JSON_HINTS = ("heading", "title", "caption", "formula", "table", "reference", "list_item", "footnote",
                     "front_matter")


def _json_str_blocks(value, hint, ref):
    out = []
    if isinstance(value, str):
        cleaned = squeeze(normalize_text(value))
        if cleaned:
            out.append(_block(cleaned, hint, source_ref=ref))
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            item_ref = "%s[%d]" % (ref, idx)
            if isinstance(item, str):
                cleaned = squeeze(normalize_text(item))
                if cleaned:
                    out.append(_block(cleaned, hint, source_ref=item_ref))
            elif isinstance(item, dict):
                sub = logical_from_json_value(item, item_ref)
                for b in sub:
                    if hint and not b.get("kind_hint"):
                        b["kind_hint"] = hint
                out.extend(sub)
    elif isinstance(value, dict):
        sub = logical_from_json_value(value, ref)
        for b in sub:
            if hint and not b.get("kind_hint"):
                b["kind_hint"] = hint
        out.extend(sub)
    return out


def logical_from_json_value(value, path="$"):
    """Blocks from JSON material: a list of paragraphs, or a structured paper object."""
    blocks = []
    if isinstance(value, str):
        if len(value) >= 40:
            for block in logical_from_text(value, markdown=True):
                block["source_ref"] = path
                blocks.append(block)
        return blocks
    if isinstance(value, list):
        for index, item in enumerate(value):
            ref = "%s[%d]" % (path, index)
            if isinstance(item, str):
                if item.strip():
                    blocks.append(_block(squeeze(normalize_text(item)), None, source_ref=ref))
            elif isinstance(item, dict):
                text_key = next((k for k in _TEXT_KEYS if isinstance(item.get(k), str) and item[k].strip()), None)
                if text_key and not any(k in item and isinstance(item[k], (list, dict))
                                        for k in ("paragraphs", "sections", "equations", "items", "rows")):
                    ident = next((str(item[k]) for k in _ID_KEYS if k in item and item[k] not in (None, "")), None)
                    kind = next((str(item[k]).lower() for k in _KIND_KEYS if isinstance(item.get(k), str)), None)
                    hint = kind if kind in _VALID_JSON_HINTS else None
                    page = item.get("page") if isinstance(item.get("page"), int) else None
                    blocks.append(_block(squeeze(normalize_text(item[text_key])), hint, page=page,
                                         source_ref=ident or ref))
                else:
                    blocks.extend(logical_from_json_value(item, ref))
            elif isinstance(item, list):
                blocks.extend(logical_from_json_value(item, ref))
        return blocks
    if isinstance(value, dict):
        # Structured paper or section object: emit every recognised part in natural reading order
        # instead of stopping after the first key (which previously dropped abstract, headings, tables, refs).
        structured_keys = (
            ("title", "title"),
            ("authors", "front_matter"),
            ("author", "front_matter"),
            ("heading", "heading"),
            ("section_title", "heading"),
            ("abstract", None),
            ("sections", None),
            ("chapters", None),
            ("parts", None),
            ("paragraphs", None),
            ("segments", None),
            ("pages", None),
            ("blocks", None),
            ("items", "list_item"),
            ("list_items", "list_item"),
            ("equations", "formula"),
            ("formulas", "formula"),
            ("tables", "table"),
            ("figures", "caption"),
            ("captions", "caption"),
            ("references", "reference"),
            ("bibliography", "reference"),
            ("content", None),
            ("body", None),
            ("text", None),
            ("source_text", None),
            ("document", None),
            ("material", None),
        )
        matched_any = False
        for key, hint in structured_keys:
            if key not in value or value[key] in (None, "", [], {}):
                continue
            item = value[key]
            ref = "%s.%s" % (path, key)
            if key == "abstract":
                matched_any = True
                blocks.append(_block("Abstract", "heading", level=1, source_ref=ref))
                blocks.extend(_json_str_blocks(item, None, ref))
            elif key in ("authors", "author") and isinstance(item, list) and all(isinstance(x, str) for x in item):
                matched_any = True
                joined = ", ".join(x.strip() for x in item if x.strip())
                if joined:
                    blocks.append(_block(joined, "front_matter", source_ref=ref))
            elif key in ("tables", "figures") and isinstance(item, list):
                matched_any = True
                for idx, entry in enumerate(item):
                    eref = "%s[%d]" % (ref, idx)
                    if isinstance(entry, dict):
                        cap = entry.get("caption") or entry.get("title")
                        if isinstance(cap, str) and cap.strip():
                            blocks.append(_block(squeeze(normalize_text(cap)), "caption", source_ref=eref))
                        rows = entry.get("rows") or entry.get("data")
                        if isinstance(rows, list) and rows:
                            lines = [" | ".join(str(c) for c in r) if isinstance(r, list) else str(r) for r in rows]
                            blocks.append(_block("\n".join(lines), "table", source_ref=eref))
                        elif isinstance(entry.get("text"), str) and entry["text"].strip():
                            blocks.append(_block(squeeze(normalize_text(entry["text"])), hint, source_ref=eref))
                    elif isinstance(entry, str) and entry.strip():
                        blocks.append(_block(squeeze(normalize_text(entry)), hint, source_ref=eref))
            elif key in ("references", "bibliography") and isinstance(item, list):
                matched_any = True
                blocks.append(_block("References", "heading", level=1, source_ref=ref))
                blocks.extend(_json_str_blocks(item, "reference", ref))
            elif isinstance(item, (list, dict)):
                found = _json_str_blocks(item, hint, ref) if hint else logical_from_json_value(item, ref)
                if found:
                    matched_any = True
                    blocks.extend(found)
            elif isinstance(item, str) and item.strip():
                matched_any = True
                if hint:
                    blocks.append(_block(squeeze(normalize_text(item)), hint, source_ref=ref))
                elif len(item) >= 40:
                    blocks.extend(logical_from_json_value(item, ref))
                else:
                    blocks.append(_block(squeeze(normalize_text(item)), None, source_ref=ref))
        if matched_any:
            return blocks
        for key, item in value.items():
            if isinstance(item, (list, dict)) or (isinstance(item, str) and len(item) >= 200):
                blocks.extend(logical_from_json_value(item, "%s.%s" % (path, key)))
    return blocks


# --- entry point ---------------------------------------------------------------------------------

def text_layer_quality(ir):
    """Describe the text layer of a layout IR: characters per page and pages that look scanned."""
    pages = ir.get("pages") or []
    total = sum(page["chars"] for page in pages)
    empty = [page["number"] for page in pages if page["chars"] < 40]
    scanned = [page["number"] for page in pages if page["chars"] < 40 and page.get("image_ratio", 0) > 0.3]
    garbled = 0
    sample = "".join(line["text"] for page in pages[:6] for block in page["blocks"] for line in block["lines"])
    if sample:
        garbled = (sample.count("\ufffd") + len(re.findall(r"\(cid:\d+\)", sample)) * 6) / float(len(sample))
    return {"chars": total, "pages": len(pages), "chars_per_page": round(total / len(pages), 1) if pages else 0,
            "empty_pages": empty, "scanned_pages": scanned, "garbled_ratio": round(garbled, 3)}


def extract_document(path, pages=None, deadline=None, cache_dir=None, allow_ocr=True, force_ocr=False):
    """Extract one material file. Returns an IR. Raises ExtractError when nothing can read it."""
    kind = detect_type(path)
    attempts = []
    if kind == "pdf":
        ir = None
        if not force_ocr:
            for name, func in PDF_CHAIN:
                try:
                    ir = func(path, pages, deadline)
                    attempts.append({"method": name, "ok": True})
                    break
                except ExtractError as exc:
                    attempts.append({"method": name, "ok": False, "error": str(exc)})
                except Exception as exc:  # noqa: BLE001 - a broken optional library must not stop the chain
                    attempts.append({"method": name, "ok": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        quality = text_layer_quality(ir) if ir else {"chars": 0, "pages": 0, "chars_per_page": 0,
                                                     "empty_pages": [], "scanned_pages": [], "garbled_ratio": 0}
        needs_ocr = force_ocr or ir is None or (quality["pages"] > 0 and quality["chars_per_page"] < 80) \
            or quality["garbled_ratio"] > 0.2
        ocr_problem = "OCR is disabled" if needs_ocr and not allow_ocr else ""
        if needs_ocr and allow_ocr:
            try:
                ocr_ir = ocr_document(path, pages, deadline, cache_dir or os.path.dirname(path), "pdf")
                attempts.append({"method": ocr_ir["method"], "ok": True})
                ocr_ir["text_layer"] = quality
                ocr_ir["attempts"] = attempts
                ocr_ir["source_type"] = "pdf"
                return ocr_ir
            except ExtractError as exc:
                ocr_problem = str(exc)
                attempts.append({"method": "ocr", "ok": False, "error": ocr_problem})
        if ir is None:
            raise ExtractError("no PDF extractor worked: " + "; ".join(
                "%s (%s)" % (a["method"], a.get("error", "")) for a in attempts))
        ir["text_layer"] = quality
        ir["attempts"] = attempts
        ir["source_type"] = "pdf"
        if needs_ocr:
            # The text layer is all there is. Say why OCR did not add to it, so that the result can.
            ir["ocr_problem"] = ocr_problem
            ir["warnings"].append("the PDF has little or no text layer and OCR was not possible: " + ocr_problem)
        return ir
    if kind == "image":
        if not allow_ocr:
            raise ExtractError("the material is an image and OCR is disabled")
        ir = ocr_document(path, None, deadline, cache_dir or os.path.dirname(path), "image")
        ir["attempts"] = [{"method": ir["method"], "ok": True}]
        ir["source_type"] = "image"
        ir["text_layer"] = {"chars": 0, "pages": 1, "chars_per_page": 0, "empty_pages": [1],
                            "scanned_pages": [1], "garbled_ratio": 0}
        return ir
    if kind == "docx":
        blocks = logical_from_docx(path)
        method = "docx-xml"
    elif kind == "json":
        text, _ = read_text_file(path)
        try:
            blocks = logical_from_json_value(json.loads(text))
        except ValueError as exc:
            raise ExtractError("the JSON material cannot be parsed: %s" % exc)
        method = "json"
    else:
        text, encoding = read_text_file(path)
        if kind in ("html", "xml"):
            blocks = logical_from_html(text)
            method = kind + "-parser"
        elif kind == "tex":
            blocks = logical_from_tex(text)
            method = "latex-source"
        elif kind == "md":
            blocks = logical_from_text(text, markdown=True)
            method = "markdown"
        else:
            blocks = logical_from_text(text, markdown=False)
            method = "plain-text"
        if encoding not in ("utf-8-sig",):
            attempts.append({"method": "decode", "ok": True, "note": "decoded as " + encoding})
    attempts.append({"method": method, "ok": True})
    return {"method": method, "layout": False, "blocks": blocks, "warnings": [], "attempts": attempts,
            "source_type": kind, "page_count": 0}


def parse_page_spec(spec):
    """Turn '2-4,7' into {2, 3, 4, 7}. Returns None for an empty spec."""
    if not spec:
        return None
    pages = set()
    for part in re.split(r"[,\uff0c;\s]+", str(spec).strip()):
        if not part:
            continue
        match = re.match(r"^(\d+)\s*[-\u2013\u2014~\uff5e]\s*(\d+)$", part)
        if match:
            low, high = int(match.group(1)), int(match.group(2))
            if low > high:
                low, high = high, low
            pages.update(range(low, high + 1))
        elif part.isdigit():
            pages.add(int(part))
        else:
            raise ValueError("cannot read the page range %r" % spec)
    return pages or None


if __name__ == "__main__":  # manual probe: python extract.py FILE
    result = extract_document(sys.argv[1])
    print(json.dumps({k: v for k, v in result.items() if k not in ("pages", "blocks")}, ensure_ascii=False,
                     indent=1, allow_nan=False))


# ===========================================================================
# segment: paragraph reconstruction, classification, and numbering
# ===========================================================================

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
    r"^\s*(?:(?:(\d{1,2}(\.\d{1,2}){0,3}\.?)|([IVX]{1,5}\.)|([A-Z]\.)|(\d{1,2}\)))\s+|"
    r"(?:([\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341]{1,3}\u3001)|"
    r"(\d{1,2}\u3001)|(\uff08[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\d]{1,3}\uff09)|"
    r"(\u7b2c[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\d]{1,3}[\u7ae0\u8282]))\s*)"
    r"(?=[A-Z\u4e00-\u9fff])")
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
    r"germany|france|u\.k\.|india)\b|\u5927\u5b66|\u5b66\u9662|\u7814\u7a76\u6240|\u5b9e\u9a8c\u5ba4|"
    r"\u901a\u8baf\u4f5c\u8005|\u901a\u4fe1\u4f5c\u8005|\u6536\u7a3f\u65e5\u671f|\u57fa\u91d1\u9879\u76ee",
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
            count = len(part["text"])
            stacked = gap < -1.5 and part["y0"] > first["y0"] + 2.0
            frac = stacked and re.search(r"([=+\u2212\u2190\s])([\u00b9\u00b2\u00b3\u2074-\u2079])$", first["text"])
            den = frac and re.match(r"^(\d)(.*)", part["text"])
            if frac and den:
                num = SUPERSCRIPT_REVERSE.get(frac.group(2), frac.group(2))
                first["text"] = squeeze(first["text"][:-1] + num + "/" + den.group(1) + den.group(2))
            elif stacked and re.search(r"\([^()]{1,12}$", first["text"]) and re.match(r"^[A-Za-z0-9]", part["text"]):
                # Vertically stacked binomial inside tall parens: "(m−1" over "1" -> "(m−1, 1".
                first["text"] = squeeze(first["text"] + ", " + part["text"])
            else:
                glue = " " if stacked else ("" if gap < 0.12 * max(first.get("size") or 10.0, 1.0) and
                                            not first["text"].endswith(" ") else " ")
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
        width = page.get("width") or 0.0
        mid = width / 2.0 if width else 300.0
        for block_index, block in enumerate(page["blocks"]):
            for line in _merge_same_row(block["lines"]):
                line["page"] = page["number"]
                line["block"] = (page["number"], block_index)
                line["page_width"] = width
                line["page_height"] = page.get("height") or 0.0
                line["text"] = squeeze(line["text"])
                if not line["text"]:
                    continue
                # Join a same-row continuation split across consecutive blocks in the same column
                # (for example an inline fraction "d = 1 + ¹" followed by "2m(m −1)" at the same row).
                if lines and line.get("y0") is not None and lines[-1].get("y0") is not None and \
                        not line.get("rotated") and not lines[-1].get("rotated") and \
                        lines[-1]["page"] == line["page"] and lines[-1]["block"] != line["block"]:
                    prev = lines[-1]
                    h1 = max(1.0, prev["y1"] - prev["y0"])
                    h2 = max(1.0, line["y1"] - line["y0"])
                    overlap = min(prev["y1"], line["y1"]) - max(prev["y0"], line["y0"])
                    gap = line["x0"] - prev["x1"]
                    same_half = (prev["x1"] <= mid + 14 and line["x1"] <= mid + 14) or \
                        (prev["x0"] >= mid - 14 and line["x0"] >= mid - 14)
                    if overlap >= 0.5 * min(h1, h2) and -6.0 <= gap <= 25.0 and same_half:
                        frac = re.search(r"([=+\u2212\u2190\s])([\u00b9\u00b2\u00b3\u2074-\u2079])$", prev["text"])
                        den = re.match(r"^(\d)(.*)", line["text"])
                        if frac and den and gap < 2.0:
                            num = SUPERSCRIPT_REVERSE.get(frac.group(2), frac.group(2))
                            tail = den.group(2)
                            sep = " " if tail and tail[:1].isalpha() else ""
                            prev["text"] = squeeze(prev["text"][:-1] + num + "/" + den.group(1) + sep + tail)
                        else:
                            glue = "" if gap < 0.12 * max(prev.get("size") or 10.0, 1.0) else " "
                            prev["text"] = squeeze(prev["text"] + glue + line["text"])
                        prev["x0"] = min(prev["x0"], line["x0"])
                        prev["x1"] = max(prev["x1"], line["x1"])
                        prev["y0"] = min(prev["y0"], line["y0"])
                        prev["y1"] = max(prev["y1"], line["y1"])
                        continue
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
                # A bare 1-2 digit number near the left/right plot edge (not at the very page edge or
                # centred page-number position) can be a figure axis tick rather than a running header.
                if re.match(r"^\d{1,2}$", text) and not in_edge and width and \
                        line.get("x0") is not None and (line["x1"] < 0.35 * width or line["x0"] > 0.65 * width):
                    pass
                else:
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
    pitches = []
    for prev, cur in zip(lines, lines[1:]):
        if prev.get("y0") is None or cur.get("y0") is None or prev["page"] != cur["page"]:
            continue
        if prev.get("rotated") or cur.get("rotated"):
            continue
        height = max(1.0, prev["y1"] - prev["y0"])
        gap = cur["y0"] - prev["y1"]
        pitch = cur["y0"] - prev["y0"]
        if cur["y0"] > prev["y0"] and -0.5 * height < gap < 1.0 * height and \
                abs((cur.get("size") or 0) - (prev.get("size") or 0)) < 0.4 and \
                min(prev["x1"], cur["x1"]) - max(prev["x0"], cur["x0"]) > 0:
            gaps.append(gap)
            if 0.4 * height < pitch < 2.2 * height:
                pitches.append(pitch)
    leading = sorted(gaps)[len(gaps) // 2] if gaps else 2.0
    normal_pitch = sorted(pitches)[len(pitches) // 2] if pitches else 0.0
    return leading, normal_pitch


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


_KEYWORDS_START_RE = re.compile(r"^\s*(?:Keywords?|Index\s+Terms?|\u5173\u952e\u8bcd)\s*[\u2014\u2013:\uff1a]", re.I)
_IEEE_HEADING_LINE_RE = re.compile(
    r"^\s*(?:[IVX]{1,5}\.|[A-Z]\.|\d{1,2}(?:\.\d{1,2}){0,3}\.?)\s+[A-Z\u4e00-\u9fff]")
_ZH_HEADING_LINE_RE = re.compile(
    r"^\s*(?:[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341]{1,3}\u3001|\d{1,2}\u3001|"
    r"\u7b2c[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\d]{1,3}[\u7ae0\u8282]|"
    r"\d{1,2}(?:\.\d{1,2}){0,2}\s+)[\u4e00-\u9fff]")


def _standalone_heading_line(text):
    """True when a single line is a standalone section/subsection heading (IEEE Roman/letter or CJK numbered)."""
    t = text.strip()
    if not t or len(t) > 90 or ends_sentence(t) or t.endswith((",", ";", "\uff0c", "\uff1b")):
        return False
    if _author_list(t) or re.match(r"^\s*[A-Z]\.\s+[A-Z][a-z]+,", t):
        return False
    if CAPTION_RE.match(t):
        return False
    alpha = words(t)
    cjk = cjk_count(t)
    if (len(alpha) + cjk / 2.0) > 12:
        return False
    if HEADING_NAME_RE.match(t):
        return True
    if _ZH_HEADING_LINE_RE.match(t) and len(t) <= 45:
        return True
    if _IEEE_HEADING_LINE_RE.match(t) and not re.search(r"[,;]\s+[a-z]", t):
        # Reject wrapped sentence lines like "2.1. The device exhibited a" (ends in open function word
        # or starts with a decimal sentence tail followed by an article + past-tense/finite verb).
        last_w = (alpha[-1].lower() if alpha else "")
        if last_w in OPEN_END_WORDS:
            return False
        if re.match(r"^\s*\d+\.\d+\.\s+(?:The|This|These|Those|It|We|Our|In|For|At|As|A|An)\s+", t):
            return False
        # Avoid matching a normal prose line starting with an initial ("A. Smith showed...").
        if re.match(r"^\s*[A-Z]\.\s+", t) and len(alpha) > 8:
            return False
        return True
    return False


def _group_layout(lines, leading, line_blocks, pitch=0.0, estimated_size=False):
    """Group the lines of a layout IR into paragraphs. Returns a list of paragraph dicts."""
    paragraphs = []
    current = None
    eff_leading = max(0.0, leading)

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
                dy = line["y0"] - prev["y0"]
                rest = current["lines"][1:] or current["lines"]
                left = min(l["x0"] for l in rest)
                indent = line["x0"] - left
                sentence_done = ends_sentence(prev["text"])
                short_prev = prev["x1"] < prev.get("col_right", prev["x1"]) - 2.2 * size
                open_math = not sentence_done and prev["text"].rstrip().endswith(("\u2211", "=", "+", "\u2212"))
                big_gap = gap > eff_leading + max(2.5, 0.5 * height) and \
                    (pitch <= 0 or dy > 1.32 * pitch or gap > 0.7 * height)
                size_jump = abs((line.get("size") or 0) - (prev.get("size") or 0)) > 0.8 and \
                    min(len(prev["text"]), len(line["text"])) > 3
                if estimated_size and size_jump and not sentence_done and prev.get("at_left") and line.get("at_left") \
                        and (pitch <= 0 or dy <= 1.32 * pitch):
                    size_jump = False
                if (" | " in prev["text"] and re.search(r"[\u2713\u2714\u2717\u2718\u00d7]", line["text"])) or (
                    re.search(r"[\u2713\u2714\u2717\u2718\u00d7]", prev["text"]) and
                    re.search(r"[\u2713\u2714\u2717\u2718\u00d7]", line["text"]) and
                    abs(prev["x0"] - line["x0"]) <= 12.0
                ):
                    why = "table_row"
                elif big_gap:
                    why = "gap"
                elif size_jump:
                    why = "size"
                elif _KEYWORDS_START_RE.match(line["text"]):
                    why = "keywords"
                elif _standalone_heading_line(line["text"]) and (
                        sentence_done or _standalone_heading_line(prev["text"]) or prev["block"] != line["block"] or
                        short_prev or line.get("bold") or (pitch > 0 and dy > 1.15 * pitch)):
                    why = "heading"
                elif len(current["lines"]) == 1 and _standalone_heading_line(prev["text"]) and \
                        not _standalone_heading_line(line["text"]) and not (
                            abs((prev.get("size") or 0) - (line.get("size") or 0)) <= 0.3 and
                            ((prev["bold"] and line["bold"]) or (prev["text"].isupper() and line["text"].isupper())) and
                            len(line["text"]) <= 60 and not ends_sentence(line["text"]) and
                            not re.match(r"^(?:The|This|We|In|Our|However|Although|Because|Since)\b", line["text"].strip())
                        ):
                    why = "heading_end"
                elif not open_math and _mathy_line(prev) != _mathy_line(line) and \
                        max(len(_alpha_words(prev["text"])), len(_alpha_words(line["text"]))) >= 4 and \
                        (prev["block"] != line["block"] or gap > eff_leading + 1.5 or
                         EQ_NUMBER_RE.search(prev["text"]) or EQ_NUMBER_RE.search(line["text"])):
                    why = "math"
                elif sentence_done and 0.8 * size < indent < 6 * size:
                    why = "indent"
                elif sentence_done and short_prev and (line_blocks or prev["block"] != line["block"]):
                    why = "short"
                elif prev["block"] != line["block"] and not line_blocks:
                    # A new block starts a new paragraph, unless the sentence is plainly unfinished:
                    # the last line runs to the right edge, ends in an inline math operator, or the next
                    # line starts in lower case.
                    unfinished = not sentence_done and (open_math or _starts_continuation(line["text"]) or
                                                        (prev.get("at_right") and gap <= eff_leading + 2.5))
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


def _looks_heading(text, size, bold, body, line_count, estimated_size=False):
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
        # When font sizes are estimated from line heights (pdftotext), inline math inflates line height.
        if not estimated_size or (count <= 8 and len(stripped) <= 90 and not stripped[:1].islower() and
                                  not ends_sentence(stripped) and _symbol_ratio(stripped) <= 0.04):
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


def _classify_layout(records, body, estimated_size=False):
    """Give every paragraph record of a layout IR a kind."""
    title_done = False
    first_page = records[0]["page"] if records else 1
    largest = max((r["size"] for r in records if r["page"] == first_page and (len(r["text"]) >= 12 or cjk_count(r["text"]) >= 6)),
                  default=0.0)
    for record in records:
        text = record["text"]
        prose = record.get("prose_shape") and len(_alpha_words(text)) >= 2 and not EQ_NUMBER_RE.search(text)
        if CAPTION_RE.match(text) and len(text) >= 8:
            record["kind"] = "caption"
        elif not prose and _looks_formula(text, record["math"], record["lines"]):
            record["kind"] = "formula"
        elif (not title_done and record["page"] == first_page and record["size"] >= body + 2.0 and
              record["size"] >= largest - 0.3 and (len(text) >= 12 or cjk_count(text) >= 6) and not ends_sentence(text.rstrip(":"))):
            record["kind"] = "title"
            title_done = True
        elif _looks_heading(text, record["size"], record["bold"], body, record["lines"],
                            estimated_size=estimated_size):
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
    if not title_done and first_page in (None, 1):
        for record in records[:6]:
            if record["page"] == first_page and record["kind"] == "heading" and len(record["text"]) >= 15 and \
                    not HEADING_NAME_RE.match(record["text"].strip()) and \
                    not NUM_HEADING_RE.match(record["text"]):
                record["kind"] = "title"
                title_done = True
                break
    if not title_done and estimated_size and first_page in (None, 1):
        # When FontBBox heights make the title look no taller than body text (e.g. sans title vs CMR body),
        # take the first top-of-page-1 non-front-matter block as the title.
        for record in records[:4]:
            text = record["text"].strip()
            ph = record.get("page_height") or 800.0
            if record["page"] == first_page and record["kind"] in ("paragraph", "heading") and \
                    record.get("y0") is not None and record["y0"] < 0.25 * ph and \
                    15 <= len(text) <= 220 and record["lines"] <= 3 and not ends_sentence(text.rstrip(":")) and \
                    not HEADING_NAME_RE.match(text) and not NUM_HEADING_RE.match(text) and \
                    not FRONT_MATTER_RE.search(text) and not _author_list(text):
                record["kind"] = "title"
                break


_NAME_PAIR_RE = re.compile(r"\b[A-Z][a-z]{1,20}\s+[A-Z][a-z'\u2019\-]{1,24}\b")


def _looks_cjk_front_matter(text):
    """True when a CJK page-1 block is author/affiliation/metadata rather than body or abstract prose."""
    stripped = text.strip()
    if not stripped:
        return False
    if re.match(r"^(?:\u6458\s*\u8981|\u5173\u952e\u8bcd|\u5f15\s*\u8a00)\s*[:\uff1a]", stripped):
        return False
    hits = len(FRONT_MATTER_RE.findall(stripped))
    if hits and len(stripped) < 220 and not re.search(r"[\u3002\uff01\uff1f]", stripped):
        return True
    if hits >= 2 and len(stripped) < 260:
        return True
    # Short Chinese author list with no sentence punctuation (e.g. "张三1, 李四1, 王五2*").
    if not re.search(r"[\u3002\uff01\uff1f\uff1b]", stripped) and len(stripped) <= 90 and \
            cjk_count(stripped) <= 24 and re.search(r"[,，、\d\*†‡]", stripped) and not NUM_HEADING_RE.match(stripped):
        return True
    return False


def _front_matter(records):
    """Mark author lines, affiliations and similar text between the title and the first content."""
    if not records:
        return
    first_page = records[0]["page"]
    start = next((i for i, r in enumerate(records) if r["kind"] == "title"), None)
    # OCR / geometry-free layout: recover page-1 title when record 0 is title-like and followed by author/affiliation lines.
    if start is None and len(records) >= 3 and records[0]["page"] == first_page and records[0]["kind"] == "paragraph":
        first_txt = records[0]["text"].strip()
        if 12 <= len(first_txt) <= 180 and not ends_sentence(first_txt) and not HEADING_NAME_RE.match(first_txt):
            tail_meta = any(
                r["page"] == first_page and (
                    FRONT_MATTER_RE.search(r["text"]) or
                    (len(_NAME_PAIR_RE.findall(r["text"])) >= 3 and not ends_sentence(r["text"]) and len(r["text"]) < 320)
                )
                for r in records[1:4]
            )
            if tail_meta:
                records[0]["kind"] = "title"
                start = 0
    if start is not None:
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
                if cjk_count(text) >= 12:
                    if _looks_cjk_front_matter(text):
                        record["kind"] = "front_matter"
                        continue
                    break
                tokens = words(text)
                total = max(1, len(tokens))
                lower = sum(1 for w in tokens if w[:1].islower() and len(w) > 3) / float(total)
                hits = len(FRONT_MATTER_RE.findall(text))
                many_names = len(_NAME_PAIR_RE.findall(text)) >= 3 and not ends_sentence(text) and len(text) < 320
                # Running prose has many lower-case words; author lists and addresses have few.
                if len(tokens) >= 30 and lower >= 0.5 and hits <= 1 and not many_names:
                    break
                if hits or lower < 0.4 or len(tokens) < 18 or _author_list(text) or many_names:
                    record["kind"] = "front_matter"
                else:
                    break
    for record in records:
        if record["kind"] in ("paragraph", "footnote", "list_item") and len(record["text"]) < 400 and \
                re.search(r"(e-?mail|correspond(ing|ence) author|@[a-z0-9.\-]+\.[a-z]{2,})", record["text"], re.I) \
                and record["page"] <= first_page + 1 and len(words(record["text"])) < 40 and cjk_count(record["text"]) < 40:
            record["kind"] = "front_matter"
    # Second-column author blocks on page 1 (IEEE multi-column headers) sit right above their email lines
    # even after the first column's abstract/intro appeared in reading order.
    for index, record in enumerate(records):
        if record["page"] != first_page or record["kind"] not in ("paragraph", "footnote", "list_item"):
            continue
        text = record["text"]
        if len(text) >= 180 or ends_sentence(text) or cjk_count(text) >= 16:
            continue
        if NUM_HEADING_RE.match(text) or HEADING_NAME_RE.match(text.strip()) or CAPTION_RE.match(text):
            continue
        tokens = words(text)
        if not tokens or len(tokens) > 14:
            continue
        lower = sum(1 for w in tokens if w[:1].islower() and len(w) > 3) / float(len(tokens))
        near_email = any(
            records[j]["page"] == first_page and records[j]["kind"] == "front_matter"
            for j in range(index + 1, min(len(records), index + 5))
        )
        if near_email and (FRONT_MATTER_RE.search(text) or (lower < 0.25 and len(tokens) <= 8)):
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
                stop_kinds = ("caption", "title", "front_matter", "table", "figure_text")
                if other["page"] != record["page"] or other["kind"] in stop_kinds:
                    break
                # Stop at a numbered display equation (e.g. "... (3)") above a figure,
                # while still absorbing unnumbered math-like diagram labels inside a figure.
                if target == "figure_text" and other["kind"] == "formula" and re.search(r"\(\s*[A-Z]?\d+[a-z]?\s*\)\s*$", other["text"]):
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
                large = bool(body and other["size"] and other["size"] >= body + 0.6)
                named = bool(NUM_HEADING_RE.match(text) or HEADING_NAME_RE.match(text.strip()) or
                             _APPENDIX_HEADING_RE.match(text.strip()))
                # Numbered diagram step boxes inside a figure ("1. Embedding: e_i = Enc(s_i)") sit
                # indented from the caption margin or carry ':'/'=' and are NOT real section headings.
                diagram_step = (step == -1 and target == "figure_text" and
                                (":" in text or "=" in text or
                                 (geometry and other.get("x0") is not None and other["x0"] > record["x0"] + 35)))
                if other["kind"] == "heading" and (named or large) and not small and not diagram_step:
                    break
                digits = sum(1 for c in text if c.isdigit()) / float(max(1, len(text)))
                subfig = bool(re.match(r"^\s*\([a-zA-Z0-9]\)\s+", text))
                narrow_label = (step == -1 and target == "figure_text" and other["lines"] == 1 and
                                geometry and other.get("x1") is not None and
                                (other["x1"] - other["x0"]) < 0.55 * max(1.0, record["x1"] - record["x0"]))
                sentence = (not subfig) and (not narrow_label) and ends_sentence(text) and \
                    (len(words(text)) >= 8 or cjk_count(text) >= 16)
                solid = (not subfig) and (not narrow_label) and body_sized and (
                    other["lines"] >= 3 or sentence or (other.get("prose_shape") and other["lines"] >= 2))
                if step == -1:
                    light = subfig or narrow_label or (not solid and (small or other["lines"] <= 2 or other["fragmentary"]))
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
                if nxt["kind"] != "paragraph" or nxt.get("break") not in ("flow", "block", "short", "gap", "size"):
                    break
                if nxt.get("break") == "gap" and position == index + 1 and nxt["page"] == record["page_end"]:
                    break
                start = nxt["text"].lstrip()
                unclosed_paren = text.count("(") > text.count(")") and ")" in start[:40]
                size_tol = 2.0 if (nxt["page"] != record["page_end"] and (text.endswith(",") or unclosed_paren)) else 0.7
                if abs((nxt["size"] or 0) - (record["size"] or 0)) > size_tol:
                    break
                last_word = (words(text[-24:]) or [""])[-1].lower()
                hyphen = bool(re.search(r"[A-Za-z]-$", text))
                operator_end = bool(re.search(r"[=+\u2212\u00d7(\[\u2070\u00b9\u00b2\u00b3\u2074-\u2079/<>\u2264\u2265]$", text))
                cut_by_flow = bool(record.get("full_last")) and nxt.get("break") in ("flow", "block")
                joins = hyphen or operator_end or unclosed_paren or _starts_continuation(start) or text.endswith(",") or \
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


_APPENDIX_HEADING_RE = re.compile(
    r"^[A-Z](?:\.\d+)+\.?\s+\S|^[A-Z]\.?\s+(?:[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff])")


def _reference_heading(text):
    """'start' at the reference list, 'end' at an appendix or a later section, else None."""
    bare = re.sub(r"^\s*((\d{1,2}(\.\d{1,2}){0,3}\.?)|([IVX]{1,5}\.?)|([A-Z]\.))\s+", "", text).strip()
    if REFERENCES_RE.match(bare):
        return "start"
    if AFTER_REFERENCES_RE.match(bare):
        return "end"
    stripped = text.strip()
    # A lettered appendix heading: "A", "A Additional results", "A.1 Further checks".
    if _APPENDIX_HEADING_RE.match(stripped) or re.match(r"^[A-Z]$", stripped):
        return "end"
    return None


_BIB_CUE_RE = re.compile(
    r"\b(?:arXiv|In\s+Proceedings|Proc\.|Proceedings|pp\.|vol\.|doi:|et\s+al\.|Preprint|"
    r"Trans\.|Rev\.|Phys\.|Chem\.|Lett\.|Acta|Conf\.|Workshop|Symposium|Springer|Elsevier|Wiley)\b|"
    r"https?://|//[\w.\-]+/|\b10\.\d{4,9}/|(?:[A-Z]\.\s*){2,}|[A-Z][a-z'’\-]+,\s+[A-Z]\.", re.I)


def _looks_reference_entry(text):
    """True when a block still reads as bibliographic material (one entry, a wrapped tail, or a packed list)."""
    stripped = text.strip()
    if not stripped:
        return True
    if REF_ENTRY_RE.match(stripped) or re.match(r"^[A-Z][A-Za-z'’\-]+,\s", stripped):
        return True
    if _BIB_CUE_RE.search(stripped):
        return True
    years = re.findall(r"\b(?:19|20)\d{2}[a-z]?\b", stripped)
    words_in = stripped.split()
    if len(years) >= 2:
        return True
    return len(words_in) <= 100 and bool(years)


def _split_references(records):
    """Mark the reference list and split it into entries.

    A lettered appendix heading, or sustained non-reference prose (not a single wrapped bibliography line),
    returns to body text so appendices after References are translated instead of kept as references.
    """
    out = []
    in_refs = False
    for index, record in enumerate(records):
        if record["kind"] == "heading":
            action = _reference_heading(record["text"])
            if action == "start":
                in_refs = True
                out.append(record)
                continue
            if in_refs and action == "end":
                in_refs = False
        if in_refs and record["kind"] in ("paragraph", "list_item") and \
                not _looks_reference_entry(record["text"]) and len(record["text"].split()) >= 25:
            # A single wrapped bibliography line is followed by more reference entries. Exit reference
            # mode without an explicit heading only when the following blocks are not references either.
            lookahead = [r for r in records[index + 1:index + 4] if r.get("text", "").strip()]
            if not any(_looks_reference_entry(r["text"]) for r in lookahead[:2]):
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


def _undecoded_glyphs(text):
    """True when the text holds heavy undecoded glyph corruption (U+FFFD or (cid:N) runs)."""
    if not text:
        return False
    bad = text.count("\ufffd") + 6 * len(re.findall(r"\(cid:\d+\)", text))
    return bad / float(len(text)) > 0.05


def _garbled(text):
    """True when the text looks corrupted: either undecoded glyphs or abnormal non-acronym letter ratios."""
    if not text:
        return False
    if _undecoded_glyphs(text):
        return True
    # Exclude ALL-CAPS acronyms/codes so chemistry or ML method lists are not misclassified as garbled.
    prose_words = [w for w in words(text) if not (len(w) >= 2 and w.isupper())]
    letters = [c for w in prose_words for c in w.lower() if "a" <= c <= "z"]
    if len(letters) >= 60:
        vowels = sum(1 for c in letters if c in "aeiou")
        ratio = vowels / float(len(letters))
        if ratio < 0.2 or ratio > 0.62:
            return True
    return False


_MANGLED_MATH_RE = re.compile(
    r"[=+\u2212\u2190]\s*[\u00b9\u00b2\u00b3\u2074-\u2079]\s*\d|"
    r"\u2190\s*[\u00b9\u00b2\u00b3]\s*[a-z]|"
    r"\|\|\s*\u00af?e|\u03b4[A-Z][a-z]+\u03b4\u03ba|"
    r"\(\s*[a-z]\s*\u2212\s*\d\s*\)\s*\d|\b[a-z]\u22121[12]\b")


_OCR_SUSPECT_RE = re.compile(
    r"\b\d+\s*[x\u00d7]\s*10[\*\u00b0\?]|"
    r"(?<!\d)10[\u00b0\*](?=\s|$|[,.;)])|"
    r"\b\d+(?:\.\d+)?\s*(?:LC|wC|pC|AC|~C|uC)/cm[2\u00b2\?]?|"
    r"\b\d+(?:\.\d+)?\s*jam\b|"
    r"\b\d+(?:\.\d+)?\s*Q[\-\u00b7]?cm\b|"
    r"\ufffd|"
    r"(?<![A-Za-z])(?:heg|heff)\b|"
    r"Electronic\s+mail:\s*\S+"
)


def _find_ocr_suspects(text):
    """List concrete OCR-damaged spans (broken exponents, units, glyphs) so translator flags instead of guessing."""
    if not text:
        return []
    seen = []
    for m in _OCR_SUSPECT_RE.finditer(text):
        tok = m.group(0).strip()
        if tok and tok not in seen:
            seen.append(tok)
        if len(seen) >= 8:
            break
    return seen


def _mangled_inline_math(text):
    """True when a translatable segment still carries signs of PDF-flattened inline fractions or binomials."""
    return bool(text and _MANGLED_MATH_RE.search(text))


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
        estimated_size = bool(ir.get("estimated_size"))
        blocks = {}
        for line in lines:
            entry = blocks.setdefault(line["block"], [0, 0])
            entry[0] += 1
            entry[1] += len(line["text"])
        total_chars = sum(entry[1] for entry in blocks.values()) or 1
        multi_chars = sum(entry[1] for entry in blocks.values() if entry[0] >= 3)
        # Some PDF writers put every line in a block of its own. Blocks then say nothing about paragraphs.
        line_blocks = len(blocks) >= 8 and multi_chars < 0.3 * total_chars
        leading, pitch = _leading(lines)
        _column_right(lines)
        paragraphs = _group_layout(lines, leading, line_blocks, pitch=pitch, estimated_size=estimated_size)
        records = [_paragraph_record(p, vocab) for p in paragraphs]
        records = [r for r in records if r["text"]]
        _classify_layout(records, body, estimated_size=estimated_size)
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
    else:
        vocab = set()
        records = _records_from_logical(ir)
        if ir.get("ocr"):
            _front_matter(records)
        records = _split_references(records)
    if ir.get("ocr"):
        for record in records:
            record["flags"].append("ocr")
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
        if ir.get("layout") and kind in ("paragraph", "caption", "list_item") and _mangled_inline_math(text):
            flags.append("mangled_math")
        ocr_suspects = _find_ocr_suspects(text) if "ocr" in flags else []
        if ocr_suspects:
            flags.append("ocr_damaged")
        segment = {
            "id": "P%0*d" % (width, len(segments) + 1), "kind": kind,
            "page": record["page"], "page_end": record["page_end"], "section": section, "role": role,
            "text": text, "lang": lang, "flags": flags, "source_ref": record.get("source_ref"),
            "translate": kind in TRANSLATABLE_KINDS, "why_not": None,
        }
        if ocr_suspects:
            segment["ocr_suspects"] = ocr_suspects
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
            compact = re.sub(r"\s+", "", text)
            digits = sum(1 for ch in compact if ch.isdigit())
            prose_words = len(re.findall(r"[A-Za-z]{2,}", text)) + len(re.findall(r"[\u4e00-\u9fff]{2,}", text))
            tlines = [ln for ln in text.splitlines() if ln.strip()]
            compact_text_table = (
                len(text) <= 500 and len(compact) >= 8 and len(tlines) >= 5 and
                digits < 0.40 * len(compact) and prose_words >= 4
            )
            conceptual_table = (
                len(text) <= 1200 and len(compact) >= 8 and digits < 0.22 * len(compact) and prose_words >= 4
            )
            if (compact_text_table or conceptual_table) and not _undecoded_glyphs(text):
                segment["translate"] = True
                segment["flags"].append("table_header_text")
            else:
                segment["translate"] = False
                segment["why_not"] = "含密集数值的版面数据表，表体原样保留（表头与说明见题注，或用 scope --add-kinds table 纳入）"
        elif target_lang and lang == target_lang and kind != "heading" and len(text) >= 20:
            segment["translate"] = False
            segment["why_not"] = "原文已是目标语言，无需翻译"
            segment["flags"].append("already_target")
        elif lang == "none":
            segment["translate"] = False
            segment["why_not"] = "没有需要翻译的文字"
        if "garbled" in segment["flags"] and segment["translate"] and _undecoded_glyphs(text):
            segment["translate"] = False
            segment["why_not"] = "抽取结果含大量无法识别的字形，原样保留"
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
    # Mark body paragraphs cut off in mid-sentence at the end of a page/scan (no terminal punctuation
    # and not immediately followed by a display formula, list or table), so the translator never invents an ending.
    body_indices = [i for i, seg in enumerate(segments) if seg["kind"] == "paragraph" and seg.get("translate")]
    if body_indices:
        last_body_idx = body_indices[-1]
        for idx in body_indices:
            seg = segments[idx]
            txt = seg["text"].rstrip()
            if len(txt) < 25 or ends_sentence(txt) or txt.endswith((":", "\uff1a", ";", "\uff1b", ")", "\uff09", "]")):
                continue
            nxt = segments[idx + 1] if idx + 1 < len(segments) else None
            if nxt is not None and nxt["kind"] in ("formula", "table", "list_item"):
                continue
            if idx == last_body_idx or "ocr" in seg["flags"]:
                if "ends_mid_sentence" not in seg["flags"]:
                    seg["flags"].append("ends_mid_sentence")
    stats["segments"] = len(segments)
    stats["by_kind"] = {}
    for segment in segments:
        stats["by_kind"][segment["kind"]] = stats["by_kind"].get(segment["kind"], 0) + 1
    stats["dropped"] = len(dropped)
    return segments, dropped, stats
