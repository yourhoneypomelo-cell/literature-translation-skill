"""Text normalization, language detection, sentence splitting, and DP sentence alignment.

Only the Python standard library is required.
"""
import math
import re

__version__ = "1.6.1-lean4"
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


# --- Merged lt_check module (4-script lean architecture) ---
"""Terminology mining/locking/backfill, protected-token invariants, and paragraph verification.

Only the Python standard library is required.
"""
import csv
import difflib
import io
import json
import os
import re

import sys as _sys; aligner = _sys.modules[__name__]
# ===========================================================================
# terms: candidate mining, glossary parsing, locking, enforcement and backfill
# ===========================================================================

STOPWORDS = set("""
a about above across after again against all almost alone along already also although always am among an and
another any are around as at away be became because become becomes been before behind being below beside
besides between beyond both but by can cannot could did do does doing done down due during each either
else enough especially et etc even ever every few first five for former four from further had has have
having he hence her here hers herself him himself his how however i if in indeed instead into is it its
itself just last latter least less let like many may me might more moreover most much must my myself
namely near neither never nevertheless next nine no nobody none nor not nothing now of off often on
once one only onto or other others otherwise our ours ourselves out over own per perhaps quite rather
really same second several shall she should since six so some such ten than that the their theirs them
themselves then there thereby therefore these they third this those though three through throughout
thus to together too toward towards two under unless until up upon us very via was we well were what
when whenever where whereas whether which while who whom whose why will with within without would yet
you your yours
show shows showed shown find finds found use uses used using obtain obtains obtained give gives given
make makes made take takes taken see seen note noted consider considered considering provide provides
provided propose proposes proposed present presents presented observe observes observed demonstrate
demonstrates demonstrated indicate indicates indicated suggest suggests suggested report reports
reported describe describes described discuss discusses discussed compare compares compared include
includes included including require requires required allow allows allowed lead leads led result
results resulting yield yields yielded remain remains remained become follow follows followed following
based due according respectively approximately about roughly nearly mainly mostly largely highly
significantly clearly generally typically usually commonly widely recently previously currently finally
firstly secondly additionally furthermore similarly conversely consequently accordingly overall
particular particularly specifically especially notably importantly interestingly different various
several many much more most less least new novel recent previous current present possible likely
important significant large small high low good better best great further additional main major key
general specific certain total whole entire respective corresponding above below following preceding
paper study studies work works article section sections figure figures fig figs table tables eq eqs
equation equations ref refs reference references appendix supplementary supporting information data
example examples case cases way ways kind kinds type types number numbers order terms term part parts
fact view point points end hand side sides basis respect regard addition contrast comparison agreement
summary conclusion introduction background method methods results discussion
achieve achieves achieved achieving outperform outperforms outperformed improve improves improved improving
reduce reduces reduced reducing increase increases increased increasing decrease decreases decreased
enable enables enabled enabling perform performs performed performing exhibit exhibits exhibited contain
contains contained generalize generalizes generalized exceed exceeds exceeded apply applies applied
applying define defines defined introduce introduces introduced develop develops developed evaluate
evaluates evaluated measure measures measured calculate calculates calculated compute computes computed
determine determines determined investigate investigates investigated examine examines examined
identify identifies identified illustrate illustrates illustrated reveal reveals revealed confirm
confirms confirmed assume assumes assumed denote denotes denoted represent represents represented
correspond corresponds corresponding depend depends depending occur occurs occurred exist exists
existing involve involves involved produce produces produced generate generates generated support
supports supported cause causes caused affect affects affected change changes changed vary varies
varied differ differs differed need needs needed tend tends lead want aim aims aimed focus focuses
focused adopt adopts adopted employ employs employed utilize utilizes utilized select selects selected
choose chooses chosen set sets get gets got keep keeps kept hold holds held help helps helped try tries
tried seem seems seemed appear appears appeared mean means meant refer refers referred termed called
named known shown seen able unable available necessary sufficient similar same different relative
""".split())
EDGE_STOP = STOPWORDS | set("can be been being is are was were has have had do does did not".split())
INNER_OK = {"of", "to"}
_WORD_RE = re.compile(r"[A-Za-z\u0370-\u03ff][A-Za-z\u0370-\u03ff0-9]*(?:[-'\u2019/][A-Za-z0-9\u0370-\u03ff]+)*")
_ACRONYM_DEF_RE = re.compile(
    r"((?:[A-Za-z\u0370-\u03ff][A-Za-z\u0370-\u03ff\-]*[ \-]+){1,7}[A-Za-z][A-Za-z\-]*)\s*\(\s*([A-Z][A-Za-z0-9\-]{1,11})s?\s*\)")
_SPLITTERS = ("\t", " => ", "=>", " -> ", "->", "\u2192", " = ", "\uff1d", "\uff1a", ": ")


# Typeset text joins the words of a compound with several dashes: hyphen-minus, hyphen, non-breaking
# hyphen, figure dash, en dash and the minus sign, as in Kohn–Sham. An em dash separates clauses instead.
_TERM_DASHES = "\u2010\u2011\u2012\u2013\u2212"
_TERM_JOIN = r"[\s\-" + _TERM_DASHES + r"]+"
_DASH_FOLD = {ord(char): "-" for char in _TERM_DASHES}
_APOS_FOLD = {ord("\u2018"): "'", ord("\u2019"): "'", ord("\u2032"): "'", ord("\uff07"): "'"}


def norm_key(term):
    return re.sub(_TERM_JOIN, " ", term.translate(_APOS_FOLD).strip().lower())


def _entry(source, target="", note="", avoid=(), origin="agent"):
    return {"source": squeeze(source), "target": squeeze(target), "note": squeeze(note),
            "avoid": [squeeze(a) for a in avoid if squeeze(a)], "origin": origin}


def _split_avoid(text):
    return [part for part in re.split(r"[;\uff1b\u3001|/]+", text) if part.strip()]


def parse_glossary_text(text, origin="agent"):
    """Parse glossary lines in any supported form. Returns (entries, problems)."""
    entries = []
    problems = []
    col_roles = []
    for number, raw in enumerate(text.replace("\r", "").split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if re.match(r"^\|?\s*:?-{2,}", line):          # Markdown table rule
            continue
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
        elif "\t" in line:
            cells = [c.strip() for c in line.split("\t")]
        else:
            head = line
            rest = []
            if " | " in line:
                parts = [p.strip() for p in line.split(" | ")]
                head, rest = parts[0], parts[1:]
            cells = None
            for splitter in _SPLITTERS[1:]:
                if splitter in head:
                    left, right = head.split(splitter, 1)
                    cells = [left.strip(), right.strip()] + rest
                    break
            if cells is None:
                if rest:
                    cells = [head] + rest
                else:
                    match = re.match(r"^(.*?[A-Za-z0-9)\]])\s{2,}(\S.*)$", line)
                    cells = [match.group(1), match.group(2)] if match else [line]
        cells = [c for c in cells]
        if not cells or not cells[0]:
            continue
        low = cells[0].lower()
        if low in ("source", "term", "english", "en", "原文", "术语", "英文", "英文术语", "source_term") and \
                len(cells) > 1:
            col_roles = []
            for hdr in cells:
                hl = hdr.strip().lower()
                if re.match(r"^(avoid|forbid|forbidden|variants?|避免|禁用|勿用|不用)", hl):
                    col_roles.append("avoid")
                elif re.match(r"^(note|basis|remark|备注|说明|依据|注)", hl):
                    col_roles.append("note")
                else:
                    col_roles.append("")
            continue                                   # header row
        source = cells[0].strip("`*\"\u201c\u201d ")
        target = cells[1].strip("`*\"\u201c\u201d ") if len(cells) > 1 else ""
        note = ""
        avoid = []
        for idx_c, cell in enumerate(cells[2:], 2):
            cell = cell.strip()
            lowered = cell.lower()
            role = col_roles[idx_c] if idx_c < len(col_roles) else ""
            if re.match(r"^(avoid|forbid|forbidden|variants?|避免|禁用|勿用|不用)\s*[:\uff1a]", lowered):
                avoid.extend(_split_avoid(cell.split(":", 1)[-1] if ":" in cell else cell.split("\uff1a", 1)[-1]))
            elif re.match(r"^(note|basis|remark|备注|说明|依据|注)\s*[:\uff1a]", lowered):
                note = (note + " " + re.split(r"[:\uff1a]", cell, maxsplit=1)[-1]).strip()
            elif role == "avoid" and cell:
                avoid.extend(_split_avoid(cell))
            elif cell:
                note = (note + " " + cell).strip()
        if not target:
            problems.append({"line": number, "source": source, "problem": "no translation given"})
            continue
        entries.append(_entry(source, target, note, avoid, origin))
    return entries, problems


def parse_glossary_value(value, origin="case"):
    """Parse a glossary given as JSON data: a mapping, or a list of pairs or objects."""
    entries = []
    if isinstance(value, str):
        return parse_glossary_text(value, origin)[0]
    if isinstance(value, dict):
        flat = all(isinstance(v, str) for v in value.values())
        if flat:
            for source, target in value.items():
                if source.strip() and target.strip():
                    entries.append(_entry(source, target, "", (), origin))
            return entries
        for key in ("terms", "entries", "glossary", "items", "data"):
            if key in value:
                return parse_glossary_value(value[key], origin)
        return entries
    if isinstance(value, list):
        for item in value:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                entries.append(_entry(str(item[0]), str(item[1]), "", (), origin))
            elif isinstance(item, dict):
                source = next((item[k] for k in ("source", "term", "en", "english", "src", "source_term", "原文",
                                                 "术语", "英文") if isinstance(item.get(k), str)), None)
                target = next((item[k] for k in ("target", "translation", "zh", "chinese", "tgt", "target_term",
                                                 "译文", "译名", "中文") if isinstance(item.get(k), str)), None)
                if source and target:
                    avoid = item.get("avoid") or item.get("forbidden") or []
                    if isinstance(avoid, str):
                        avoid = _split_avoid(avoid)
                    note = item.get("note") or item.get("basis") or item.get("备注") or ""
                    entries.append(_entry(source, target, str(note), avoid, origin))
            elif isinstance(item, str):
                entries.extend(parse_glossary_text(item, origin)[0])
    return entries


def load_glossary_file(path, origin="case"):
    """Read a glossary from TSV, CSV, JSON, Markdown or the working line format."""
    with open(path, "rb") as handle:
        data = handle.read()
    text = data.decode("utf-8-sig", "replace")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        try:
            return parse_glossary_value(json.loads(text), origin)
        except ValueError:
            return []
    if ext == ".csv":
        entries = []
        col_roles = []
        for row in csv.reader(io.StringIO(text)):
            if len(row) >= 2 and row[0].strip() and row[1].strip():
                if row[0].strip().lower() in ("source", "term", "english", "en", "原文", "术语", "英文", "英文术语", "source_term"):
                    col_roles = [
                        "avoid" if re.match(r"^(avoid|forbid|forbidden|variants?|避免|禁用|勿用|不用)", c.strip().lower())
                        else ("note" if re.match(r"^(note|basis|remark|备注|说明|依据|注)", c.strip().lower()) else "")
                        for c in row
                    ]
                    continue
                note = ""
                avoid = []
                for idx_c, cell in enumerate(row[2:], 2):
                    cell = cell.strip()
                    if not cell:
                        continue
                    role = col_roles[idx_c] if idx_c < len(col_roles) else ""
                    if role == "avoid" or re.match(r"^(avoid|forbid|forbidden|避免|禁用)\s*[:\uff1a]", cell, re.I):
                        val = re.split(r"[:\uff1a]", cell, maxsplit=1)[-1] if (":" in cell or "\uff1a" in cell) and role != "avoid" else cell
                        avoid.extend(_split_avoid(val))
                    else:
                        note = (note + " " + cell).strip()
                entries.append(_entry(row[0], row[1], note, avoid, origin))
        return entries
    return parse_glossary_text(text, origin)[0]


def format_glossary(entries):
    """The working line format, for the file the translator edits."""
    lines = []
    for entry in entries:
        line = "%s => %s" % (entry["source"], entry["target"])
        if entry.get("avoid"):
            line += " | avoid: " + "; ".join(entry["avoid"])
        if entry.get("note"):
            line += " | note: " + entry["note"]
        lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")


# --- matching ------------------------------------------------------------------------------------

def _source_pattern(term):
    """Regular expression that finds a source term with its plural and hyphen variants."""
    term = term.translate(_APOS_FOLD).strip()
    if cjk_count(term):
        return re.compile(re.escape(term))
    tokens = [t for t in re.split(_TERM_JOIN, term) if t]
    if not tokens:
        return None
    parts = [re.escape(token) for token in tokens]
    last = tokens[-1]
    if re.match(r"^[A-Za-z]+$", last) and len(last) > 2 and not last.isupper():
        if last.endswith("y"):
            parts[-1] = "(?:%s|%sies)" % (re.escape(last), re.escape(last[:-1]))
        elif last.endswith(("s", "x", "ch", "sh")):
            parts[-1] = re.escape(last) + "(?:es)?"
        else:
            parts[-1] = re.escape(last) + "(?:s|es)?"
    elif last.isupper():
        parts[-1] = re.escape(last) + "s?"
    body = _TERM_JOIN.join(parts)
    # A short upper-case term such as RAG or AS is matched with its case, so that it does not hit
    # an ordinary word. Everything else is matched without regard to case.
    sensitive = term.isupper() and len(term) <= 5
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", 0 if sensitive else re.I)


class Matcher(object):
    """Find glossary terms in source text, longest term first, without counting a term inside another."""

    def __init__(self, entries):
        self.entries = sorted(entries, key=lambda e: -len(e["source"]))
        self.patterns = [(entry, _source_pattern(entry["source"])) for entry in self.entries]

    def find(self, text):
        """Return [(entry, count)] for the terms found in `text`."""
        work = text.translate(_APOS_FOLD)
        found = []
        for entry, pattern in self.patterns:
            if pattern is None:
                continue
            count = 0

            def blank(match):
                return " " * (match.end() - match.start())

            hits = list(pattern.finditer(work))
            if hits:
                count = len(hits)
                work = pattern.sub(blank, work)
                found.append((entry, count))
        return found


def target_present(target, translation):
    """True when the locked translation of a term appears in the translated paragraph."""
    if not target:
        return True
    if cjk_count(target):
        return _compact(target) in _compact(translation)
    pattern = _source_pattern(target)
    return bool(pattern and pattern.search(translation))


def _compact(text):
    """Text without spaces and with every joining dash written as a hyphen, for a literal comparison."""
    return re.sub(r"\s+", "", text).translate(_DASH_FOLD)


def count_target(target, translation):
    if not target:
        return 0
    if cjk_count(target):
        return _compact(translation).count(_compact(target))
    pattern = _source_pattern(target)
    return len(pattern.findall(translation)) if pattern else 0


def enforce(entries, source_text, translation, matcher=None):
    """Check one paragraph against the locked glossary.

    Returns (translation, results, changes). `translation` may differ from the input when an avoided
    variant was replaced. `results` lists every term of the paragraph with its state: "ok",
    "backfilled" or "missing". `changes` describes each replacement.
    """
    matcher = matcher or Matcher(entries)
    results = []
    changes = []
    for entry, count in matcher.find(source_text):
        target = entry["target"]
        state = "ok"
        if not target_present(target, translation):
            state = "missing"
            for variant in entry.get("avoid") or []:
                if variant and variant in translation:
                    translation = translation.replace(variant, target)
                    changes.append({"term": entry["source"], "from": variant, "to": target})
                    state = "backfilled"
                    break
        results.append({"source": entry["source"], "target": target, "count": count,
                        "target_count": count_target(target, translation), "state": state,
                        "origin": entry.get("origin", "agent")})
    return translation, results, changes


_BRACKET_GLOSS_RE = re.compile(r"[（(]([^()（）]{2,120})[）)]")


def strip_repeated_brackets(entries, source_text, translation, seen, target_lang="zh"):
    """Keep the first bracketed source gloss of each locked term (D19) and strip repeated ones.

    Matches only locked glossary terms (never company names, datasets, citations or formulas).
    `seen` is a mutable set of normalized canonical term keys updated across segments in document order.
    Returns (new_translation, changes).
    """
    if target_lang != "zh" or not entries or not translation:
        return translation, []
    by_norm = {}
    for entry in entries:
        src = (entry.get("source") or "").strip()
        if not src or (src.isupper() and len(src) <= 6):
            continue
        key = norm_key(src)
        by_norm[key] = entry
        if key.endswith("s"):
            by_norm.setdefault(key[:-1], entry)
        else:
            by_norm.setdefault(key + "s", entry)
    if not by_norm:
        return translation, []

    changes = []

    def replace(match):
        raw = match.group(0)
        inner = match.group(1).strip()
        if re.search(r"\b(?:19|20)\d{2}\b", inner):
            return raw                   # citation with year: never strip
        parts = [p.strip() for p in re.split(r"[,，;；/]", inner) if p.strip()]
        if not parts or len(parts) > 2:
            return raw
        if len(parts) == 2 and not re.match(r"^[A-Z][A-Za-z0-9\-]{1,12}$", parts[1]):
            return raw
        entry = by_norm.get(norm_key(parts[0]))
        if entry is None:
            return raw
        canon = norm_key(entry["source"])
        if canon not in seen:
            seen.add(canon)
            return raw                   # first bracketed occurrence: keep per D19
        # Repeated bracket: preserve an acronym if the source paragraph uses it, otherwise strip cleanly.
        if len(parts) == 2 and re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(parts[1]),
                                         source_text or ""):
            replacement = "（%s）" % parts[1] if raw.startswith("（") else "(%s)" % parts[1]
        else:
            replacement = ""
        changes.append({"kind": "repeat_bracket", "term": entry["source"], "from": raw, "to": replacement})
        return replacement

    new_text = _BRACKET_GLOSS_RE.sub(replace, translation)
    return new_text, changes


def lock(entries, previous=None):
    """Validate a glossary before it is locked.

    Returns (locked_entries, report). The report lists conflicts, entries that were dropped and the
    differences from the previous lock.
    """
    report = {"conflicts": [], "dropped": [], "added": [], "changed": [], "removed": [], "same_target": []}
    locked = []
    by_key = {}
    for entry in entries:
        key = norm_key(entry["source"])
        if not key or not entry["target"]:
            report["dropped"].append({"source": entry["source"], "reason": "empty source or translation"})
            continue
        if key in by_key:
            first = by_key[key]
            if first["target"] != entry["target"]:
                # The entry of the case wins over a later one; otherwise the first line wins.
                if entry.get("origin") == "case" and first.get("origin") != "case":
                    report["conflicts"].append({"source": entry["source"], "kept": entry["target"],
                                                "ignored": first["target"]})
                    first.update(entry)
                else:
                    report["conflicts"].append({"source": entry["source"], "kept": first["target"],
                                                "ignored": entry["target"]})
            continue
        by_key[key] = entry
        locked.append(entry)
    targets = {}
    for entry in locked:
        targets.setdefault(entry["target"], []).append(entry["source"])
    for target, sources in targets.items():
        if len(sources) > 1:
            report["same_target"].append({"target": target, "sources": sources})
    previous = previous or []
    old = {norm_key(e["source"]): e for e in previous}
    new = {norm_key(e["source"]): e for e in locked}
    for key, entry in new.items():
        if key not in old:
            report["added"].append(entry["source"])
        elif old[key]["target"] != entry["target"]:
            report["changed"].append({"source": entry["source"], "from": old[key]["target"],
                                      "to": entry["target"]})
    for key, entry in old.items():
        if key not in new:
            report["removed"].append(entry["source"])
    return locked, report


def sources_not_proposed(entries, segments, case_entries=(), seed_entries=(), target_lang="zh"):
    """Glossary sources the miner did not propose and the case did not supply.

    The entries stay in the glossary. The caller names them so an invented source is visible.
    Words that are not listed at all stay free: this does not require a translation for them.
    """
    case_keys = {norm_key(e["source"]) for e in case_entries}
    proposed = {norm_key(c["term"]) for c in mine_candidates(
        segments, case_entries, seed_entries, limit=10000, target_lang=target_lang)}
    source_blob = "\n".join(s["text"] for s in segments if s.get("translate")) if target_lang == "en" else ""
    named = []
    for entry in entries:
        key = norm_key(entry.get("source", ""))
        if not key or key in case_keys or key in proposed or entry.get("origin") == "case":
            continue
        if target_lang == "en" and cjk_count(entry.get("source", "")) and entry["source"] in source_blob:
            continue
        named.append(entry["source"])
    return named


# --- candidates ----------------------------------------------------------------------------------

_LEADING_VERB_NOISE = {
    "maximizing", "minimizing", "detecting", "evaluating", "comparing", "measuring", "predicting",
    "applying", "using", "showing", "proposing", "introducing", "building", "running", "avoiding",
    "achieving", "improving", "reducing", "increasing", "decreasing", "preserving", "maintaining",
    "addressing", "handling", "solving", "exploring", "investigating", "analyzing", "examining",
}
# Scientific unit tokens must not anchor the edge of a mined glossary n-gram (e.g. 'mm penetration depth').
_UNIT_EDGE_NOISE = {
    "mm", "cm", "nm", "um", "km", "dm", "pm", "fm",
    "ms", "ns", "us", "ps", "fs", "min", "hr", "hrs",
    "ev", "mev", "kev", "gev", "tev", "mv", "kv", "ma", "ua", "na",
    "mg", "kg", "ug", "ng", "pg", "ml", "ul", "nl", "dl",
    "hz", "khz", "mhz", "ghz", "thz",
    "pa", "kpa", "mpa", "gpa", "bar", "mbar", "atm", "torr",
    "mol", "mmol", "umol", "nmol", "ppm", "ppb", "wt", "vol", "db", "mw", "kw", "gw",
}
_CJK_TERM_DEF_RE = re.compile(
    r"([\u4e00-\u9fff]{2,14})\s*[\uff08(]\s*([A-Za-z][A-Za-z0-9\s\-]{1,48})\s*[\uff09)]")


def _tokens(text):
    return _WORD_RE.findall(text)


def _singular_phrase(key):
    parts = key.split(" ")
    last = parts[-1]
    if len(last) > 3 and last.endswith("ies"):
        parts[-1] = last[:-3] + "y"
    elif len(last) > 3 and last.endswith("s") and not last.endswith(("ss", "us", "is")):
        parts[-1] = last[:-1]
    return " ".join(parts)


def acronym_definitions(text):
    """Find definitions such as "density functional theory (DFT)". Returns [(long form, acronym)]."""
    found = []
    for match in _ACRONYM_DEF_RE.finditer(text):
        words = re.split(r"[ \-]+", match.group(1).strip())
        acronym = match.group(2)
        letters = [c.lower() for c in acronym if c.isalpha()]
        if len(letters) < 2:
            continue
        # Take the shortest tail of the phrase whose initials spell the acronym in order.
        best = None
        for start in range(len(words) - 1, -1, -1):
            initials = [w[0].lower() for w in words[start:] if w]
            index = 0
            for initial in initials:
                if index < len(letters) and initial == letters[index]:
                    index += 1
            if index >= max(2, len(letters) - 1) and initials and initials[0] == letters[0]:
                best = start
                break
        if best is None:
            continue
        chosen = words[best:]
        long_form = " ".join(chosen)
        # A long form is a noun phrase: "is defined as the switching voltage" is not one.
        if any(w.lower() in STOPWORDS and w.lower() not in ("of", "to", "and", "for", "in", "on", "by")
               for w in chosen):
            continue
        if 2 <= len(chosen) <= 7 and len(long_form) <= 80:
            found.append((long_form, acronym))
    return found


_ZH_LEAD_FUNC_RE = re.compile(
    r"^(?:中(?=基于|通过|利用|采用|使用|提出|引入|构建|实现|的)|并(?=满足|采用|使用|利用|通过|实现|结合|构建|提出|引入)"
    r"|基于|通过|利用|采用|使用|提出|引入|针对|面向|关于|满足|实现|构建|结合|用于|称为|属于|以及|并且|一种|该|本|其"
    r"|的|与|和|及|将|把|由|以|从|或|在(?!线|轨|位|体))+"
)


def _mine_zh_candidates(segments, known, seed, limit):
    """Mine term candidates from a Chinese source document (parenthetical definitions + flipped seed)."""
    known_keys = {norm_key(e["source"]) for e in known}
    body = "\n".join(s["text"] for s in segments if s["kind"] in ("title", "heading", "paragraph", "caption", "list_item"))
    candidates = []
    used = set()
    for segment in segments:
        if segment["kind"] not in ("title", "heading", "paragraph", "caption", "list_item"):
            continue
        for match in _CJK_TERM_DEF_RE.finditer(segment["text"]):
            zh_term = _ZH_LEAD_FUNC_RE.sub("", match.group(1).strip()).strip()
            en_gloss = match.group(2).strip()
            key = norm_key(zh_term)
            if len(zh_term) < 2 or key in known_keys or key in used:
                continue
            used.add(key)
            cnt = body.count(zh_term)
            candidates.append({"term": zh_term, "count": cnt, "where": ["definition"],
                               "first": segment["id"], "suggest": en_gloss, "origin": "acronym"})
    if seed:
        flipped = []
        seen_zh = set()
        for entry in seed:
            zh_src = (entry.get("target") or "").strip()
            en_tgt = (entry.get("source") or "").strip()
            if not zh_src or not en_tgt or cjk_count(zh_src) < 2:
                continue
            key = norm_key(zh_src)
            if key in known_keys or key in used or key in seen_zh:
                continue
            seen_zh.add(key)
            flipped.append(_entry(zh_src, en_tgt, entry.get("note", ""), (), "seed"))
        if flipped:
            matcher = Matcher(list(known) + flipped)
            extra = sorted((item for item in matcher.find(body) if item[0].get("origin") == "seed"),
                           key=lambda item: -item[1])
            for entry, count in extra[: max(0, limit - len(candidates))]:
                candidates.append({"term": entry["source"], "count": count, "where": ["seed"],
                                   "first": None, "suggest": entry["target"], "origin": "seed"})
    candidates.sort(key=lambda item: -item["count"])
    return candidates[:limit]


def mine_candidates(segments, known=(), seed=(), limit=40, target_lang="zh"):
    """Rank term candidates of a document.

    `known` are entries that are already decided, for example from the case. `seed` are entries of a
    reusable glossary. Returns a list of {"term", "count", "where", "first", "suggest", "origin"}.
    """
    zh_segs = sum(1 for s in segments if s["kind"] in ("title", "heading", "paragraph") and guess_lang(s["text"]) == "zh")
    en_segs = sum(1 for s in segments if s["kind"] in ("title", "heading", "paragraph") and guess_lang(s["text"]) == "en")
    if target_lang == "en" or (zh_segs > en_segs and zh_segs > 0):
        return _mine_zh_candidates(segments, known, seed, limit)
    known_keys = {norm_key(e["source"]) for e in known}
    counts = {}
    forms = {}
    places = {}
    first = {}
    total_words = 0
    acronyms = {}
    prose = []
    for segment in segments:
        if segment["kind"] not in ("title", "heading", "paragraph", "caption", "list_item", "footnote"):
            continue
        if guess_lang(segment["text"]) not in ("en", "mixed"):
            continue
        if segment["kind"] in ("paragraph", "list_item", "footnote", "caption"):
            # Rows of a table or abbreviation-key captions with almost no function words yield noisy n-grams.
            sample = [t.lower() for t in _tokens(segment["text"])]
            if len(sample) >= 6 and sum(1 for t in sample if t in STOPWORDS) < 0.12 * len(sample):
                continue
        prose.append(segment["text"])
        where = "title" if segment["kind"] == "title" else \
            "abstract" if segment.get("role") == "abstract" else \
            "heading" if segment["kind"] == "heading" else \
            "caption" if segment["kind"] == "caption" else "body"
        for long_form, acronym in acronym_definitions(segment["text"]):
            key = norm_key(long_form)
            singular = key[:-1] if key.endswith("s") and not key.endswith("ss") else key
            if singular in acronyms or singular + "s" in acronyms:
                continue                  # the plural of a long form that is already listed
            acronyms.setdefault(key, (long_form, acronym, segment["id"]))
        for sentence in segment.get("sentences") or [segment["text"]]:
            tokens = _tokens(sentence)
            total_words += len(tokens)
            lowered = [t.lower() for t in tokens]
            for size in (2, 3, 4):
                for start in range(0, len(tokens) - size + 1):
                    gram = lowered[start:start + size]
                    if gram[0] in EDGE_STOP or gram[-1] in EDGE_STOP:
                        continue
                    if gram[0] in _LEADING_VERB_NOISE:
                        continue
                    if gram[0] in _UNIT_EDGE_NOISE or gram[-1] in _UNIT_EDGE_NOISE:
                        continue
                    if len(set(gram)) < len(gram):
                        continue
                    if any(len(t) < 2 for t in gram):
                        continue
                    inner = gram[1:-1]
                    if any(t in STOPWORDS and t not in INNER_OK for t in inner):
                        continue
                    if size == 2 and (gram[0] in STOPWORDS or gram[1] in STOPWORDS):
                        continue
                    key = _singular_phrase(" ".join(gram))
                    counts[key] = counts.get(key, 0) + 1
                    form = " ".join(tokens[start:start + size])
                    forms.setdefault(key, {})
                    forms[key][form] = forms[key].get(form, 0) + 1
                    places.setdefault(key, set()).add(where)
                    first.setdefault(key, segment["id"])
            for token, low in zip(tokens, lowered):
                # Single words are offered only when they are abbreviations. Names with digits, such
                # as model or sample codes, are kept as written by the protected-token check instead.
                if token.isupper() and 2 <= len(token) <= 10 and token.isalpha():
                    key = low
                    counts[key] = counts.get(key, 0) + 1
                    forms.setdefault(key, {})
                    forms[key][token] = forms[key].get(token, 0) + 1
                    places.setdefault(key, set()).add(where)
                    first.setdefault(key, segment["id"])
    threshold = 3 if total_words > 4000 else 2
    scored = []
    for key, count in counts.items():
        size = key.count(" ") + 1
        spots = places[key]
        boost = (1.6 if spots & {"title", "abstract"} else 1.0) * (1.25 if spots & {"heading", "caption"} else 1.0)
        if size == 1:
            if count < max(3, threshold + 1):
                continue
            score = count * 0.8 * boost
        else:
            if count < threshold and not (spots & {"title"} and count >= 1 and size >= 2 and False):
                continue
            score = count * (1.0 + 0.45 * (size - 1)) * boost
        scored.append([score, key, count, size])
    # A phrase that almost always occurs inside a longer candidate is dropped in favour of the longer one.
    scored.sort(key=lambda item: (-item[3], -item[0]))
    kept = []
    for item in scored:
        score, key, count, size = item
        nested = False
        for other in kept:
            if other[3] > size and (" " + key + " ") in (" " + other[1] + " ") and other[2] >= 0.7 * count:
                nested = True
                break
        if not nested:
            kept.append(item)
    kept.sort(key=lambda item: -item[0])
    seed_index = {norm_key(e["source"]): e for e in seed}
    candidates = []
    used = set()
    body = "\n".join(prose)
    defined = set()
    for long_key, (long_form, acronym, segment_id) in acronyms.items():
        if long_key in known_keys or long_key in used:
            continue
        used.add(long_key)
        defined.add(acronym.lower())
        suggestion = seed_index.get(long_key)
        pattern = _source_pattern(long_form)
        spelled = len(pattern.findall(body)) if pattern else 0
        short = len(re.findall(r"(?<![A-Za-z0-9])%ss?(?![A-Za-z0-9])" % re.escape(acronym), body))
        candidates.append({"term": long_form, "count": spelled + short, "where": ["definition"],
                           "first": segment_id, "suggest": suggestion["target"] if suggestion else "",
                           "origin": "acronym", "acronym": acronym})
    candidates.sort(key=lambda item: -item["count"])
    for score, key, count, size in kept:
        plain = norm_key(key)
        if plain in known_keys or plain in used or key in defined:
            continue
        if len(candidates) >= limit:
            break
        # A phrase that only repeats part of a defined long form adds nothing.
        if any((" " + plain + " ") in (" " + other + " ") for other in used if " " in other):
            continue
        # A decided term with one more word around it follows from that term and needs no entry.
        singular = plain[:-1] if plain.endswith("s") else plain
        if any((" " + other + " ") in (" " + singular + " ") or (" " + other + " ") in (" " + plain + " ")
               for other in known_keys) and size <= 3:
            continue
        used.add(plain)
        # Prefer the singular surface form when merging singular/plural variants.
        form = min(forms[key].items(), key=lambda item: (-item[1], len(item[0])))[0]
        if size == 1 and form.isupper():
            # Bare uppercase acronyms stay verbatim so smaller models do not force-expand RAG/LLM into full Chinese.
            candidates.append({"term": form, "count": count, "where": sorted(places[key]), "first": first[key],
                               "suggest": form, "origin": "acronym_keep"})
            continue
        suggestion = seed_index.get(norm_key(key))
        if suggestion is None and key.endswith("s"):
            suggestion = seed_index.get(norm_key(key[:-1]))
        candidates.append({"term": form, "count": count, "where": sorted(places[key]), "first": first[key],
                           "suggest": suggestion["target"] if suggestion else "", "origin": "mined"})
    # Seed terms that occur in the text but were not frequent enough to be mined.
    if seed:
        text = "\n".join(s["text"] for s in segments if s["kind"] in ("title", "heading", "paragraph", "caption",
                                                                     "list_item"))
        # Decided terms take part in the matching, so that a seed term inside a longer decided term,
        # such as "graphene" inside "graphene oxide", is not offered.
        matcher = Matcher(list(known) + [e for e in seed if norm_key(e["source"]) not in used and
                                         norm_key(e["source"]) not in known_keys])
        extra = sorted((item for item in matcher.find(text) if item[0].get("origin") == "seed"),
                       key=lambda item: -item[1])
        for entry, count in extra[: max(0, limit + 15 - len(candidates))]:
            candidates.append({"term": entry["source"], "count": count, "where": ["seed"], "first": None,
                               "suggest": entry["target"], "origin": "seed"})
    return candidates


def load_seed(resource_dir):
    """Read the reusable seed glossary shipped with the Skill. A missing file gives an empty list.

    The file is tab-separated text named seed_glossary.txt: the platform's check of a submission
    refuses the extension .tsv. A seed_glossary.tsv that a user keeps beside it is read as well.
    """
    for name in ("seed_glossary.txt", "seed_glossary.tsv"):
        path = os.path.join(resource_dir, name)
        if os.path.exists(path):
            break
    else:
        return []
    entries = []
    with open(path, encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            cells = line.split("\t")
            if len(cells) >= 2 and cells[0].strip().lower() != "source":
                entries.append(_entry(cells[0], cells[1], cells[2] if len(cells) > 2 else "", (), "seed"))
    return entries


# ===========================================================================
# invariants: numbers, units, citations, refs, formulas and logic cues
# ===========================================================================

DASHES = "\u2212\u2013\u2014\u2010\u2011\u2012\u2015\ufe63\uff0d"
_DASH_TABLE = {ord(c): "-" for c in DASHES}
SUPER_CHARS = "".join(SUPERSCRIPT_REVERSE.keys())
_SUPER_RUN_RE = re.compile(r"[%s][%s,]*" % (re.escape(SUPER_CHARS), re.escape(SUPER_CHARS)))

UNITS = {
    # length, area, volume
    "nm": "纳米", "μm": "微米", "um": "微米", "µm": "微米", "mm": "毫米", "cm": "厘米", "m": "米", "km": "千米|公里",
    "Å": "埃", "pm": "皮米", "fm": "飞米", "inch": "英寸", "inches": "英寸", "ft": "英尺",
    "L": "升", "mL": "毫升", "ml": "毫升", "μL": "微升", "uL": "微升", "µL": "微升", "nL": "纳升",
    # mass, amount
    "g": "克", "mg": "毫克", "μg": "微克", "ug": "微克", "µg": "微克", "ng": "纳克", "kg": "千克|公斤", "t": "吨",
    "mol": "摩尔", "mmol": "毫摩尔", "μmol": "微摩尔", "nmol": "纳摩尔", "M": "摩尔每升", "mM": "毫摩尔每升",
    "μM": "微摩尔每升", "nM": "纳摩尔每升", "Da": "道尔顿", "kDa": "千道尔顿",
    # time, frequency
    "s": "秒", "ms": "毫秒", "μs": "微秒", "ns": "纳秒", "ps": "皮秒", "fs": "飞秒", "min": "分钟|分", "h": "小时",
    "hr": "小时", "hrs": "小时", "d": "天", "Hz": "赫兹", "kHz": "千赫", "MHz": "兆赫", "GHz": "吉赫", "THz": "太赫兹",
    "rpm": "转每分|转/分", "fps": "帧每秒",
    # temperature, pressure, energy, power
    "K": "开尔文|开", "°C": "摄氏度|℃", "℃": "摄氏度|°C", "°F": "华氏度", "Pa": "帕", "kPa": "千帕", "MPa": "兆帕",
    "GPa": "吉帕", "bar": "巴", "mbar": "毫巴", "atm": "大气压", "Torr": "托", "torr": "托", "psi": "磅每平方英寸",
    "J": "焦耳|焦", "kJ": "千焦", "mJ": "毫焦", "eV": "电子伏", "meV": "毫电子伏", "keV": "千电子伏", "MeV": "兆电子伏",
    "cal": "卡", "kcal": "千卡", "W": "瓦", "mW": "毫瓦", "kW": "千瓦", "MW": "兆瓦", "Wh": "瓦时", "kWh": "千瓦时",
    # electricity, magnetism
    "V": "伏", "mV": "毫伏", "kV": "千伏", "MV": "兆伏", "A": "安", "mA": "毫安", "μA": "微安", "nA": "纳安", "pA": "皮安",
    "Ω": "欧姆|欧", "kΩ": "千欧", "MΩ": "兆欧", "S": "西门子", "F": "法拉", "pF": "皮法", "nF": "纳法", "μF": "微法",
    "C": "库仑", "μC": "微库", "T": "特斯拉|特", "mT": "毫特", "Oe": "奥斯特", "G": "高斯", "mAh": "毫安时", "Ah": "安时",
    # ratios and others
    "%": "%|％|百分", "wt%": "wt%|质量分数|重量百分", "vol%": "vol%|体积分数", "at%": "at%|原子百分", "mol%": "mol%|摩尔分数",
    "ppm": "ppm", "ppb": "ppb", "dB": "分贝", "rad": "弧度", "°": "°|度", "sccm": "sccm", "bp": "bp|碱基对",
    "kb": "kb|千碱基", "×": "倍|×", "fold": "倍", "px": "像素", "dpi": "dpi",
    "GB": "GB", "MB": "MB", "kB": "kB", "TB": "TB", "bit": "比特|位", "bits": "比特|位",
}
_UNIT_KEYS = sorted(UNITS, key=len, reverse=True)
_UNIT_ALT = "|".join(re.escape(u) for u in _UNIT_KEYS)
ZH_UNITS_MAP = {
    "毫电子伏特": "meV|毫电子伏", "毫电子伏": "meV|毫电子伏",
    "千电子伏特": "keV|千电子伏", "千电子伏": "keV|千电子伏",
    "兆电子伏特": "MeV|兆电子伏", "兆电子伏": "MeV|兆电子伏",
    "电子伏特": "eV|电子伏", "电子伏": "eV|电子伏",
    "摄氏度": "°C|℃|C", "华氏度": "°F|℉", "开尔文": "K|kelvin",
    "纳米": "nm", "微米": "μm|um|µm", "毫米": "mm", "厘米": "cm", "千米": "km", "公里": "km",
    "皮米": "pm", "飞米": "fm",
    "毫升": "mL|ml", "微升": "μL|uL|µL", "纳升": "nL|nl",
    "毫克": "mg", "微克": "μg|ug|µg", "纳克": "ng", "千克": "kg", "公斤": "kg",
    "毫摩尔": "mmol", "微摩尔": "μmol|umol", "纳摩尔": "nmol", "摩尔": "mol",
    "毫秒": "ms", "微秒": "μs|us|µs", "纳秒": "ns", "皮秒": "ps", "飞秒": "fs",
    "千帕": "kPa", "兆帕": "MPa", "吉帕": "GPa", "毫巴": "mbar", "大气压": "atm",
    "千焦": "kJ", "毫焦": "mJ", "焦耳": "J", "千卡": "kcal",
    "毫瓦": "mW", "千瓦": "kW", "兆瓦": "MW", "千瓦时": "kWh",
    "毫伏": "mV", "千伏": "kV", "兆伏": "MV", "伏特": "V",
    "毫安": "mA", "微安": "μA|uA|µA", "纳安": "nA", "皮安": "pA",
    "千欧": "kΩ|kohm", "兆欧": "MΩ|Mohm", "欧姆": "Ω|ohm",
    "兆赫": "MHz", "吉赫": "GHz", "太赫兹": "THz", "千赫": "kHz", "赫兹": "Hz",
    "微库": "μC|uC|µC", "库仑": "C", "特斯拉": "T", "毫特": "mT", "分贝": "dB",
}
_ZH_UNIT_RE = re.compile(r"^\s*(" + "|".join(re.escape(k) for k in sorted(ZH_UNITS_MAP, key=len, reverse=True)) + r")")
MULTIPLIERS = {"hundred": 1e2, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
ZH_MULTIPLIERS = (("万亿", 1e12), ("千亿", 1e11), ("百亿", 1e10), ("十亿", 1e9), ("亿", 1e8), ("千万", 1e7),
                  ("百万", 1e6), ("十万", 1e5), ("万", 1e4), ("千", 1e3), ("百", 1e2), ("兆", 1e12))
ZH_DIGITS = {0: "零〇", 1: "一", 2: "二两", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}
DIMENSION_WORDS = {"0D": "零维", "1D": "一维", "2D": "二维", "3D": "三维", "4D": "四维"}

REF_CLASSES = (
    ("supp_fig", r"(?:(?:Supplementary|Supporting|Supp\.?|Extended\s+Data)\s+Fig(?:ure)?s?\.?|\u8865\u5145\u56fe|\u9644\u56fe|\u6269\u5c55\u6570\u636e\u56fe)",
     r"补充图|附图|扩展数据图|图\s*S|Supplementary\s+Fig(?:ure)?s?\.?|Extended\s+Data\s+Fig(?:ure)?s?\.?|Fig(?:ure)?s?\.?\s*S|图"),
    ("supp_table", r"(?:(?:Supplementary|Supporting|Supp\.?|Extended\s+Data)\s+Tables?|\u8865\u5145\u8868|\u9644\u8868|\u6269\u5c55\u6570\u636e\u8868)",
     r"补充表|附表|扩展数据表|表\s*S|Supplementary\s+Tables?|Tables?\s*S|表"),
    ("supp_note", r"(?:Supplementary|Supporting)\s+(?:Notes?|Sections?|Movies?|Videos?|Text|Methods|Discussion)",
     r"补充说明|补充注释|补充材料|补充章节|补充视频|补充文本|补充方法|补充讨论|补充|附|Supplementary"),
    ("fig", r"(?:Fig(?:ure)?s?\.?|\u56fe)", r"图|Fig(?:ure)?s?\.?"),
    ("table", r"(?:Tables?|Tab\.|\u8868)", r"表|Tables?|Tab\."),
    ("eq", r"(?:Eq(?:uation|n)?s?\.?|\u516c\u5f0f|\u65b9\u7a0b|\u7b49\u5f0f|(?<![\u65b9\u6a21\u5f62\u683c])\u5f0f)", r"式|公式|方程|等式|Eq(?:uation|n)?s?\.?"),
    ("scheme", r"Schemes?", r"方案|路线|流程|示意图|图式|Schemes?"),
    ("chart", r"Charts?", r"图表|图|Charts?"),
    ("sec", r"Sec(?:tion)?s?\.?|§", r"节|章|部分|小节|Sec(?:tion)?s?\.?|§"),
    ("chapter", r"Chapters?|Chap\.", r"章|Chapters?"),
    ("app", r"(?:Appendi(?:x|ces)|\u9644\u5f55)", r"附录|Appendi(?:x|ces)"),
    ("ref", r"Refs?\.?|References?", r"文献|参考文献|Refs?\.?|References?"),
    ("alg", r"(?:Algorithms?|Alg\.|\u7b97\u6cd5)", r"算法|Algorithms?"),
    ("thm", r"(?:Theorems?|Lemmas?|Propositions?|Corollar(?:y|ies)|Definitions?|Remarks?|Assumptions?|\u5b9a\u7406|\u5f15\u7406|\u547d\u9898|\u63a8\u8bba)",
     r"定理|引理|命题|推论|定义|注记|备注|假设|Theorems?|Lemmas?|Propositions?|Definitions?"),
    ("step", r"Steps?", r"步骤|步|Steps?"),
)
# A label is "2a", "S3", "3.2" or "(1)", with an optional part letter: "2(a)", "2 (a)", "(2 a)".
# Brackets must balance, so that the bracket closing "(Fig. 2a), 3 samples" ends the label, and a
# part letter after a space needs a following separator, so that "Fig. 3 a clear peak" stays label 3.
_LABEL = (r"(?:\(\s*[A-Z]?\d+(?:\.\d+)*[a-zA-Z]?\s*\)|[A-Z]?\d+(?:\.\d+)*[a-zA-Z]?)"
          r"(?:\s*\([a-z]\)|\s[a-z](?=\s*[,;)\-]))?")
_REF_RE = re.compile(
    r"(?<![A-Za-z])(?P<cls>" + "|".join("(?P<%s>%s)" % (name, pattern) for name, pattern, _ in REF_CLASSES) +
    r")\s*(?P<labels>" + _LABEL + r"(?:\s*(?:,|;|-|\u3001|\u548c|\u4e0e|\u81f3|\u5230|and|to|or|&|through)\s*(?:and\s+)?" + _LABEL + r")*)")
_ZH_SEC_RE = re.compile(r"\u7b2c\s*(?P<num>\d+(?:\.\d+)*)\s*(?P<unit>[\u8282\u7ae0])")
_LABEL_ITEM_RE = re.compile(r"[A-Z]?\d+(?:\.\d+)*[a-zA-Z]?(?:\s*\(?[a-z]\)?(?![a-z]))?")

_LATEX_RE = re.compile(r"\$[^$\n]{1,200}\$|\\\([^\n]{1,200}?\\\)|\\(?:cite[a-z]*|ref|eqref|autoref|cref|label)\*?\{[^{}]+\}")
_URL_RE = re.compile(r"https?://[^\s)\]>\u3002\uff0c]+|\bdoi:\s*10\.\d{4,9}/[^\s)\]>]+|\b10\.\d{4,9}/[^\s)\]>\u3002\uff0c]+|"
                     r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_BRACKET_CITE_RE = re.compile(r"\[\s*\d{1,3}[a-z]?(?:\s*[,;\-]\s*\d{1,3}[a-z]?)*\s*\]")
_AUTHOR_YEAR_RE = re.compile(
    r"(?P<name>[A-Z][A-Za-z'\u00c0-\u024f\-]+)(?P<group>\s*(?:et\s+al\.?|\u7b49|\s+(?:and|\u4e0e|\u548c)\s+[A-Z][A-Za-z'\u00c0-\u024f\-]+|"
    r"\s*&\s+[A-Z][A-Za-z'\u00c0-\u024f\-]+))?[,，]?\s*(?P<open>[\(（]?)(?P<year>(?:19|20)\d{2}[a-z]?)(?![\d])")
_IDENT_RE = re.compile(
    r"(?<![A-Za-z0-9\u4e00-\u9fff])(?:[A-Za-z\u0370-\u03ff][A-Za-z\u0370-\u03ff]*\d[A-Za-z0-9\u0370-\u03ff]*"
    r"(?:[-/][A-Z0-9][A-Za-z0-9]*)*|\d+[A-Z][A-Za-z0-9]*(?:[-/][A-Z0-9][A-Za-z0-9]*)*)(?![A-Za-z0-9])")
_ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9\-])[A-Z][A-Z0-9]{1,}(?:-[A-Z0-9]{2,})*s?(?![A-Za-z0-9])")
_UNIT_ONE = r"(?:" + _UNIT_ALT + r")"
# A unit may continue with further units: after a slash or a dot (mg/L, N·m), or after a space when
# the next unit carries an exponent (L m^-2 h^-1, mA cm-2). A bare word after a space is not a unit.
_NUMBER_RE = re.compile(
    r"(?P<sign>(?<![A-Za-z0-9.)\]^])-)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<exp>\s*[x\u00d7*\u00b7]\s*10\s*\^?\s*\{?\(?-?\d+\)?\}?|[eE][-+]?\d+(?![A-Za-z0-9]))?"
    r"(?P<gap>\s*-?\s*)?(?P<unit>" + _UNIT_ONE + r"(?:\^?-?\d)?(?:(?:\s*[/\u00b7]\s*|\.)" + _UNIT_ONE +
    r"(?:\^?-?\d)?|\s+" + _UNIT_ONE + r"(?:\^-?\d|-\d))*)?(?![A-Za-z0-9])")
_BRACED_EXP_RE = re.compile(r"\^\s*[{(]\s*([-+]?\d+)\s*[})]")
_UNIT_EXPONENT_LEAD_RE = re.compile(r"[A-Za-z\u0370-\u03ff\u00b5\u00c5\u2126\u00b0%]\^[-+]?$")
_COMMON_ACRONYMS = {"USA", "UK", "US", "EU", "UN", "PR", "CEO", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI",
                    "XII", "OK", "AM", "PM", "AD", "BC", "ID", "TV", "PC", "FAQ", "VS",
                    "FIG", "FIGS", "TABLE", "TAB", "EQ", "EQS", "EQN", "REF", "REFS",
                    "SEC", "SECS", "CHAP", "VOL", "PP", "NO", "AL", "ET"}
NEGATION_CUES = (
    (r"\bnot\b|n't\b|\bno\b|\bnone\b|\bnever\b|\bneither\b|\bnor\b|\bwithout\b|\bcannot\b|\bfail(?:s|ed)? to\b|"
     r"\bunable\b|\babsence\b|\black(?:s|ing|ed)?\b|\binsufficient\b|\bhardly\b|\bbarely\b|\bscarcely\b|"
     r"\bno longer\b|\bnon[- ]", "不|未|无|非|没|否|勿|莫|缺乏|缺少|难以|失败|不能|无法|不再|几乎不|尚未", "negation"),
    (r"\bonly\b|\bsolely\b|\bexclusively\b|\bmerely\b", "仅|只|唯一|单纯|专门|才", "restriction"),
    (r"\bunless\b|\bexcept\b|\bother than\b|\bapart from\b|\bexcluding\b", "除非|除了|除|以外|之外|不包括|否则", "exception"),
    (r"\bat least\b|\bno less than\b|\bnot less than\b|\bminimum\b", "至少|不少于|不低于|不小于|最少|最低|最小|下限|以上", "lower bound"),
    (r"\bat most\b|\bno more than\b|\bnot more than\b|\bup to\b|\bmaximum\b|\bnot exceed", "至多|最多|不超过|不大于|不高于|高达|可达|最高|最大|以内|以下|上限", "upper bound"),
    (r"\bless than\b|\bfewer than\b|\blower than\b|\bsmaller than\b",
     "小于|少于|低于|不足|不到|以下|之下|不及|不如|逊", "less than"),
    (r"\bmore than\b|\bgreater than\b|\bhigher than\b|\blarger than\b|\bexceed(?:s|ed|ing)?\b",
     "大于|多于|高于|超过|以上|之上|倍|好于", "more than"),
    (r"\bapproximately\b|\babout\b|\broughly\b|\bnearly\b|\bca\.|\baround\b|~|\u2248", "约|大约|近|左右|近似|大致|接近|将近|~|≈", "approximation"),
    (r"\bmay\b|\bmight\b|\bcould\b|\bpossibly\b|\bperhaps\b|\blikely\b|\bpresumably\b|\bsuggest(?:s|ed|ing)?\b|"
     r"\bappear(?:s|ed)? to\b|\bseem(?:s|ed)? to\b", "可能|或许|也许|大概|似乎|表明|提示|暗示|推测|认为|看来|很可能|有望", "hedging"),
    (r"\brespectively\b", "分别|依次|各自|相应", "respectively"),
    (r"\balthough\b|\bthough\b|\bdespite\b|\bin spite of\b|\bnevertheless\b|\bhowever\b|\bwhereas\b|\byet\b|\bbut\b",
     "尽管|虽然|虽|然而|但是|但|不过|却|而|仍|可是|即便|即使", "concession"),
    (r"\bbecause\b|\bdue to\b|\bowing to\b|\btherefore\b|\bthus\b|\bhence\b|\bconsequently\b|\bas a result\b|"
     r"\bresult(?:s|ed|ing)? in\b|\blead(?:s|ing)? to\b|\bled to\b",
     "因为|由于|因此|所以|因而|故|从而|导致|致使|使得|结果|引起|造成|源于|归因|于是|以致", "cause"),
    (r"\bthe former\b", "前者|前一种|前一项|前者指", "former_referent"),
    (r"\bthe latter\b", "后者|后一种|后一项|后者指", "latter_referent"),
    (r"\bas opposed to\b", "而不是|而非|并非|而不|不是|相对|对比|相反", "contrast_choice"),
    (r"\bin contrast\b|\bby contrast\b|\bconversely\b|\bon the other hand\b",
     "相比之下|相反|反之|另一方面|而|对比|对照", "contrast"),
)


CUE_LABEL = {
    "negation": "否定", "restriction": "限定（仅、只）", "exception": "例外条件（除非、除了）", "lower bound": "下限（至少）",
    "upper bound": "上限（至多、高达）", "less than": "比较（小于）", "more than": "比较（大于）", "approximation": "约数",
    "hedging": "推测或不确定", "respectively": "分别对应", "concession": "让步或转折", "cause": "因果",
    "former_referent": "指代（前者）", "latter_referent": "指代（后者）",
    "contrast_choice": "对照取舍（而非/而不是）", "contrast": "对比关系（相比之下/反之）",
}


def prep(text):
    """Normal form used on both sides of a comparison: half-width, plain dashes, no thin spaces."""
    text = halfwidth(text or "")
    text = text.translate(_DASH_TABLE)
    text = text.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    return text


def _fold_super(text):
    """Write superscript runs as `^digits`, so that 10⁷, 10^7 and 10^{7} compare equal."""
    text = _SUPER_RUN_RE.sub(lambda m: "^" + fold_scripts(m.group(0)), text)
    return _BRACED_EXP_RE.sub(lambda m: "^" + m.group(1), text)


def _norm_number(raw):
    return raw.replace(",", "") if re.match(r"^\d{1,3}(,\d{3})+(\.\d+)?$", raw) else raw


def _norm_exp(raw):
    if not raw:
        return ""
    digits = re.search(r"(-?\d+)\D*$", raw.replace("10", "", 1) if "10" in raw and not raw.lower().startswith("e")
                       else raw)
    return "e" + (digits.group(1) if digits else "")


def _norm_unit(raw):
    return re.sub(r"\s+", "", raw or "").replace("^", "").replace("µ", "μ")


def _mask(text, start, end):
    return text[:start] + " " * (end - start) + text[end:]


def _labels(raw):
    out = []
    for item in _LABEL_ITEM_RE.findall(raw):
        out.append(re.sub(r"[\s()]", "", item).lower())
    return [label for label in out if label]


def extract(text, source_side=True):
    """Return the protected tokens of a text as a list of dicts {kind, raw, key, level}."""
    tokens = []
    work = prep(text)

    def add(kind, raw, key, level, **extra):
        shown = raw.strip().rstrip("-").strip()
        if shown.count("(") < shown.count(")"):
            shown = shown.rstrip(")")
        elif shown.count("(") > shown.count(")"):
            shown += ")"
        # Show exponents the way the source writes them: cm^-2 becomes cm⁻².
        shown = re.sub(r"\^(-?\d+)", lambda m: to_superscript(m.group(1)), shown)
        token = {"kind": kind, "raw": shown, "key": key, "level": level}
        token.update(extra)
        tokens.append(token)

    for match in list(_LATEX_RE.finditer(work)):
        add("formula", match.group(0), re.sub(r"\s+", "", match.group(0)), "error")
        work = _mask(work, match.start(), match.end())
    for match in list(_URL_RE.finditer(work)):
        raw = match.group(0).rstrip(".,;")
        add("link", raw, raw.lower(), "error")
        work = _mask(work, match.start(), match.start() + len(raw))
    for match in list(_BRACKET_CITE_RE.finditer(work)):
        add("citation", match.group(0), re.sub(r"\s+", "", match.group(0)).strip("[]"), "error")
        work = _mask(work, match.start(), match.end())
    # Superscript runs: a citation marker after a word or punctuation, an exponent after a number or unit.
    for match in list(_SUPER_RUN_RE.finditer(work)):
        before = work[max(0, match.start() - 6):match.start()]
        folded = fold_scripts(match.group(0))
        prev_token = re.search(r"([A-Za-z\u0370-\u03ffμµÅΩ°]+|\d+)$", before)
        is_exponent = False
        if prev_token:
            token = prev_token.group(1)
            is_exponent = token.isdigit() or token in UNITS or len(token) == 1 or folded.startswith(("-", "+"))
        if before.endswith(")") and re.match(r"^-?\d$", folded):
            is_exponent = True
        # A citation mark attaches to a word, closing bracket/quote or sentence punctuation — never to
        # whitespace or a math operator (which occurs in flattened PDF fractions like "ms = ³ 2").
        attached_to_text = bool(re.search(
            r"[A-Za-z\u4e00-\u9fff.,;:)\]\u201d\u2019\"'\u3002\uff0c\uff1b\uff1a\uff09\u300d\u300f\u3011\u300b]$",
            before))
        if not is_exponent and attached_to_text and re.match(r"^\d{1,3}(?:[,-]\d{1,3})*$", folded):
            add("citation", match.group(0), folded, "error", style="superscript")
            work = _mask(work, match.start(), match.end())
    work = _fold_super(work)
    for match in list(_REF_RE.finditer(work)):
        cls = next(name for name, _, _ in REF_CLASSES if match.group(name))
        labels = _labels(match.group("labels"))
        if not labels:
            continue
        add("ref", match.group(0), cls + ":" + ",".join(labels), "error", cls=cls, labels=labels)
        work = _mask(work, match.start(), match.end())
    for match in list(_ZH_SEC_RE.finditer(work)):
        cls = "chapter" if match.group("unit") == "章" else "sec"
        label = match.group("num")
        add("ref", match.group(0), cls + ":" + label, "error", cls=cls, labels=[label])
        work = _mask(work, match.start(), match.end())
    for match in list(_AUTHOR_YEAR_RE.finditer(work)):
        name = match.group("name")
        if name.lower() in ("in", "since", "from", "by", "until", "during", "of", "and", "the", "after", "before",
                            "january", "february", "march", "april", "may", "june", "july", "august",
                            "september", "october", "november", "december", "table", "figure", "fig",
                            "received", "accepted", "published", "dated", "copyright", "version", "vol"):
            continue
        before = work[max(0, match.start() - 2):match.start()]
        after = work[match.end():match.end() + 1]
        # A name followed by a year is a citation when it has "et al." or a second name, when the
        # year stands in brackets, or when the pair sits inside a bracketed list of citations.
        cited = bool(match.group("group")) or bool(match.group("open")) or \
            before.rstrip().endswith(("(", ";")) or after in (")", ";")
        if not cited:
            continue
        add("citation", match.group(0), name.lower() + "|" + match.group("year"), "error",
            style="author-year", name=name, year=match.group("year"))
        work = _mask(work, match.start("year"), match.end("year"))
    for match in list(_IDENT_RE.finditer(work)):
        raw = match.group(0)
        if re.match(r"^\d+(\.\d+)?(%s)$" % _UNIT_ALT, raw):
            continue                      # a number glued to its unit, read as a number below
        if re.match(r"^\d+(st|nd|rd|th)$", raw, re.I):
            continue
        add("ident", raw, raw, "warn")
        work = _mask(work, match.start(), match.end())
    for match in list(_NUMBER_RE.finditer(work)):
        # The exponent of a unit or a symbol (m^-2, R^2) belongs to that unit and is not a number.
        if _UNIT_EXPONENT_LEAD_RE.search(work[max(0, match.start() - 3):match.start()]):
            continue
        raw_num = match.group(0)
        number = _norm_number(match.group("num"))
        unit = _norm_unit(match.group("unit"))
        # Algebraic terms like "2m(m-1)" or "1/2 m(m-1)" have a single-letter variable before "(", "^" or "_".
        nxt_ch = work[match.end():match.end() + 1]
        if unit and len(unit) == 1 and unit.isalpha() and \
                (nxt_ch == "(" or (not (match.group("gap") or "") and
                                   nxt_ch in ("^", "_", "\u207b", "\u207a", "\u00b9", "\u00b2", "\u00b3"))):
            unit = ""
            raw_num = raw_num[: match.start("unit") - match.start()].rstrip()
        if unit and unit not in UNITS and not re.match(r"^(%s)" % _UNIT_ALT, unit):
            unit = ""
        zh_unit_tail = work[match.end():match.end() + 8]
        if not unit:
            zm = _ZH_UNIT_RE.match(zh_unit_tail)
            if zm:
                unit = zm.group(1)
                raw_num = raw_num + zh_unit_tail[:zm.end()]
        tail = work[match.end():match.end() + 12].lower()
        scale = next((word for word in MULTIPLIERS if re.match(r"\s*%s\b" % word, tail)), None)
        zh_scale = next((w for w, _ in ZH_MULTIPLIERS if re.match(r"\s*" + re.escape(w), work[match.end():match.end() + 6])), None)
        key = number + _norm_exp(match.group("exp"))
        add("number", raw_num, key, "error", sign="-" if match.group("sign") else "", unit=unit,
            number=number, scale=scale, zh_scale=zh_scale)
    if source_side:
        seen = set()
        for match in _ACRONYM_RE.finditer(work):
            raw = match.group(0)
            base = raw[:-1] if raw.endswith("s") and raw[:-1].isupper() else raw
            if base in _COMMON_ACRONYMS or base in seen or len(base) > 12:
                continue
            seen.add(base)
            add("acronym", raw, base, "warn")
    return tokens


def _zh_values(text):
    """Numbers of the target text with Chinese scale words, as floats: '150万' gives 1500000.0."""
    values = []
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|亿|千万|百万|十万|万|千|百|兆)", text):
        scale = dict(ZH_MULTIPLIERS)[match.group(2)]
        values.append(float(match.group(1)) * scale)
    return values


def _has_label(target, cls, label):
    """True when the target names the label together with a word of the same reference class."""
    words = next(pattern for name, _, pattern in REF_CLASSES if name == cls)
    core = re.match(r"^([a-z]?\d+(?:\.\d+)*)([a-z]?)$", label)
    if not core:
        return label in target.lower()
    number, letter = core.group(1), core.group(2)
    label_pattern = r"(?<![\d.])" + re.escape(number) + \
        (r"\s*[(（]?\s*" + letter + r"\s*[)）]?" if letter else r"(?![\d]|\.\d)")
    # The class word, then at most a short list of other labels, then this label: 图 2a、2b 和 3.
    class_before = re.search(r"(?:%s)[\s(（)）\[\]sS\da-z,、和与及或至到~\-.]{0,28}?%s" % (words, label_pattern),
                             target, re.I)
    if class_before:
        return True
    # Chinese puts some class words after the label: 第3节, 3.2节, 第2章, 第4步.
    return bool(re.search(r"%s\s*(?:%s)" % (label_pattern, words), target, re.I))


_SCI_TAIL_RE = re.compile(r"^(?:\s*[x\u00d7*\u00b7]\s*10\s*\^?\s*\{?\(?-?\d+\)?\}?|[eE][-+]?\d+)\s*")


def _unit_beside_number(number, aliases, target):
    """True when this number is written with the unit itself, not with a longer unit that contains it.

    0.13 eV is not kept by 0.13 meV, and 3 m is not kept by 3 mm. Comma-grouped numbers (1,000 nm)
    and scientific notation exponents (1.5 × 10^-3 eV) are handled without false alarms.
    """
    folded = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", target.replace("µ", "μ"))
    wanted = []
    for alias in aliases:
        alias = alias.replace("^", "").replace("µ", "μ").strip()
        if alias and alias not in wanted:
            wanted.append(alias)
    wanted.sort(key=len, reverse=True)
    if not wanted or not number:
        return True
    for match in re.finditer(re.escape(number), folded):
        before = folded[match.start() - 1] if match.start() else ""
        after_digit = folded[match.end():match.end() + 1]
        if before.isdigit() or after_digit.isdigit() or after_digit == ".":
            continue
        raw_window = folded[match.end():match.end() + 40]
        sci = _SCI_TAIL_RE.match(raw_window)
        if sci:
            raw_window = raw_window[sci.end():]
        window = raw_window.lstrip(" \t~≈")
        for alias in wanted:
            if not window.startswith(alias):
                continue
            nxt = window[len(alias):len(alias) + 1]
            if nxt and re.match(r"[A-Za-zμΩ]", nxt):
                continue
            return True
    return False


_EN_MONTH_NUMS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
_EN_WORD_NUMS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000, "million": 1000000,
    "billion": 1000000000, "trillion": 1000000000000, "dozen": 12,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
    "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13,
    "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20,
}
_ROMAN_NUMS = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
    "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15, "XVI": 16, "XVII": 17, "XVIII": 18,
    "XIX": 19, "XX": 20,
}
_ZH_SCALE_DICT = dict(ZH_MULTIPLIERS)


def _source_number_pool(source_tokens, source_text, glossary_targets):
    """Collect numeric strings and float values legitimately grounded in the source or glossary."""
    strings = set()
    values = set()

    def record_str(num_str):
        strings.add(num_str)
        try:
            values.add(float(num_str))
        except ValueError:
            pass

    for token in source_tokens:
        raw_folded = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", _fold_super(prep(token.get("raw") or "")))
        for hit in re.findall(r"\d+(?:\.\d+)?", raw_folded):
            record_str(hit)
        if token["kind"] == "number":
            record_str(token["number"])
            try:
                base_val = float(token["number"])
                if token.get("scale") and token["scale"] in MULTIPLIERS:
                    values.add(base_val * MULTIPLIERS[token["scale"]])
                if "e" in token["key"]:
                    _, exp_s = token["key"].split("e", 1)
                    values.add(base_val * (10.0 ** int(exp_s)))
                    strings.add("10")
                    values.add(10.0)
            except ValueError:
                pass
    if source_text:
        folded = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", _fold_super(prep(source_text)))
        for hit in re.findall(r"\d+(?:\.\d+)?", folded):
            record_str(hit)
        for match in re.finditer(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)", folded):
            try:
                den = float(match.group(2))
                if den:
                    ratio = float(match.group(1)) / den
                    values.add(ratio)
                    values.add(ratio * 100.0)
            except ValueError:
                pass
        for match in re.finditer(r"\b(?:19|20)(\d\d)s\b", folded):
            record_str(match.group(1))
        low = folded.lower()
        for word, num in _EN_MONTH_NUMS.items():
            if re.search(r"\b%s\b" % word, low):
                record_str(str(num))
        if re.search(r"\bhalf\b", low):
            values.update((0.5, 50.0))
        if re.search(r"\bquarter\b", low):
            values.update((0.25, 25.0))
        words_found = re.findall(r"[a-z]+", low)
        for idx, word in enumerate(words_found):
            if word in _EN_WORD_NUMS:
                val = _EN_WORD_NUMS[word]
                record_str(str(val))
                if val in (20, 30, 40, 50, 60, 70, 80, 90) and idx + 1 < len(words_found):
                    nxt = _EN_WORD_NUMS.get(words_found[idx + 1])
                    if nxt is not None and 1 <= nxt <= 9:
                        record_str(str(val + nxt))
        for rom in re.findall(r"\b(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII|XIII|XIV|XV|XVI|XVII|XVIII|XIX|XX)\b",
                              folded):
            record_str(str(_ROMAN_NUMS[rom]))
    for item in glossary_targets or ():
        for hit in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", prep(item))):
            record_str(hit)
    return strings, values


def _value_matches(val, pool_values):
    for ref in pool_values:
        if abs(val - ref) <= 1e-6 * max(1.0, abs(ref)):
            return True
    return False


def _added_number_findings(source_tokens, target_tokens, target_plain, source_text, glossary_targets):
    """Flag non-trivial numbers present in the translation that have no counterpart in the source."""
    pool_strings, pool_values = _source_number_pool(source_tokens, source_text, glossary_targets)
    zh_scaled = {}
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|亿|千万|百万|十万|万|千|百|兆)", target_plain):
        try:
            zh_scaled.setdefault(match.group(1), []).append(float(match.group(1)) * _ZH_SCALE_DICT[match.group(2)])
        except ValueError:
            pass
    has_sci = any("e" in t["key"] for t in source_tokens if t["kind"] == "number") or \
        any("e" in t["key"] for t in target_tokens if t["kind"] == "number")
    findings = []
    seen = set()
    for token in target_tokens:
        if token["kind"] != "number":
            continue
        number = token["number"]
        key = token["key"]
        if key in seen or number in pool_strings:
            continue
        if number == "10" and has_sci:
            continue
        # Bare small integers (0..10 without decimal or unit) often come from translated words or list markers.
        if re.match(r"^\d+$", number) and int(number) <= 10 and not token["unit"] and "e" not in key:
            continue
        try:
            val = float(number)
        except ValueError:
            continue
        if _value_matches(val, pool_values):
            continue
        if any(_value_matches(sv, pool_values) for sv in zh_scaled.get(number, ())):
            continue
        if token["unit"] == "%" and _value_matches(val / 100.0, pool_values):
            continue
        if _value_matches(val * 100.0, pool_values):
            continue
        seen.add(key)
        shown = token["raw"] or number
        findings.append({"kind": "number_added", "raw": shown, "level": "warn",
                         "message": "译文出现原文未见的数字 %s，请确认是否误增或改写" % shown})
    return findings


_COMPACT_SCALE_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*([KkMmBbTt])(?![A-Za-z0-9])")
_COMPACT_SCALE_VAL = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}


def _target_scaled_values(target_tokens, target_plain, zh_values):
    """All numeric magnitudes expressed in the target, including scale words (万/亿/million/1.5M) and full digits."""
    vals = list(zh_values)
    for t in target_tokens:
        if t["kind"] != "number":
            continue
        try:
            base = float(t["number"])
        except ValueError:
            continue
        if t.get("scale"):
            vals.append(base * MULTIPLIERS[t["scale"]])
        elif t.get("zh_scale"):
            vals.append(base * _ZH_SCALE_DICT[t["zh_scale"]])
        elif "e" in t["key"]:
            try:
                vals.append(base * (10.0 ** int(t["key"].split("e", 1)[1])))
            except ValueError:
                pass
        else:
            vals.append(base)
    for match in _COMPACT_SCALE_RE.finditer(target_plain):
        try:
            vals.append(float(match.group(1)) * _COMPACT_SCALE_VAL[match.group(2).lower()])
        except ValueError:
            pass
    return vals


def _sentence_swap_findings(source_text, target_text):
    """Catch equal-inventory cross-sentence number swaps on 1:1 sentence-aligned multi-sentence paragraphs."""
    if not source_text or not target_text:
        return []
    src_lang = guess_lang(source_text)
    tgt_lang = guess_lang(target_text)
    src_sents = split_sentences(prep(source_text), src_lang if src_lang in ("zh", "en") else None)
    tgt_sents = split_sentences(prep(target_text), tgt_lang if tgt_lang in ("zh", "en") else None)
    if len(src_sents) < 2 or len(src_sents) != len(tgt_sents):
        return []

    def sig_nums(text):
        out = {}
        for tok in extract(text, source_side=False):
            if tok["kind"] != "number":
                continue
            num = tok["number"]
            if not tok.get("unit") and "." not in num and "e" not in tok["key"] and re.match(r"^\d+$", num) and int(num) <= 10:
                continue
            out[tok["key"]] = tok["raw"]
        return out

    src_sets = [sig_nums(s) for s in src_sents]
    tgt_sets = [sig_nums(t) for t in tgt_sents]
    all_src = {k for d in src_sets for k in d}
    all_tgt = {k for d in tgt_sets for k in d}
    if len(all_src) < 2:
        return []
    findings = []
    seen = set()
    for idx, (smap, tmap) in enumerate(zip(src_sets, tgt_sets)):
        if not smap or not tmap:
            continue
        for key, raw in smap.items():
            if key in tmap or key not in all_tgt or key in seen:
                continue
            # Flag only when the aligned target sentence holds a different source-paragraph number from another sentence.
            foreign = [tk for tk in tmap if tk not in smap and tk in all_src]
            if foreign:
                seen.add(key)
                findings.append({"kind": "number_swap", "raw": raw, "level": "warn",
                                 "message": "句级数值错位：原文第 %d 句的 %s 未出现在对应译句中，疑似与他句数值对调"
                                            % (idx + 1, raw)})
    return findings


def compare(source_tokens, target_text, glossary_sources=(), source_text=None, glossary_targets=()):
    """Check that the protected tokens of the source appear in the target.

    Returns a list of findings {kind, raw, level, message}. `glossary_sources` are the source terms of
    the locked glossary found in this paragraph. An acronym or identifier that is one of them is left
    to the glossary check, which knows its locked translation.
    """
    findings = []
    covered = [term.lower() for term in glossary_sources]
    target = _fold_super(prep(target_text))
    target_plain = target.replace("^", "").replace("{", "").replace("}", "")
    target_tokens = extract(target_text, source_side=False)
    target_numbers = {}
    for token in target_tokens:
        if token["kind"] == "number":
            target_numbers[token["key"]] = target_numbers.get(token["key"], 0) + 1
    # Digits inside identifiers and labels of the target also count as present numbers.
    loose_numbers = set(re.findall(r"\d+(?:\.\d+)?", target_plain.replace(",", "")))
    zh_values = _zh_values(target_plain)
    target_nospace = re.sub(r"\s+", "", target)
    used = {}
    for token in source_tokens:
        kind = token["kind"]
        raw = token["raw"]
        if kind == "formula":
            if token["key"] not in target_nospace:
                findings.append({"kind": kind, "raw": raw, "level": "error",
                                 "message": "行内公式或 LaTeX 命令未原样保留"})
        elif kind == "link":
            if token["key"] not in target.lower():
                findings.append({"kind": kind, "raw": raw, "level": "error", "message": "链接或 DOI 缺失"})
        elif kind == "citation":
            style = token.get("style")
            if style == "author-year":
                paired = re.search(re.escape(token["name"]) + r"[^\d]{0,40}?" + re.escape(token["year"]) +
                                   r"(?![\da-z])", target, re.I)
                if token["year"] not in target:
                    findings.append({"kind": kind, "raw": raw, "level": "error",
                                     "message": "引用年份 %s 缺失" % token["year"]})
                elif not paired:
                    findings.append({"kind": kind, "raw": raw, "level": "error",
                                     "message": "引用 %s %s 缺失（作者姓名须保留原文拼写）"
                                                % (token["name"], token["year"])})
            else:
                key = token["key"]
                forms = ("[" + key + "]", "^" + key, "^{" + key + "}")
                if not any(form in target_nospace for form in forms):
                    findings.append({"kind": kind, "raw": raw, "level": "error",
                                     "message": "文献引用标记缺失"})
        elif kind == "ref":
            missing = [label for label in token["labels"] if not _has_label(target, token["cls"], label)]
            if missing:
                findings.append({"kind": kind, "raw": raw, "level": "error",
                                 "message": "图/表/公式/章节编号缺失：" + "、".join(missing)})
        elif kind == "number":
            key = token["key"]
            number = token["number"]
            scale_word = token.get("scale") or token.get("zh_scale")
            if scale_word:
                # Magnitude-bound check: never let bare "150" satisfy "150万" or bare "1.5" satisfy "1.5 million".
                mult = MULTIPLIERS[token["scale"]] if token.get("scale") else _ZH_SCALE_DICT[token["zh_scale"]]
                value = float(number) * mult
                scaled_vals = _target_scaled_values(target_tokens, target_plain, zh_values)
                present = any(abs(v - value) <= 1e-6 * max(1.0, value) for v in scaled_vals) or \
                    ("%g" % value) in loose_numbers
                if not present:
                    shown = "%s%s" % (number, token["zh_scale"]) if token.get("zh_scale") else "%s %s" % (number, token["scale"])
                    findings.append({"kind": kind, "raw": shown, "level": "error",
                                     "message": "数字量级 %s 缺失或被改动（注意万/亿/million 等量级词）" % shown})
                    continue
            else:
                count = used.get(key, 0)
                present = target_numbers.get(key, 0) > count
                if present:
                    used[key] = count + 1
                elif key in target_numbers or ("e" not in key and number in loose_numbers):
                    # The same value appears fewer times, or inside another token. A power of ten is not
                    # accepted this way: 3 × 10^-5 is not kept by a "3" somewhere else in the paragraph.
                    present = True
                if not present and re.match(r"^\d+$", number) and int(number) <= 10 and not token["unit"] and \
                        "e" not in key:
                    en_word = next((w for w, v in _EN_WORD_NUMS.items() if v == int(number)), None)
                    present = any(c in target for c in ZH_DIGITS[int(number)]) or \
                        bool(en_word and re.search(r"\b%s\b" % en_word, target.lower()))
                if not present and "e" in key:
                    mantissa, exponent = key.split("e", 1)
                    present = bool(re.search(re.escape(mantissa) + r"\s*[x\u00d7*\u00b7]\s*10\s*\^?\s*\{?\(?" +
                                             re.escape(exponent), target))
                if not present:
                    shown = number if "e" not in key else "%s×10^%s" % tuple(key.split("e", 1))
                    findings.append({"kind": kind, "raw": raw, "level": "error",
                                     "message": "数字 %s 缺失或被改动" % shown})
                    continue
            if token["sign"] and not re.search(r"-\s*" + re.escape(number), target) and "负" not in target:
                findings.append({"kind": kind, "raw": raw, "level": "error",
                                 "message": "%s 前的负号缺失" % number})
            unit = token["unit"]
            if unit:
                aliases = [unit] + [alias for alias in UNITS.get(unit, "").split("|") if alias]
                if unit in ZH_UNITS_MAP:
                    aliases += [alias for alias in ZH_UNITS_MAP[unit].split("|") if alias]
                base = re.match(r"^(%s)" % _UNIT_ALT, unit)
                if base and base.group(1) != unit:
                    aliases += [base.group(1)] + [a for a in UNITS.get(base.group(1), "").split("|") if a]
                if not _unit_beside_number(number, aliases, target):
                    findings.append({"kind": "unit", "raw": raw, "level": "warn",
                                     "message": "单位 %s 未在译文中找到" % unit})
        elif kind == "ident":
            if raw in target or raw.lower() in target.lower():
                continue
            if raw in DIMENSION_WORDS and DIMENSION_WORDS[raw] in target:
                continue
            if raw.lower() in covered:
                continue
            findings.append({"kind": kind, "raw": raw, "level": "warn",
                             "message": "化学式或代号 %s 未原样保留" % raw})
        elif kind == "acronym":
            base = token["key"]
            if base in target or base.lower() in target.lower():
                continue
            if base.lower() in covered:
                continue                  # the locked glossary decides how this term is rendered
            findings.append({"kind": kind, "raw": raw, "level": "warn",
                             "message": "缩写 %s 未保留" % base})
    findings.extend(_added_number_findings(source_tokens, target_tokens, target_plain, source_text, glossary_targets))
    findings.extend(_sentence_swap_findings(source_text, target_text))
    return findings


ZH_NEGATION_CUES = (
    (r"不(?!超过|大于|高于|小于|少于|低于|仅|只|过)|未|无(?!论)|(?<!而)非(?!常)|没有|无法|不能|缺乏|缺少|难以|尚未",
     r"\bnot\b|n't\b|\bno\b|\bnone\b|\bnever\b|\bneither\b|\bnor\b|\bwithout\b|\bcannot\b|\bfail|\bunable\b|\black|\bnon-|\babsent\b|\binsufficient\b|\bhardly\b|\bbarely\b|\binvalid\b|\bfree\b|\brather than\b|\binstead of\b",
     "negation"),
    (r"(?<!不)仅|(?<!不)只|唯一|单纯", r"\bonly\b|\bsolely\b|\bexclusively\b|\bmerely\b|\bunique|\bsingle\b", "restriction"),
    (r"除非|除了", r"\bunless\b|\bexcept\b|\bother than\b|\bapart from\b|\bexcluding\b|\bbesides\b", "exception"),
    (r"至少|不少于|不低于|不小于", r"\bat least\b|\bno less than\b|\bnot less than\b|\bminimum\b|\bmin\.?\b|>=|\u2265", "lower bound"),
    (r"至多|最多|不超过|不大于|不高于|高达", r"\bat most\b|\bno more than\b|\bnot more than\b|\bup to\b|\bmaximum\b|\bmax\.?\b|<=|\u2264", "upper bound"),
    (r"(?<!不)小于|(?<!不)少于|(?<!不)低于|不足", r"\bless than\b|\bfewer than\b|\blower than\b|\bsmaller than\b|\bbelow\b|\bunder\b|<", "less than"),
    (r"(?<!不)大于|(?<!不)多于|(?<!不)高于|(?<!不)超过", r"\bmore than\b|\bgreater than\b|\bhigher than\b|\blarger than\b|\bexceed|\babove\b|\bover\b|>", "more than"),
    (r"分别|依次", r"\brespectively\b|\bsequentially\b|\bseparately\b|\bin turn\b", "respectively"),
    (r"前者", r"\bformer\b|\bfirst\b|\bprevious\b", "former_referent"),
    (r"后者", r"\blatter\b|\bsecond\b", "latter_referent"),
    (r"而不是|而非", r"\brather than\b|\binstead of\b|\bas opposed to\b|\bnot\b", "contrast_choice"),
    (r"相比之下|反之|另一方面", r"\bin contrast\b|\bby contrast\b|\bconversely\b|\bon the other hand\b|\bwhereas\b|\bwhile\b", "contrast"),
)


def _cue_kept(alternatives, text):
    return any(word and word in text for word in alternatives.split("|"))


_EN_TENTATIVE_RE = re.compile(
    r"\b(?:may|might|could|possibly|perhaps|suggest(?:s|ed|ing)?|appear(?:s|ed)?\s+to|seem(?:s|ed)?\s+to)\b", re.I)
_EN_STRONG_CERT_RE = re.compile(
    r"\b(?:prov(?:e|es|ed|en)|demonstrat(?:e|es|ed)|confirm(?:s|ed)?|establish(?:es|ed)?|"
    r"guarante(?:e|es|ed)|definitely|certainly|necessarily|inevitably)\b", re.I)
_ZH_INFLATE_CERT_RE = re.compile(r"确凿证明|证明了?|证实了?|必然|必定|肯定会|毫无疑问")
_EN_DOUBLE_NEG_RE = re.compile(r"\bcannot\s+(?:rule\s+out|exclude|dismiss)\b|\bcan\s+not\s+(?:rule\s+out|exclude|dismiss)\b", re.I)
_ZH_DOUBLE_NEG_KEEP_RE = re.compile(r"(?:无法|不能|难以|不可|尚不能|不能完全|不|未)[^，。；;]{0,6}排除")
_ZH_DOUBLE_NEG_SRC_RE = re.compile(r"(?:无法|不能|难以|尚不能|不能完全)\s*排除")
_EN_NEG_BEFORE_RE = re.compile(r"\b(?:not|cannot|can't|unable\s+to|fail(?:s|ed)?\s+to|never|hardly)\b[^.;,]{0,24}\b(?:rule\s+out|eliminat|exclud|dismiss)", re.I)
_EN_DOUBLE_NEG_FLIP_RE = re.compile(r"\b(?:rules?\s+out|ruled\s+out|eliminat(?:e|es|ed)|exclud(?:e|es|ed)|dismiss(?:es|ed)?)\b", re.I)
_ZH_TENTATIVE_SRC_RE = re.compile(r"可能|或许|也许|似乎|提示|推测|有望")
_ZH_STRONG_SRC_RE = re.compile(r"确凿证明|证实|必然|必定|毫无疑问")
_EN_INFLATE_CERT_RE = re.compile(
    r"\b(?:conclusively\s+prov(?:e|es|ed)|undoubtedly|certainly\s+prov(?:e|es|ed)|"
    r"definitely\s+prov(?:e|es|ed)|unequivocally\s+prov(?:e|es|ed)|inevitably)\b", re.I)
_EN_FOLD_INCREASE_RE = re.compile(
    r"\b(?:increas(?:ed?|ing)|enhanc(?:ed?|ing)|improv(?:ed?|ing)|ris(?:e|es|en|ing)|grew|grow(?:s|ing)?)\b"
    r"[^.;]{0,45}?\b(\d+(?:\.\d+)?)\s*-\s*fold\b", re.I)
_EN_CELL_NEG_RE = re.compile(r"\b(?:no|not|without|none|zero)\b|-free\b", re.I)
_ZH_CELL_NEG_RE = re.compile(r"[无不免零未非没]")


def _respectively_order_issue(src, tgt):
    """Check whether a sentence with 'respectively' reversed the order of its paired numbers."""
    if not re.search(r"\brespectively\b", src, re.I):
        return None
    nums = []
    for m in re.finditer(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)(?![A-Za-z0-9.])", src):
        n = m.group(1)
        if n not in nums:
            nums.append(n)
    if len(nums) < 2:
        return None
    # Check the last 2 distinct numeric tokens right before 'respectively' (the paired values).
    pos = [(n, tgt.find(n)) for n in nums[-2:]]
    if pos[0][1] >= 0 and pos[1][1] >= 0 and pos[0][1] > pos[1][1]:
        return {"kind": "logic", "raw": "%s / %s" % (pos[0][0], pos[1][0]), "level": "warn",
                "cue": "respectively",
                "message": "含 respectively 的句子中数字 %s 与 %s 的顺序在译文中倒置，请核对分别对应关系"
                           % (pos[0][0], pos[1][0])}
    return None


def _table_cell_negation_findings(source, target, zh_to_en):
    """Detect dropped negation/free qualifiers inside short multi-line or pipe-delimited table headers."""
    if zh_to_en:
        return []
    src_lines = [ln.strip() for ln in source.splitlines() if ln.strip()]
    if not src_lines:
        return []
    has_pipe_header = "|" in src_lines[0] and src_lines[0].count("|") >= 2
    if len(src_lines) < 3 and not has_pipe_header:
        return []
    src_cells = [c.strip() for c in src_lines[0].split("|") if c.strip()] if has_pipe_header else src_lines
    neg_lines = [ln for ln in src_cells if len(ln) <= 45 and _EN_CELL_NEG_RE.search(ln)]
    if len(neg_lines) < 2:
        return []
    tgt_lines = [ln.strip() for ln in target.splitlines() if ln.strip()]
    if tgt_lines and "|" in tgt_lines[0]:
        cells = [c.strip() for c in tgt_lines[0].split("|") if c.strip()]
    else:
        cells = tgt_lines[: max(len(src_cells), len(neg_lines) + 2)]
    tgt_neg_cells = sum(1 for c in cells if _ZH_CELL_NEG_RE.search(c))
    if tgt_neg_cells < len(neg_lines):
        sample = " / ".join(neg_lines[:3])
        return [{"kind": "logic", "raw": sample[:60], "level": "warn", "cue": "negation",
                 "message": "表头或分项中的否定/免除限定（原文 %d 处，如 %s）在译文中仅见 %d 处，请核对是否漏译“无/免/不”"
                            % (len(neg_lines), sample[:40], tgt_neg_cells)}]
    return []


def negation_findings(source_text, target_text, target_lang="zh"):
    """Cues of negation, limits, hedging and logic in the source that have no counterpart in the target.

    Supports both EN->ZH and ZH->EN. When sentence counts match (or via DP alignment when they differ),
    a cue is kept only by a counterpart in the aligned sentence pair.
    """
    findings = []
    source = prep(source_text)
    target = prep(target_text)
    zh_to_en = (target_lang == "en")
    source_sentences = split_sentences(source, "zh" if zh_to_en else "en") or [source]
    target_sentences = split_sentences(target, "en" if zh_to_en else "zh") or [target]
    src_lines = [ln.strip() for ln in source.splitlines() if ln.strip()]
    tgt_lines = [ln.strip() for ln in target.splitlines() if ln.strip()]
    short_multiline = len(src_lines) >= 3 and sum(1 for ln in src_lines if len(ln) <= 60) >= 3
    has_pipe_header = bool(src_lines and src_lines[0].count("|") >= 2)
    if short_multiline and len(src_lines) == len(tgt_lines):
        pairs = list(zip(src_lines, tgt_lines))
        if has_pipe_header:
            findings.extend(_table_cell_negation_findings(source, target, zh_to_en))
    elif len(source_sentences) == len(target_sentences):
        pairs = list(zip(source_sentences, target_sentences))
        if short_multiline or has_pipe_header:
            findings.extend(_table_cell_negation_findings(source, target, zh_to_en))
    elif len(source_sentences) >= 2 and len(target_sentences) >= 2:
        aligned = aligner.align(source_sentences, target_sentences)
        pairs = []
        for bead in aligned.get("beads") or []:
            if not bead["src"]:
                continue
            sep_s = "" if zh_to_en else " "
            sep_t = " " if zh_to_en else ""
            src_piece = sep_s.join(source_sentences[i - 1] for i in bead["src"])
            tgt_piece = sep_t.join(target_sentences[j - 1] for j in bead["tgt"])
            pairs.append((src_piece, tgt_piece))
        if not pairs:
            pairs = [(source, target)]
        if short_multiline or has_pipe_header:
            findings.extend(_table_cell_negation_findings(source, target, zh_to_en))
    else:
        pairs = [(source, target)]
        if short_multiline or has_pipe_header:
            findings.extend(_table_cell_negation_findings(source, target, zh_to_en))
    seen = set()
    for src, tgt in pairs:
        if zh_to_en:
            tgt_low = tgt.lower()
            for zh_pat, en_pat, name in ZH_NEGATION_CUES:
                hits = re.findall(zh_pat, src)
                if not hits or re.search(en_pat, tgt_low):
                    continue
                raw = "/".join(sorted(set(h.strip() for h in hits if h.strip())))[:60]
                if (name, raw) in seen:
                    continue
                seen.add((name, raw))
                findings.append({"kind": "logic", "raw": raw, "level": "warn", "cue": name,
                                 "message": "原文的%s表达在译文中没有找到常见的对应说法" % CUE_LABEL.get(name, name)})
            # ZH->EN double-negation polarity flip check (e.g. "无法排除" -> "rules out").
            zdn = _ZH_DOUBLE_NEG_SRC_RE.findall(src)
            if zdn and _EN_DOUBLE_NEG_FLIP_RE.search(tgt_low) and not _EN_NEG_BEFORE_RE.search(tgt_low):
                raw = "/".join(sorted(set(zdn)))[:60]
                if ("double_negation", raw) not in seen:
                    seen.add(("double_negation", raw))
                    findings.append({"kind": "logic", "raw": raw, "level": "warn", "cue": "double_negation",
                                     "message": "原文含双重否定（%s），英文译文疑似将极性翻转为肯定排除" % raw})
            # ZH->EN hedge inflation check (e.g. "可能/提示" -> "conclusively proves").
            zt = _ZH_TENTATIVE_SRC_RE.findall(src)
            if zt and not _ZH_STRONG_SRC_RE.search(src) and _EN_INFLATE_CERT_RE.search(tgt_low):
                raw = "/".join(sorted(set(zt)))[:60]
                if ("hedge_inflation", raw) not in seen:
                    seen.add(("hedge_inflation", raw))
                    findings.append({"kind": "logic", "raw": raw, "level": "warn", "cue": "hedge_inflation",
                                     "message": "原文为推测/缓和表述（%s），英文译文出现强断言词，请确认是否拔高论断强度" % raw})
        else:
            low = src.lower()
            for pattern, zh, name in NEGATION_CUES:
                hits = re.findall(pattern, low)
                if not hits or _cue_kept(zh, tgt):
                    continue
                raw = "/".join(sorted(set(h.strip() for h in hits if h.strip())))[:60]
                if (name, raw) in seen:
                    continue
                seen.add((name, raw))
                findings.append({"kind": "logic", "raw": raw, "level": "warn", "cue": name,
                                 "message": "原文的%s表达在译文中没有找到常见的对应说法" % CUE_LABEL.get(name, name)})
            # Hedge inflation: tentative source claim upgraded into strong certainty wording in Chinese.
            t_hits = _EN_TENTATIVE_RE.findall(src)
            if t_hits and not _EN_STRONG_CERT_RE.search(src) and _ZH_INFLATE_CERT_RE.search(tgt):
                raw = "/".join(sorted(set(h.strip().lower() for h in t_hits)))[:60]
                if ("hedge_inflation", raw) not in seen:
                    seen.add(("hedge_inflation", raw))
                    findings.append({"kind": "logic", "raw": raw, "level": "warn", "cue": "hedge_inflation",
                                     "message": "原文为推测/缓和表述（%s），译文出现强断言词，请确认是否过度拔高论断强度" % raw})
            # Double-negation polarity check (e.g. 'cannot rule out' flipped to '已彻底排除').
            dn_hits = _EN_DOUBLE_NEG_RE.findall(src)
            if dn_hits and not _ZH_DOUBLE_NEG_KEEP_RE.search(tgt):
                raw = "/".join(sorted(set(h.strip().lower() for h in dn_hits)))[:60]
                if ("double_negation", raw) not in seen:
                    seen.add(("double_negation", raw))
                    findings.append({"kind": "logic", "raw": raw, "level": "warn", "cue": "double_negation",
                                     "message": "原文含双重否定（%s），译文疑似将极性翻转为相反结论" % raw})
            # Fold-change wording ambiguity ("increased by 1.8-fold" -> ambiguous "提高了 1.8 倍").
            for fm in _EN_FOLD_INCREASE_RE.finditer(src):
                num_s = fm.group(1)
                if re.search(r"(?:提高|增加|增强|提升|放大|增长)了?\s*(?:约\s*)?" + re.escape(num_s) + r"\s*倍", tgt) and \
                        not re.search(r"(?:提高至|增至|提升至|放大至|达到|为原来的|约)\s*" + re.escape(num_s) + r"\s*倍", tgt):
                    if ("fold_change", num_s) not in seen:
                        seen.add(("fold_change", num_s))
                        findings.append({"kind": "logic", "raw": num_s + "-fold", "level": "warn", "cue": "fold_change",
                                         "message": "原文“%s-fold”译为“提高/增加 %s 倍”易生歧义（+N倍 vs 至N倍），建议改作“提高至 %s 倍”或“为原来的 %s 倍”"
                                                    % (num_s, num_s, num_s, num_s)})
            resp_issue = _respectively_order_issue(src, tgt)
            if resp_issue and ("respectively_order", resp_issue["raw"]) not in seen:
                seen.add(("respectively_order", resp_issue["raw"]))
                findings.append(resp_issue)
    return findings


def summary(tokens, limit=12):
    """A short list of the protected tokens of a paragraph, for the translator to see."""
    seen = []
    for token in tokens:
        if token["kind"] in ("acronym",):
            continue
        raw = token["raw"]
        if raw not in seen:
            seen.append(raw)
    if len(seen) > limit:
        return seen[:limit] + ["+%d" % (len(seen) - limit)]
    return seen


# ===========================================================================
# verify: per-paragraph checks, metrics, fix and review lists
# ===========================================================================

_LATIN_RUN_RE = re.compile(r"(?:[A-Za-z][A-Za-z'\-]*[\s,;:]+){4,}[A-Za-z][A-Za-z'\-]*")
_INTERVAL_RE = re.compile(r"[\[(]\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*[\])]")


def _issue(level, kind, message, raw="", cue=None):
    issue = {"level": level, "kind": kind, "message": message, "raw": raw}
    if cue:
        issue["cue"] = cue
    return issue


def _mask_spaces(match):
    return " " * (match.end() - match.start())


def _bracket_balance(source, target):
    """Warn when ASCII or CJK brackets are unbalanced in the target while balanced in the source."""
    def clean(text):
        text = _LATEX_RE.sub("", text)
        return _INTERVAL_RE.sub("", text)

    src = clean(source)
    tgt = clean(target)
    issues = []
    src_round_ok = (src.count("(") == src.count(")")) and (src.count("（") == src.count("）"))
    if src_round_ok:
        total_open = tgt.count("(") + tgt.count("（")
        total_close = tgt.count(")") + tgt.count("）")
        if total_open != total_close:
            issues.append(_issue("warn", "bracket_balance",
                                 "译文圆括号不成对（开 %d、闭 %d），请检查是否漏写括号" % (total_open, total_close)))
        elif tgt.count("(") != tgt.count(")") or tgt.count("（") != tgt.count("）"):
            issues.append(_issue("warn", "bracket_balance",
                                 "译文中英文圆括号混用或不成对，请统一为成对的中文或英文括号"))
    if src.count("[") == src.count("]") and tgt.count("[") != tgt.count("]"):
        issues.append(_issue("warn", "bracket_balance",
                             "译文方括号不成对（[ %d、] %d），请检查引用或括号标记" % (tgt.count("["), tgt.count("]"))))
    return issues


def _residue(source, target, target_lang, glossary_sources=()):
    issues = []
    if target_lang == "zh":
        masked = _LATEX_RE.sub(_mask_spaces, target)
        masked = _URL_RE.sub(_mask_spaces, masked)
        for term in sorted((t for t in glossary_sources if t and len(t) >= 3), key=len, reverse=True):
            masked = re.sub(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", _mask_spaces, masked, flags=re.I)
        longest = 0
        sample = ""
        for match in _LATIN_RUN_RE.finditer(masked):
            run = match.group(0)
            count = len(words(run))
            # A run that is a list of names with years is a citation, not untranslated text.
            if re.search(r"(?:19|20)\d{2}", target[match.start():match.end() + 8]) and \
                    re.search(r"et al|and|&", run):
                continue
            if count > longest:
                longest = count
                sample = run
        if longest >= 9:
            issues.append(_issue("error", "residue", "连续 %d 个原文单词未翻译" % longest, sample[:60]))
        elif longest >= 5:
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


def _duplicate_sentences(source_sentences, target_sentences):
    """Catch accidental adjacent duplicate sentences (e.g. model appending a revised copy in fix_NN.txt)."""
    if len(target_sentences) < 2 or len(target_sentences) <= len(source_sentences):
        return []
    issues = []
    for idx in range(len(target_sentences) - 1):
        c1 = re.sub(r"[\s\W_]+", "", target_sentences[idx].lower())
        c2 = re.sub(r"[\s\W_]+", "", target_sentences[idx + 1].lower())
        if len(c1) < 12 or len(c2) < 12:
            continue
        if difflib.SequenceMatcher(None, c1, c2).ratio() >= 0.70:
            issues.append(_issue(
                "warn", "duplicate_sentence",
                "译文第 %d、%d 句高度重复，疑似修订或生成时多写了一句重复译文，请合并删去多余一句"
                % (idx + 1, idx + 2)))
    return issues


def check_segment(segment, translation, matcher, target_lang, notes=None, key_acronyms=None, seen_brackets=None):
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
    bracket_changes = []
    if matcher is not None and seen_brackets is not None:
        translation, bracket_changes = strip_repeated_brackets(
            matcher.entries, source, translation, seen_brackets, target_lang)
    new_text, term_results, changes = enforce(matcher.entries, source, translation, matcher) \
        if matcher is not None else (translation, [], [])
    result["translation"] = new_text
    result["terms"] = term_results
    result["changes"] = changes + bracket_changes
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
    tokens = extract(source)
    covered = [term["source"] for term in term_results]
    glossary_targets = [term["target"] for term in term_results]
    findings = [f for f in compare(tokens, new_text, covered, source_text=source,
                                              glossary_targets=glossary_targets)
                if f["kind"] != "acronym" or key_acronyms is None or f["raw"].rstrip("s") in key_acronyms]
    counted = [t for t in tokens if t["kind"] not in ("acronym",)]
    lost = {}
    for finding in findings:
        if finding["kind"] not in ("unit", "number_added", "number_swap"):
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
    src_lang = guess_lang(source)
    if (src_lang == "en" and target_lang == "zh") or (src_lang == "zh" and target_lang == "en"):
        for finding in negation_findings(source, new_text, target_lang):
            result["issues"].append(_issue(finding["level"], finding["kind"], finding["message"], finding["raw"],
                                           finding.get("cue")))
    result["issues"].extend(_residue(source, new_text, target_lang, covered))
    result["issues"].extend(_bracket_balance(source, new_text))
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
        result["issues"].extend(_duplicate_sentences(source_sentences, target_sentences))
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
    matcher = Matcher(entries) if entries else None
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
    seen_brackets = set()
    for segment in segments:
        in_scope = segment.get("translate") and (scope is None or segment["id"] in scope)
        if not in_scope:
            continue
        results.append(check_segment(segment, translations.get(segment["id"]), matcher, target_lang,
                                     notes.get(segment["id"]), key_acronyms, seen_brackets))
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
_WARN_RANK = {"unit": 1, "number_added": 1, "term_count": 1, "sentences": 2, "length": 2,
              "bracket_balance": 2, "residue": 3, "ident": 4, "acronym": 4}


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


_HIGH_RISK_CUE_RE = re.compile(
    r"\b(?:respectively|fold|unless|only|not|never|cannot|without|at\s+least|at\s+most|"
    r"approximately|about|former|latter|whereas|however|despite)\b|"
    r"分别|无法排除|不能排除|至少|至多|不超过|前者|后者|然而|尽管", re.I)


def high_risk_paragraphs(segments, report, limit=3):
    """Select up to `limit` translated paragraphs with highest factual/logic risk for blind back-translation."""
    by_id = {s["id"]: s for s in segments}
    scored = []
    for r in report.get("results") or []:
        if r.get("state") in ("missing", "verbatim"):
            continue
        seg = by_id.get(r["id"])
        if not seg or seg.get("kind") not in ("paragraph", "table", "caption"):
            continue
        prot = (r.get("protected") or {}).get("total") or 0
        cues = len(_HIGH_RISK_CUE_RE.findall(seg.get("text") or ""))
        warns = sum(1 for i in r.get("issues") or [] if i.get("level") == "warn" and not i.get("acknowledged"))
        abstract_bonus = 4 if seg.get("role") == "abstract" else 0
        score = prot + 2 * cues + 3 * warns + abstract_bonus
        if score >= 5:
            reasons = []
            if seg.get("role") == "abstract":
                reasons.append("摘要")
            if prot:
                reasons.append("保留项 %d" % prot)
            if cues:
                reasons.append("逻辑/倍比词 %d" % cues)
            if warns:
                reasons.append("提示 %d" % warns)
            scored.append((score, r["id"], "、".join(reasons)))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [{"id": sid, "score": sc, "reason": reason} for sc, sid, reason in scored[:limit]]
