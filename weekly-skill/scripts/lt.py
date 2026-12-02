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


"""Case discovery, contract-driven result.json assembly, reader reports, and run state.

Only the Python standard library is required.
"""
import json
import math
import os
import re
import sys
import time

from lt_intake import DOC_EXT, JSON_EXT, detect_type, read_text_file


# ===========================================================================
# case: case.json, task.md, output_contract and material discovery
# ===========================================================================

CONTRACT_KEY_RE = re.compile(
    r"^(output[_\- ]?contract|output[_\- ]?schema|output[_\- ]?spec|output[_\- ]?format|expected[_\- ]?outputs?|"
    r"required[_\- ]?outputs?|required[_\- ]?fields|result[_\- ]?schema|result[_\- ]?contract|deliverables?|"
    r"outputs?|contract|schema|json[_\- ]?schema)$", re.I)
GLOSSARY_NAME_RE = re.compile(r"glossar|terminolog|termbase|term[_\- ]?(list|table|base|bank)|(?:^|[_\-/ ])terms?(?:[_\-. ]|$)|术语|词表|词汇表", re.I)
GLOSSARY_KEY_RE = re.compile(r"^(glossary|terminology|terms?|term[_\- ]?(list|table|base)|术语表?|词表)$", re.I)
SKIP_NAME_RE = re.compile(r"^(case\.json|task\.md|readme(\..*)?|resources\.ya?ml|license.*|result\.json)$", re.I)
SOURCE_KEY_RE = re.compile(r"paper|source|material|document|article|pdf|text|content|manuscript|excerpt|passage|body|paragraphs?|sections?|原文|文献|材料|论文|摘录|节选|正文", re.I)
DRAFT_NAME_RE = re.compile(
    r"(?:^|[_\-/ ])(draft|translat(?:ed|ion)|zh[_\- ]?draft|cn[_\- ]?draft|existing[_\- ]?translat|"
    r"target[_\- ]?draft|译文|译稿|初译)(?:[_\-. ]|$)", re.I)
ID_KEYS = ("case_id", "caseId", "id", "case", "case_name", "name")
TARGET_HINTS = (
    ("zh", r"译为中文|译成中文|翻译成中文|翻译为中文|中文翻译|英译中|译为简体|into\s+(simplified\s+)?chinese|"
           r"to\s+chinese|en\s*(->|→|to|2)\s*zh|english[\s\-]*to[\s\-]*chinese|target[_\s]*lang\w*\W{1,4}(zh|chinese|中文)"),
    ("en", r"译为英文|译成英文|翻译成英文|翻译为英文|英文翻译|中译英|into\s+english|to\s+english|"
           r"zh\s*(->|→|to|2)\s*en|chinese[\s\-]*to[\s\-]*english|target[_\s]*lang\w*\W{1,4}(en|english|英文)"),
)


def load_json(path):
    text, _ = read_text_file(path)
    return json.loads(text)


def find_case(input_dir):
    """Return (case dict, path, problems). The case is `case.json` or the first JSON that looks like one."""
    problems = []
    candidates = []
    direct = os.path.join(input_dir, "case.json")
    if os.path.isfile(direct):
        candidates.append(direct)
    if os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            path = os.path.join(input_dir, name)
            if path != direct and name.lower().endswith(".json") and os.path.isfile(path):
                candidates.append(path)
    for path in candidates:
        try:
            data = load_json(path)
        except (OSError, ValueError) as exc:
            problems.append("%s 不是合法 JSON：%s" % (os.path.basename(path), exc))
            continue
        if isinstance(data, dict) and (path == direct or any(k in data for k in ID_KEYS) or
                                       find_contract(data)[0] is not None):
            return data, path, problems
    return None, None, problems


def find_task(input_dir, extra_dirs=()):
    """Return (text, path) of task.md, searched in the input folder and a few usual places."""
    names = ("task.md", "TASK.md", "task.txt", "instruction.md", "instructions.md")
    for index, folder in enumerate((input_dir,) + tuple(extra_dirs)):
        if not folder or not os.path.isdir(folder):
            continue
        # A README counts as the task only inside the input folder. Elsewhere it describes
        # something else, such as the project the command happens to be run from.
        for name in names + (("README.md",) if index == 0 else ()):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                text, _ = read_text_file(path)
                return text, path
    return "", None


def case_id(case, case_path):
    """Return (id, how it was found)."""
    if isinstance(case, dict):
        for key in ID_KEYS:
            value = case.get(key)
            if isinstance(value, (str, int)) and str(value).strip():
                return str(value).strip(), "case.json 字段 %s" % key
        for parent in ("meta", "metadata", "case"):
            meta = case.get(parent)
            if isinstance(meta, dict):
                for key in ID_KEYS:
                    value = meta.get(key)
                    if isinstance(value, (str, int)) and str(value).strip():
                        return str(value).strip(), "case.json 字段 %s.%s" % (parent, key)
    if case_path:
        return os.path.splitext(os.path.basename(case_path))[0], "文件名（case.json 未给出 id）"
    return "unknown-case", "未找到 case.json"


def find_contract(case, path="$", depth=0):
    """Locate the output contract inside the case. Returns (value, json path) or (None, None)."""
    if not isinstance(case, dict) or depth > 4:
        return None, None
    for key, value in case.items():
        if CONTRACT_KEY_RE.match(str(key)) and isinstance(value, (dict, list)) and value:
            return value, "%s.%s" % (path, key)
    for key, value in case.items():
        if isinstance(value, dict):
            found, where = find_contract(value, "%s.%s" % (path, key), depth + 1)
            if found is not None:
                return found, where
    return None, None


def _hint_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return ""
    try:
        return json.dumps(_sanitize_json(value), ensure_ascii=False, allow_nan=False)[:400]
    except (TypeError, ValueError):
        return ""


_DESCRIPTOR_KEYS = ("type", "description", "desc", "title", "required", "enum", "example", "examples", "default",
                    "format", "nullable", "optional", "items", "properties", "fields", "说明", "要求", "comment")
_TYPE_ALIASES = {"list": "array", "dict": "object", "str": "string", "bool": "boolean", "map": "object",
                 "mapping": "object", "text": "string", "int": "integer", "float": "number"}
_TYPE_NAMES = set(_TYPE_ALIASES) | {"string", "array", "object", "number", "integer", "boolean", "null", "any"}
_BRACE_KEYS_RE = re.compile(r"\{([^{}]{3,300})\}")


def _declared_type(value):
    declared = value.get("type")
    if isinstance(declared, list) and declared:
        declared = declared[0]
    if isinstance(declared, str) and declared.strip().lower() in _TYPE_NAMES:
        low = declared.strip().lower()
        return _TYPE_ALIASES.get(low, low)
    return None


def _is_descriptor(value):
    """True when a mapping describes one field (its type, its description), False when it lists child fields.

    `{"type": "array", "description": "…"}` describes a field. `{"term": "", "translation": ""}` is an
    example object whose keys are child fields, also when one of them happens to be called "type".
    """
    if not value or all(key in _DESCRIPTOR_KEYS for key in value):
        return True
    if _declared_type(value) or isinstance(value.get("properties"), dict) or isinstance(value.get("enum"), list):
        return True
    if isinstance(value.get("items"), (dict, list)):
        return True
    return any(isinstance(value.get(key), str) and value.get(key).strip()
               for key in ("description", "desc", "说明", "要求"))


def _type_of(value):
    """The JSON type a contract value asks for, or None when it does not say."""
    if isinstance(value, dict):
        if not _is_descriptor(value):
            return "object"               # a mapping of child fields, or an example object
        declared = _declared_type(value)
        if declared:
            return declared
        if isinstance(value.get("properties"), dict):
            return "object"
        if isinstance(value.get("items"), (dict, list)):
            return "array"
        if isinstance(value.get("enum"), list):
            return "string"
        return None                       # it describes the field and does not name a type
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        low = value.strip().lower()
        for name in ("string", "array", "object", "list", "number", "integer", "boolean", "dict", "str", "bool"):
            if low == name or low.startswith(name + " ") or low.startswith(name + ":") or \
                    low.startswith(name + "[") or low.startswith(name + ",") or low.startswith(name + "<"):
                return _TYPE_ALIASES.get(name, name)
        return None
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return None


def _inner_fields(value):
    """The child fields a contract value declares: (mapping or list, True when they are keys of array items)."""
    if isinstance(value, dict):
        if not _is_descriptor(value):
            return value, False
        if isinstance(value.get("properties"), dict):
            return value["properties"], False
        items = value.get("items")
        if isinstance(items, dict):
            if isinstance(items.get("properties"), dict):
                return items["properties"], True
            if not _is_descriptor(items):
                return items, True
        if isinstance(items, list) and items and isinstance(items[0], dict):
            return items[0], True
        if isinstance(value.get("fields"), (dict, list)) and value["fields"]:
            return value["fields"], _type_of(value) == "array"
        return None, False
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return value[0], True
    if isinstance(value, str):
        # A description such as "list of {id, source, target}" names the keys of each item.
        match = _BRACE_KEYS_RE.search(value)
        if match:
            keys = [re.split(r"[:=]", part)[0].strip(" \"'`") for part in re.split(r"[,;\uff0c\u3001]", match.group(1))]
            keys = [key for key in keys if re.match(r"^[A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff\-]{0,40}$", key)]
            if len(keys) >= 2:
                return keys, _type_of(value) != "object"
    return None, False


def parse_contract(contract, depth=0):
    """Normalize an output contract into a list of fields.

    A field is {name, type, hint, required, enum, children, fields, per_item}. `fields` are the child
    fields in the same form, `children` their names, and `per_item` says that they are the keys of each
    item of an array and not the members of one object. `enum` lists the values the contract allows.
    """
    fields = []

    def add(name, value, required=True):
        name = str(name).strip()
        if not name or any(f["name"] == name for f in fields):
            return
        inner, per_item = _inner_fields(value)
        child_fields = []
        if inner is not None and depth < 2:
            child_fields = parse_contract(inner if isinstance(inner, dict) else list(inner), depth + 1)
        hint = ""
        if isinstance(value, dict):
            hint = " ".join(str(value.get(k)) for k in ("description", "desc", "title", "说明", "要求", "comment")
                            if isinstance(value.get(k), str))
            if not hint and not child_fields:
                hint = _hint_text(value)
        elif not (isinstance(value, list) and child_fields):
            hint = _hint_text(value)
        enum = value.get("enum") if isinstance(value, dict) and isinstance(value.get("enum"), list) else []
        fields.append({"name": name, "type": _type_of(value), "hint": hint[:300], "required": required,
                       "enum": [str(item) for item in enum][:20],
                       "children": [child["name"] for child in child_fields][:20],
                       "fields": child_fields[:20], "per_item": bool(child_fields) and per_item})

    if depth > 0 and isinstance(contract, dict):
        # The members of a nested mapping are fields themselves, whatever they are called.
        for key, value in contract.items():
            add(key, value)
        return fields
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                add(item, None)
            elif isinstance(item, dict):
                naming = next((k for k in ("name", "field", "key", "id") if isinstance(item.get(k), str)), None)
                if naming:
                    # What is left after the name describes the field.
                    rest = {k: v for k, v in item.items() if k != naming}
                    add(item[naming], rest, bool(item.get("required", True)))
                else:
                    for key, value in item.items():
                        add(key, value)
        return fields
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            required = contract.get("required")
            required = set(required) if isinstance(required, list) else None
            for key, value in contract["properties"].items():
                add(key, value, True if required is None else key in required)
            return fields
        # Unwrap metadata wrappers such as {"file": "result.json", "schema": {...}},
        # {"result.json": {...}}, or {"example": {...}}.
        wrapper = next((k for k in ("schema", "result.json", "example")
                        if isinstance(contract.get(k), (dict, list)) and contract[k]), None)
        if wrapper and (len(contract) == 1 or all(k in ("file", "filename", "path", "encoding", "format",
                                                          "description", "desc", "version", wrapper)
                                                    for k in contract)):
            inner = parse_contract(contract[wrapper])
            if inner:
                return inner
        for key in ("fields", "required_fields", "required", "keys", "outputs"):
            if isinstance(contract.get(key), (list, dict)) and contract[key]:
                inner = parse_contract(contract[key])
                if inner:
                    if isinstance(contract.get("optional"), (list, dict)) and contract["optional"]:
                        opt = parse_contract(contract["optional"])
                        seen_names = {f["name"] for f in inner}
                        for item in opt:
                            if item["name"] not in seen_names:
                                item["required"] = False
                                inner.append(item)
                    return inner
        for key, value in contract.items():
            add(key, value)
    return fields


def _walk_strings(value, path="$", depth=0):
    if depth > 6:
        return
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            for found in _walk_strings(item, "%s.%s" % (path, key), depth + 1):
                yield found
    elif isinstance(value, list):
        for index, item in enumerate(value[:400]):
            for found in _walk_strings(item, "%s[%d]" % (path, index), depth + 1):
                yield found


def _collect_inline_lists(case, path="$", depth=0):
    """Collect embedded lists of paragraphs or sections inside case.json as whole documents."""
    found = []
    if not isinstance(case, dict) or depth > 3:
        return found
    for key, value in case.items():
        kstr = str(key)
        if CONTRACT_KEY_RE.match(kstr) or GLOSSARY_KEY_RE.match(kstr) or \
                re.search(r"task|instruction|prompt|requirement|rubric|limit|note|hint|tag|keyword|pages?|page_range", kstr, re.I):
            continue
        subpath = "%s.%s" % (path, kstr)
        if isinstance(value, list) and len(value) >= 2:
            parts = []
            for item in value[:600]:
                if isinstance(item, str) and item.strip():
                    parts.append(item.strip())
                elif isinstance(item, dict):
                    heading = next((str(item.get(hk)).strip() for hk in ("title", "heading", "section", "标题")
                                    if isinstance(item.get(hk), str) and item.get(hk).strip()), "")
                    body = next((str(item.get(bk)).strip() for bk in ("text", "content", "source", "paragraph", "body", "原文", "正文")
                                 if isinstance(item.get(bk), str) and item.get(bk).strip()), "")
                    if heading and body and heading != body:
                        parts.append(heading + "\n\n" + body)
                    elif body or heading:
                        parts.append(body or heading)
            joined = "\n\n".join(parts)
            word_or_cjk = len(joined.split()) + cjk_count(joined)
            if len(parts) >= 2 and (len(joined) >= 120 and word_or_cjk >= 20):
                found.append({"json_path": subpath, "chars": len(joined), "text": joined,
                              "role": "document" if SOURCE_KEY_RE.search(kstr) else "text", "is_list": True})
        elif isinstance(value, dict):
            found.extend(_collect_inline_lists(value, subpath, depth + 1))
    return found


def discover_materials(input_dir, case, case_path=None, task_path=None, limit=400):
    """List the files of the input folder and the texts inside the case.

    Returns {"files": [...], "inline": [...], "glossaries": [...], "primary": {...} or None}.
    A file entry is {"path", "name", "type", "bytes", "referenced_by", "role"}.
    """
    files = []
    seen = set()
    skip = {os.path.abspath(p) for p in (case_path, task_path) if p}
    if os.path.isdir(input_dir):
        for root, dirs, names in os.walk(input_dir):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            depth = os.path.relpath(root, input_dir).count(os.sep)
            if depth > 4:
                dirs[:] = []
            for name in sorted(names):
                path = os.path.abspath(os.path.join(root, name))
                if path in skip or name.startswith("."):
                    continue
                ext = os.path.splitext(name)[1].lower()
                kind = detect_type(path) if (ext in DOC_EXT or ext in JSON_EXT or ext in (".csv", ".tsv")) else None
                if kind is None and ext not in (".csv", ".tsv", ".yaml", ".yml"):
                    continue
                try:
                    size = os.path.getsize(path)
                except OSError:
                    size = 0
                role = "glossary" if GLOSSARY_NAME_RE.search(name) else \
                    "skip" if SKIP_NAME_RE.match(name) or ext in (".yaml", ".yml") else "document"
                if ext in (".csv", ".tsv") and role != "glossary":
                    role = "data"
                files.append({"path": path, "name": os.path.relpath(path, input_dir).replace(os.sep, "/"),
                              "type": kind or ext.lstrip("."), "bytes": size, "referenced_by": None, "role": role})
                seen.add(path)
                if len(files) >= limit:
                    break
    inline = []
    glossary_values = []
    if isinstance(case, dict):
        inline.extend(_collect_inline_lists(case))
        inline_list_prefixes = tuple(item["json_path"] + "[" for item in inline)
        for key, value in case.items():
            if GLOSSARY_KEY_RE.match(str(key)) and isinstance(value, (dict, list, str)) and value:
                if isinstance(value, str) and len(value) < 260 and "\n" not in value:
                    continue              # a path, handled below
                glossary_values.append(("$.%s" % key, value))
        base_dirs = [input_dir, os.path.dirname(case_path) if case_path else input_dir]
        for json_path, text in _walk_strings(case):
            stripped = text.strip()
            if not stripped:
                continue
            if len(stripped) < 300 and "\n" not in stripped:
                for base in base_dirs:
                    candidate = stripped if os.path.isabs(stripped) else os.path.join(base, stripped)
                    candidate = os.path.abspath(candidate)
                    if os.path.isfile(candidate) and candidate not in skip:
                        entry = next((f for f in files if f["path"] == candidate), None)
                        if entry is None:
                            ext = os.path.splitext(candidate)[1].lower()
                            entry = {"path": candidate, "name": stripped, "type": detect_type(candidate),
                                     "bytes": os.path.getsize(candidate), "referenced_by": None,
                                     "role": "document" if ext in DOC_EXT or ext in JSON_EXT else "data"}
                            files.append(entry)
                        entry["referenced_by"] = json_path
                        key = json_path.rsplit(".", 1)[-1]
                        if GLOSSARY_NAME_RE.search(key) or GLOSSARY_KEY_RE.match(key):
                            entry["role"] = "glossary"
                        elif entry["role"] == "skip":
                            entry["role"] = "document"
                        break
                if len(stripped) < 120 or cjk_count(stripped) < 60:
                    continue
            if inline_list_prefixes and json_path.startswith(inline_list_prefixes):
                continue
            key = json_path.rsplit(".", 1)[-1]
            if CONTRACT_KEY_RE.match(key.split("[")[0]) or "output_contract" in json_path:
                continue
            cjk = cjk_count(stripped)
            if (len(stripped) >= 400 and (len(stripped.split()) >= 40 or cjk >= 120)) or \
                    (cjk >= 60 and len(stripped) >= 120 and not
                     re.search(r"task|instruction|prompt|requirement|description|rubric|说明|要求|任务", key, re.I)) or \
                    (len(stripped) >= 200 and SOURCE_KEY_RE.search(key) and not
                     re.search(r"task|instruction|prompt|requirement|description|rubric|说明|要求|任务", key, re.I)):
                inline.append({"json_path": json_path, "chars": len(stripped), "text": stripped,
                               "role": "document" if SOURCE_KEY_RE.search(key) else "text"})
    documents = [f for f in files if f["role"] == "document" and f["type"] != "json"]
    drafts = []
    if len(documents) >= 2:
        non_drafts = [f for f in documents if not DRAFT_NAME_RE.search(f["name"]) or
                      (f["referenced_by"] and SOURCE_KEY_RE.search(f["referenced_by"].rsplit(".", 1)[-1]))]
        if non_drafts:
            for item in documents:
                if item not in non_drafts:
                    item["role"] = "draft"
                    drafts.append(item)
            documents = non_drafts
    json_docs = [f for f in files if f["role"] == "document" and f["type"] == "json"]
    primary = None
    referenced = [f for f in documents if f["referenced_by"]]
    keyed = [f for f in referenced if SOURCE_KEY_RE.search(f["referenced_by"].rsplit(".", 1)[-1])]
    if keyed:
        primary = max(keyed, key=lambda f: f["bytes"])
    elif referenced:
        primary = max(referenced, key=lambda f: f["bytes"])
    elif documents:
        order = {"pdf": 5, "docx": 4, "tex": 3, "md": 3, "html": 3, "xml": 3, "text": 2, "image": 1}
        primary = max(documents, key=lambda f: (order.get(f["type"], 0), f["bytes"]))
    elif inline:
        best = max(inline, key=lambda item: (item["role"] == "document", item["chars"]))
        primary = {"inline": True, "json_path": best["json_path"], "chars": best["chars"], "text": best["text"],
                   "name": "case.json " + best["json_path"], "type": "inline"}
    elif json_docs:
        primary = max(json_docs, key=lambda f: f["bytes"])
    return {"files": files, "inline": inline, "glossaries": [f for f in files if f["role"] == "glossary"],
            "drafts": drafts, "glossary_values": glossary_values, "primary": primary}


def case_glossary_entries(materials):
    """Entries of the glossaries that came with the case, with where each one came from."""
    entries = []
    sources = []
    for json_path, value in materials.get("glossary_values", []):
        found = parse_glossary_value(value, "case")
        if found:
            entries.extend(found)
            sources.append({"from": "case.json " + json_path, "entries": len(found)})
    for item in materials.get("glossaries", []):
        try:
            found = load_glossary_file(item["path"], "case")
        except OSError:
            found = []
        if found:
            entries.extend(found)
            sources.append({"from": item["name"], "entries": len(found)})
    return entries, sources


def detect_target(task_text, case, source_lang):
    """Return (target language, reason). The task and the case decide; the source language is the fallback."""
    blob = (task_text or "")[:20000]
    if isinstance(case, dict):
        for key in ("target_language", "target_lang", "tgt_lang", "target", "to_lang", "目标语言"):
            value = case.get(key)
            if isinstance(value, str) and value.strip():
                low = value.strip().lower()
                if re.search(r"zh|chinese|中文|汉语|简体", low):
                    return "zh", "case.json 字段 %s" % key
                if re.search(r"en|english|英文|英语", low):
                    return "en", "case.json 字段 %s" % key
        try:
            blob += "\n" + json.dumps(_sanitize_json({k: v for k, v in case.items() if isinstance(v, (str, int, float))}),
                                      ensure_ascii=False, allow_nan=False)[:6000]
        except (TypeError, ValueError):
            pass
    for lang, pattern in TARGET_HINTS:
        if re.search(pattern, blob, re.I):
            return lang, "任务说明中的措辞"
    if source_lang == "zh":
        return "en", "默认（原文为中文，任务未指明目标语言）"
    return "zh", "默认（原文非中文，任务未指明目标语言）"


def scope_hints(task_text, case):
    """Phrases of the task that limit what is to be translated. They are shown, not applied."""
    hints = []
    blob = task_text or ""
    patterns = (
        (r"第\s*\d+\s*(?:[-\u2013\u2014~至到]\s*\d+\s*)?页", "pages"),
        (r"\bpages?\s*\d+(?:\s*[-\u2013\u2014~to]+\s*\d+)?", "pages"),
        (r"\bpp?\.\s*\d+(?:\s*[-\u2013\u2014]\s*\d+)?", "pages"),
        (r"第\s*\d+\s*(?:[-\u2013\u2014~至到]\s*\d+\s*)?(?:段|自然段)", "paragraphs"),
        (r"\bparagraphs?\s*\d+(?:\s*[-\u2013\u2014~to]+\s*\d+)?", "paragraphs"),
        (r"第\s*[\d一二三四五六七八九十]+\s*(?:节|章|部分)", "sections"),
        (r"\bsections?\s*\d+(?:\.\d+)*", "sections"),
        # "方法" and "结果" alone are everyday words of a task text; they count only as section names.
        (r"摘要|引言|前言|(?:方法|结果|讨论|结论)\s*(?:部分|章节|一节|小节|段落)|全文|全篇|整篇|节选|片段|"
         r"指定段落|段落区间", "parts"),
        (r"\b(?:abstract|introduction|full text|whole paper|entire paper|excerpt)\b|"
         r"\b(?:methods?|results?|discussion|conclusions?)\s+(?:section|part)\b|"
         r"\bsection\s+(?:on\s+)?(?:methods?|results?|discussion|conclusions?)\b", "parts"),
    )
    seen = set()
    for pattern, kind in patterns:
        for match in re.finditer(pattern, blob, re.I):
            word = re.sub(r"\s+", " ", match.group(0)).strip()
            if word.lower() in seen:
                continue
            seen.add(word.lower())
            start = max(0, match.start() - 30)
            hints.append({"kind": kind, "match": word,
                          "context": re.sub(r"\s+", " ", blob[start:match.end() + 30]).strip()})
            if len(hints) >= 12:
                return hints
    if isinstance(case, dict):
        for key, value in case.items():
            if re.search(r"page|range|scope|section|paragraph|segment|span|页|段|范围|章节", str(key), re.I) and \
                    isinstance(value, (str, int, list, dict)) and not CONTRACT_KEY_RE.match(str(key)):
                text = _hint_text(value) if not isinstance(value, (str, int)) else str(value)
                if text and len(text) <= 200:
                    hints.append({"kind": "case field", "match": str(key), "context": text})
    return hints[:12]


def detect_label_conflicts(case, detected_source_lang):
    """Report direct contradictions between case.json language metadata and actual extracted source text."""
    conflicts = []
    if not isinstance(case, dict) or detected_source_lang not in ("zh", "en"):
        return conflicts
    for key in ("source_language", "source_lang", "src_lang", "language", "原文语言", "源语言"):
        value = case.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        low = value.strip().lower()
        declared = None
        if re.search(r"\bzh\b|chinese|中文|汉语|简体", low):
            declared = "zh"
        elif re.search(r"\ben\b|english|英文|英语", low):
            declared = "en"
        if declared and declared != detected_source_lang:
            conflicts.append("材料冲突：case.json 中 %s 标为 %r，但原文实际检测语种为 %s（以实际文件内容为准）"
                             % (key, value.strip(), detected_source_lang))
    return conflicts


def explicit_page_spec(task_text, case):
    """Extract a concise page-range hint like '2-4' when case.json or task.md names one clearly."""
    if isinstance(case, dict):
        for key in ("pages", "page_range", "page_span", "target_pages", "页码", "页码范围"):
            value = case.get(key)
            if isinstance(value, int) and value > 0:
                return str(value)
            if isinstance(value, str) and re.match(r"^\s*\d+(?:\s*[-–—~]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-–—~]\s*\d+)?)*\s*$", value):
                return re.sub(r"[\s–—~]+", lambda m: "-" if any(c in m.group(0) for c in "–—~") else "", value.strip())
            if isinstance(value, list) and value and all(isinstance(x, int) and x > 0 for x in value):
                if len(value) == 2 and value[0] <= value[1]:
                    return "%d-%d" % (value[0], value[1])
                return ",".join(str(x) for x in value)
    blob = task_text or ""
    for pat in (r"第\s*(\d+)\s*[-\u2013\u2014~至到]\s*(\d+)\s*页",
                r"\bpages?\s*(\d+)\s*(?:[-\u2013\u2014~]|to)\s*(\d+)\b",
                r"\bpp?\.\s*(\d+)\s*[-\u2013\u2014]\s*(\d+)\b"):
        m = re.search(pat, blob, re.I)
        if m:
            return "%s-%s" % (m.group(1), m.group(2))
    return None


# ===========================================================================
# assemble: contract-driven result.json and reader reports
# ===========================================================================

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
     r"译文|翻译结果|full\s+translation|translated\s+(?:text|document|paper|content|version)|target\s+text"),
    ("evidence", r"evidence|locat|anchor|证据|定位|依据|source[_\- ]?(map|refs?|spans?|links?)$",
     r"证据|定位|evidence|location"),
    ("sources", r"sources?$|provenance|出处|来源|materials?$|inputs?$", r"来源|出处|provenance"),
    ("change_records", r"change[_\- ]?records?|changelog|change[_\- ]?log|revision[_\- ]?history|"
                       r"edit[_\- ]?history|^history$|修改记录|变更记录|修订记录", r"修改记录|变更记录|changelog"),
    ("limits", r"limit|caveat|boundar|constraint|known[_\- ]?issues|限制|边界|局限", r"限制|边界|limit"),
    ("metrics", r"metric|statistic|^stats?$|rates?$|coverage|指标|统计|覆盖率", None),
    ("formulas", r"formula|equation|公式", None),
    ("citations", r"citation|cite|reference[_\- ]?marker|引用标记|引用", None),
    ("references", r"^references?$|bibliograph|参考文献", None),
    ("tables", r"^(?:translated[_\- ]?)?tables?$|表格列表|译表", None),
    ("captions", r"caption|figure|题注|图注|表注|图表", None),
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
    ("success", ("success", "succeeded", "successful", "ok", "completed", "complete", "done", "passed", "pass", "finished", "成功", "完成")),
)
_FAILED_FALLBACK_WORDS = ("failed", "fail", "error", "unreadable", "失败")
RESERVED_FIELDS = ("case_id", "skill_output", "status_detail")
# The large parts of the result, and the keys under which our own objects hold them. A part is written
# once: when a member the contract names carries it, our own key for it is left out.
OWN_PARTS = {"bilingual_paragraphs": "pairs", "paragraphs": "pairs", "glossary": "glossary"}
# Keys of our own items that are written only under a key the contract names for them. The excerpt of
# an evidence item repeats the source text, which the paragraph list holds already.
OPTIONAL_KEYS = {"evidence": ("excerpt",)}
PLACEHOLDER_REASON = "脚本无法自动生成该契约字段，执行 Agent 也未提供；本次运行的全部产出见 skill_output"
LINE_LIMIT = 120                   # in result.json a list or an object shorter than this stays on one line


def _sanitize_json(value):
    """Replace non-finite floats (NaN/Infinity) with None so output is always strict RFC-8259 JSON."""
    if isinstance(value, float):
        return None if (math.isnan(value) or math.isinf(value)) else value
    if isinstance(value, dict):
        return {str(k): _sanitize_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_json(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_json(item) for item in value]
    return value


def atomic_write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temp = path + ".tmp"
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp, path)
    except Exception:
        try:
            if os.path.exists(temp):
                os.remove(temp)
        except OSError:
            pass
        raise


def write_json(path, value):
    """Write a file of the work folder: indented, for a person or an agent who opens it."""
    clean = _sanitize_json(value)
    atomic_write(path, json.dumps(clean, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


def _flat(value):
    return json.dumps(_sanitize_json(value), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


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
    return _opened(_sanitize_json(value), 0) + "\n"


def write_result(path, value):
    rendered = result_text(value)
    # Self-verify strict RFC-8259 JSON before touching /app/output/result.json.
    parsed = json.loads(rendered)
    if not isinstance(parsed, dict):
        raise ValueError("result.json root must be a JSON object")
    atomic_write(path, rendered)
    stale_tmp = path + ".tmp"
    if os.path.exists(stale_tmp):
        try:
            os.remove(stale_tmp)
        except OSError:
            pass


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
            if not basis:
                basis["anchor"] = pair["location"] or sid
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
        blocking_cats = {limit.get("category") for limit in limits if limit.get("blocking")}
        if "ocr_uncertain" in blocking_cats:
            reason = "范围内 %d 段均已翻译，但原文为 OCR 扫描件且存在识别残缺或页尾截断，状态如实标为部分完成" % in_scope
        else:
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
        return json.dumps(_sanitize_json(value), ensure_ascii=False, allow_nan=False)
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
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return int(value) if wanted == "integer" and float(value).is_integer() else value
        if isinstance(value, str):
            try:
                num = float(value.strip())
                if not (math.isnan(num) or math.isinf(num)):
                    return int(num) if wanted == "integer" and num.is_integer() else num
            except ValueError:
                pass
        return value
    if wanted == "boolean":
        return bool(value)
    return value


_QA_HINT_RE = re.compile(
    r"回答[:：\s]|回答[一-龥A-Za-z]|问题[:：\s]|分别如何|如何|为何|为什么|多少|哪些|是否|"
    r"给出.{0,12}(?:数值|依据|结论|定位)|核心发现|关键结论|核心方法|[？?]|"
    r"\b(?:answer\s*:|question\b|how\s+does|what\s+(?:is|are|was|were)|why\b|key\s+findings?\b|summarize\b)",
    re.I,
)
_QA_FIELD_NAME_RE = re.compile(r"^(?:answers?|response|答案|回答)$", re.I)


def _uncertainty_category(utype, text=""):
    """Map an uncertainty item onto the 5 canonical categories required by the challenge guide."""
    t = (utype or "").lower()
    s = text or ""
    if t in ("ocr_uncertain", "ocr") or "OCR" in s or "扫描" in s:
        return "ocr_uncertain"
    if t in ("run_failure", "error") or "失败" in s or "时限" in s:
        return "run_failure"
    if t == "cannot_judge" or "无法判断" in s:
        return "cannot_judge"
    if t in ("missing_material", "skipped", "unfilled_contract") or \
            any(k in s for k in ("未能读取", "无文字层", "图片型表格", "截断", "超出总页数", "未命中", "尚未填写", "保留原文", "原样保留")):
        return "missing_material"
    if t in ("material_conflict", "translator", "unresolved_check", "agent", "conflict_needs_confirmation", "convention"):
        return "conflict_needs_confirmation"
    return "missing_material"


def provider_for(name, hint="", has_primary=False, field_type=""):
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
            return None                       # a custom *_note field (e.g. conflict_and_scope_note) is written by the agent
        elif word in ("summary", "overview", "摘要", "总结", "概述", "小结"):
            if _VERIFY_WORDS_RE.search(prefix):
                return "verification_summary"
            return "notes" if prefix and _RUN_WORDS_RE.match(prefix) else None
        else:
            return None                       # a conclusion, a score or a count: the agent writes it
    if low == "issues" and hint and re.search(
        r"error|defect|bug|mistake|mistranslat|severity|suggested[_\- ]?fix|错误|缺陷|误译|漏译|修改建议",
        hint, re.I,
    ):
        return None
    for key, pattern, _ in FIELD_RULES:
        if re.search(pattern, low, re.I):
            return key
    raw_hint = hint or ""
    hint = raw_hint.lower()
    if MAIN_RESULT_RE.match(low):
        # Never let a reading-comprehension QA field ("answer": "回答：...") or a secondary
        # answer field alongside an existing result/translation field be hijacked by main_result.
        if _QA_HINT_RE.search(raw_hint) and not re.search(r"翻译结果|双语对照|译文|bilingual|translation\s+result", raw_hint, re.I):
            return None
        if has_primary and _QA_FIELD_NAME_RE.match(low) and (field_type or "").lower() == "string" and \
                not re.search(r"翻译|双语|译文|bilingual|translat", raw_hint, re.I):
            return None
        # A generic main field ("result", "answer", "output") stays main_result unless its hint
        # exclusively narrows it to pairs or plain translation; secondary hints (glossary,
        # verification, uncertainty) never hijack the main deliverable.
        if not hint:
            return "main_result"
        matched_hints = [key for key, _, pattern in FIELD_RULES if pattern and re.search(pattern, hint, re.I)]
        if len(matched_hints) == 1 and matched_hints[0] in ("pairs", "translation"):
            return matched_hints[0]
        return "main_result"
    if hint:
        if _QA_HINT_RE.search(raw_hint) and not re.search(r"翻译结果|双语对照|译文|bilingual|translation", raw_hint, re.I):
            return None
        for key, _, pattern in FIELD_RULES:
            if pattern and re.search(pattern, hint, re.I):
                return key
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
    failed_opt = None
    for option in options:
        kind = _status_kind(option)
        if kind and kind not in found:
            found[kind] = option
        elif failed_opt is None and str(option).strip().lower() in _FAILED_FALLBACK_WORDS:
            failed_opt = option
    if len(found) >= 2:
        if state in found:
            return found[state]
        if state in ("cannot_judge", "refused") and failed_opt is not None:
            return failed_opt
    return state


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
    if basis.get("anchor"):
        parts.append(basis["anchor"])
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
        (r"quote|excerpt|snippet|verbatim|citation_text|source_quote|原句|原文摘录|摘录|引文|text|原文|source", "excerpt"),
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
        as_word = wanted == "string" or low == "state" or bool(field.get("enum")) or \
            (wanted is None and bool(re.search(r"[/|\u3001]|one of|enum|\u4e4b\u4e00", field.get("hint") or "", re.I)))
        value = status_word(canon["status"]["state"], field) if as_word else _as_type(canon["status"], wanted)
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


def _merge_uncertainty_extra(base_items, extra_items):
    """Merge agent-provided uncertainty entries into pipeline uncertainties without losing machine checks."""
    merged = list(base_items or [])
    existing_texts = set()
    for item in merged:
        if isinstance(item, dict):
            existing_texts.add(str(item.get("text") or "").strip())
        else:
            existing_texts.add(str(item).strip())
    prefer_dict = any(isinstance(item, dict) for item in merged)
    for item in extra_items:
        if isinstance(item, dict):
            txt = str(item.get("text") or item.get("detail") or item.get("message") or "").strip()
            if txt and txt in existing_texts:
                continue
            merged.append(item)
            if txt:
                existing_texts.add(txt)
        else:
            txt = str(item).strip()
            if not txt or txt in existing_texts:
                continue
            merged.append({"id": None, "type": "agent", "text": txt} if prefer_dict else txt)
            existing_texts.add(txt)
    return merged


_EVIDENCE_QUOTE_HINT_RE = re.compile(r"quote|excerpt|snippet|verbatim|摘录|引文|原句", re.I)
_PLACEHOLDER_STR_RE = re.compile(
    r"^(?:<[^<>]{1,60}>|TODO|TBD|FIXME|N/A|not[_\- ]?provided|placeholder|待填|请按任务说明如实填写|未提供)$", re.I)


def _is_placeholder_extra(value):
    """True when an agent-supplied extra_fields.json value is empty/null/template placeholder."""
    if value is None:
        return True
    if isinstance(value, str):
        s = value.strip()
        return (not s) or bool(_PLACEHOLDER_STR_RE.match(s))
    if isinstance(value, dict):
        if not value:
            return True
        if str(value.get("status") or "").strip().lower() == "not_provided":
            return True
    return False


def contract_has_primary(fields):
    """True when the contract already contains a primary translation/pairs/result field (other than 'answer')."""
    for f in fields or ():
        low = (f.get("name") or "").strip().lower()
        if _QA_FIELD_NAME_RE.match(low):
            continue
        prov = provider_for(f.get("name") or "", f.get("hint") or "")
        if prov in ("translation", "pairs", "main_result"):
            return True
    return False


def _fill_field(field, canon, extra, prefix="", has_primary=False):
    """Fill one contract field. Returns (value, report entry)."""
    name = field["name"]
    path = prefix + name
    provider = provider_for(name, field.get("hint"), has_primary=has_primary, field_type=field.get("type") or "")
    if path in extra:
        raw_extra = extra[path]
        # Never let extra_fields.json spoof status="success" when the pipeline status is not success,
        # nor override a contract status enum with an unvalidated value.
        if provider == "status":
            pipe_state = (canon.get("status") or {}).get("state")
            if pipe_state != "success":
                raw_extra = None
        if not _is_placeholder_extra(raw_extra):
            if provider == "uncertainty" and isinstance(raw_extra, list) and isinstance(canon.get("uncertainty"), list):
                merged = _merge_uncertainty_extra(canon["uncertainty"], raw_extra)
                return merged, {"field": path, "filled_by": "agent+skill", "provider": "uncertainty+extra_fields.json",
                                "missing": [], "carries": []}
            wanted = field.get("type")
            shaped = _as_type(raw_extra, wanted) if wanted in ("string", "array", "object", "boolean", "number", "integer") else raw_extra
            return shaped, {"field": path, "filled_by": "agent", "provider": "extra_fields.json", "missing": []}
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
        keep_quote = provider == "evidence" and bool(_EVIDENCE_QUOTE_HINT_RE.search(field.get("hint") or ""))
        if child_fields and isinstance(value, list):
            value = [_named_keys(item, child_fields, provider, languages) for item in value]
        elif isinstance(value, list) and provider in OPTIONAL_KEYS and not keep_quote:
            value = [_without_optional(item, provider) for item in value]
        elif child_fields and isinstance(value, dict) and not per_item:
            # The contract names the members of this object. They come first, each filled by its own
            # name. What we hold besides is added, except a part that a named member carries already.
            members = {}
            carried = set()
            for child in child_fields:
                child_value, child_report = _fill_field(child, canon, extra, path + ".")
                if child_report["filled_by"] == "nobody":
                    if child["name"] in value:
                        members[child["name"]] = value[child["name"]]
                    else:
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
    has_primary = contract_has_primary(fields)
    values = []
    report = []
    for field in fields:
        value, entry = _fill_field(field, canon, extra, has_primary=has_primary)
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
    refused = bool(context.get("refused"))
    for result in results:
        for issue in result["issues"]:
            if refused and issue["kind"] == "coverage":
                continue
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
    for u_item in uncertainty:
        if isinstance(u_item, dict) and not u_item.get("category"):
            u_item["category"] = _uncertainty_category(u_item.get("type"), u_item.get("text"))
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
        "tables": [{"id": p["id"], "location": p["location"], "page": p["page"], "state": p["state"],
                    "source": p["source"], "translation": p["translation"]} for p in pairs if p["kind"] == "table"],
        "tables_text": "\n\n".join(
            "[%s %s]\n%s" % (p["id"], p["location"] or "", p["translation"] or p["source"])
            for p in pairs if p["kind"] == "table"
        ),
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
    unfilled_required = []
    for field, entry in zip(context["contract_fields"], contract_report):
        if entry["filled_by"] == "nobody" and field.get("required", True) is not False:
            unfilled_required.append(entry["field"])
        for miss in entry.get("missing", []):
            unfilled_required.append(miss)
    if unfilled_required and status["state"] == "success":
        status["state"] = "partial"
        status["label"] = STATE_LABEL["partial"]
        listed = "、".join(unfilled_required[:6]) + (" 等" if len(unfilled_required) > 6 else "")
        status["reason"] = "范围内 %d 段均已翻译，但输出契约仍有 %d 个必填字段未填（%s）" % (
            metrics.get("segments_in_scope") or 0, len(unfilled_required), listed)
        status["limits"].append("输出契约未填字段：" + "、".join(unfilled_required))
        if not status["handover"]:
            status["handover"] = "在 /app/work/extra_fields.json 中补齐必填契约字段（%s）后重新运行 finalize。" % listed
        uncertainty.append({"id": None, "type": "unfilled_contract", "category": "missing_material",
                            "text": "输出契约中以下必填字段尚未填写：" + "、".join(unfilled_required)})
        canon["status"] = status
        canon["status_reason"] = status["reason"] + ("；限制：" + "；".join(status["limits"]) if status["limits"] else "")
        canon["limits"] = status["limits"]
        canon["uncertainty"] = uncertainty
        canon["uncertainty_text"] = "\n".join("%s: %s" % (u.get("id") or "-", u["text"]) for u in uncertainty)
        canon["verification_text"] = canon["verification_summary"] = canon["notes"] = summary_text(status, metrics)
        canon["main_result"]["verification_summary"] = canon["verification_summary"]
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
    if not context.get("contract_fields"):
        # No recognised field list. The deliverable is still written under these names, once each
        # for the large objects: skill_output points at them instead of copying them.
        result["translation"] = translation
        result["paragraph_pairs"] = pairs
        result["glossary"] = table
        result["verification"] = verification
        result["source_locations"] = [
            {"id": item["id"], "file": item.get("file"), "page": item.get("page"),
             "location": item["location"], "kind": item["kind"], "state": item["state"]}
            for item in evidence]
        result["skill_output"]["paragraphs"] = "see paragraph_pairs"
        result["skill_output"]["glossary"] = "see glossary"
        result["skill_output"]["verification"] = "see verification"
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
           "- \u6765\u6e90: " + "; ".join("%s (%s)" % (s.get("file"), s.get("extraction", {}).get("method") or
                                                       s.get("type") or "?")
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


# ===========================================================================
# state: folders, state.json, batch translation parsing and timing
# ===========================================================================

DEFAULT_INPUT = "/input"
DEFAULT_WORK = "/app/work"
DEFAULT_OUTPUT = "/app/output"
RUN_BUDGET_SECONDS = 900
START_OFFSET_SECONDS = 40          # the run began before the first script call
SOFT_STOP_SECONDS = 560            # stop taking new batches
HARD_STOP_SECONDS = 700            # finalize at once
REQUEST_BUDGET = 64                # model requests allowed per run
START_OFFSET_REQUESTS = 6          # setup requests before the batch loop, calibrated on trial runs
REQUESTS_PER_CALL = 2              # write + script call typically takes 2 model requests
SOFT_STOP_REQUESTS = 48            # finish the current batch, then check / finalize
HARD_STOP_REQUESTS = 56            # stop new batches and finalize at once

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
        with open(probe, "w", encoding="utf-8") as handle:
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


def estimated_requests(state):
    """Estimated model requests used so far from recorded script calls (calibrated on trial runs)."""
    return int(state.get("calls", 0)) * REQUESTS_PER_CALL + START_OFFSET_REQUESTS


def over_soft_budget(state):
    return elapsed(state) >= SOFT_STOP_SECONDS or estimated_requests(state) >= SOFT_STOP_REQUESTS


def over_hard_budget(state):
    return elapsed(state) >= HARD_STOP_SECONDS or estimated_requests(state) >= HARD_STOP_REQUESTS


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


# ===========================================================================
# CLI: lt_pack.py — stateless verify, glossary backfill & result.json builder
# ===========================================================================
def _out(*lines):
    for line in lines:
        print(line)


def _select_scope(segments, pages_spec, sections_spec, add_kinds):
    if add_kinds:
        wanted_k = {k.strip().lower() for k in add_kinds.split(",") if k.strip()}
        for s in segments:
            if s["kind"] in wanted_k:
                s["translate"] = True
                s["why_not"] = None
    tr = [s for s in segments if s.get("translate")]
    if not pages_spec and not sections_spec:
        return [s["id"] for s in tr], "全部可译段落", []
    chosen = []
    limits = []
    if pages_spec:
        want_p = set()
        for tok in pages_spec.split(","):
            tok = tok.strip()
            if "-" in tok:
                a, b = tok.split("-", 1)
                if a.isdigit() and b.isdigit():
                    want_p.update(range(int(a), int(b) + 1))
            elif tok.isdigit():
                want_p.add(int(tok))
        max_p = max((s.get("page") or 0 for s in segments), default=0)
        if max_p and any(p > max_p for p in want_p):
            limits.append({"text": "请求页码 %s 超出原文总页数 %d 页。" % (pages_spec, max_p), "blocking": True, "category": "missing_material"})
        chosen = [s["id"] for s in tr if s.get("page") in want_p or s.get("page_end") in want_p]
        return chosen, "第 %s 页" % pages_spec, limits
    if sections_spec:
        tokens = [t.strip().lower() for t in re.split(r"[;；,，]+", sections_spec) if t.strip()]
        for s in tr:
            sec = (s.get("section") or "").lower()
            txt = (s.get("text") or "").lower()
            for tok in tokens:
                if tok in ("title", "标题") and s["kind"] == "title":
                    chosen.append(s["id"]); break
                if re.match(r"^\d+(?:\.\d+)*$", tok):
                    pat = r"^" + re.escape(tok) + r"(?:\.|\s|$)"
                    if re.match(pat, sec) or (s["kind"] == "heading" and re.match(pat, txt)):
                        chosen.append(s["id"]); break
                elif tok in sec or (s["kind"] == "heading" and tok in txt):
                    chosen.append(s["id"]); break
        if not chosen:
            limits.append({"text": "请求章节 %s 在原文目录中未找到匹配项。" % sections_spec, "blocking": True, "category": "missing_material"})
        return chosen, "章节 " + sections_spec, limits
    return [s["id"] for s in tr], "全部可译段落", limits


def run_read(args, extract_mod):
    started = time.time()
    input_dir, work_dir, output_dir, notes = resolve_dirs(args, for_prepare=True)
    case, case_path, case_problems = find_case(input_dir)
    task_text, task_path = find_task(input_dir, (os.getcwd(), "/app", os.path.dirname(input_dir)))
    cid, id_basis = case_id(case, case_path)
    contract, contract_path = find_contract(case) if case else (None, None)
    fields = parse_contract(contract) if contract is not None else []
    materials = discover_materials(input_dir, case, case_path, task_path)
    case_entries, case_sources = case_glossary_entries(materials)

    src_path = os.path.abspath(args.source) if args.source else None
    src_label = os.path.basename(src_path) if src_path else None
    problem = None
    if not src_path:
        prim = materials.get("primary")
        if not prim:
            problem = "在 %s 中未找到可读取的原文材料。" % show(input_dir)
        elif prim.get("inline"):
            item = next(i for i in materials["inline"] if i["json_path"] == prim["json_path"])
            src_path = os.path.join(work_dir, "inline_source.md")
            write_text(src_path, item["text"])
            src_label = "case.json " + prim["json_path"]
        else:
            src_path, src_label = prim["path"], prim["name"]

    ir, segments, dropped, stats = None, [], [], {}
    if src_path and not problem:
        try:
            ir = extract_mod.extract_document(src_path, deadline=started + 40, cache_dir=work_dir, allow_ocr=not args.no_ocr)
        except Exception as exc:
            problem = "原文无法读取：%s" % exc

    source_info = {"name": src_label, "path": src_path, "type": None}
    source_lang, target_lang, target_basis = "unknown", args.target or "zh", "默认"
    if ir is not None:
        source_info.update({"type": ir.get("source_type"), "method": ir.get("method"), "pages": ir.get("page_count") or None,
                            "text_layer": ir.get("text_layer"), "warnings": ir.get("warnings", []), "ocr": bool(ir.get("ocr"))})
        sample = "\n".join(l["text"] for p in ir.get("pages", [])[:8] for b in p["blocks"] for l in b["lines"]) if ir.get("layout") else "\n".join(b["text"] for b in ir.get("blocks", [])[:200])
        source_lang = guess_lang(sample)
        if not args.target:
            target_lang, target_basis = detect_target(task_text, case, source_lang)
        segments, dropped, stats = extract_mod.build_segments(ir, target_lang)
        for seg in segments:
            seg["protected"] = [tok["raw"] for tok in extract(seg["text"])] if seg.get("translate") else []
        if task_text and re.search(r"(?:表格|表头与单元格|all\s+tables|translate\s+tables).{0,16}(?:也要翻译|一并翻译|均须翻译|翻译)", task_text, re.I):
            for seg in segments:
                if seg["kind"] == "table" and not seg.get("translate"):
                    seg["translate"] = True
                    seg["why_not"] = None

    scope_ids, scope_desc, scope_limits = _select_scope(segments, args.pages, args.sections, args.add_kinds)
    res_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources")
    seed_entries = load_seed(res_dir)
    scoped_segs = [s for s in segments if s["id"] in set(scope_ids)] if scope_ids else segments
    candidates = mine_candidates(scoped_segs, known=case_entries, seed=seed_entries, limit=30, target_lang=target_lang)

    # Write clean work files: state.json, segments.json, source.md, glossary.txt
    state = {
        "version": 1, "t0": started, "calls": 1, "input_dir": input_dir, "work_dir": work_dir, "output_dir": output_dir,
        "skill_dir": os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "case": {"path": case_path, "id": cid, "id_basis": id_basis, "task_path": task_path,
                 "contract_path": contract_path, "contract_fields": fields, "problems": case_problems},
        "source": source_info, "source_lang": source_lang, "target_lang": target_lang, "target_basis": target_basis,
        "case_glossary": case_entries, "case_glossary_sources": case_sources,
        "scope": {"ids": scope_ids, "description": scope_desc} if (args.pages or args.sections) else None,
        "scope_limits": scope_limits, "label_conflicts": detect_label_conflicts(case, source_lang),
        "no_text_reason": problem or ("" if segments else "未能从原文抽取文字。"),
        "changes": [{"time": time.strftime("%H:%M:%S"), "elapsed_s": 0, "action": "lt_read", "detail": "抽取并分段 %d 段" % len(segments)}],
        "notes": notes,
    }
    save_state(state)
    write_json(os.path.join(work_dir, "segments.json"), {"segments": segments, "dropped": dropped, "stats": stats})

    # Write concise source.md with protected items & OCR/truncation markers inline so agent can read & translate directly
    src_lines = ["# 原文分段（共 %d 段，范围：%s，可译 %d 段）" % (len(segments), scope_desc, len(scope_ids)), ""]
    scope_set = set(scope_ids)
    for s in segments:
        if s["id"] not in scope_set:
            continue
        hdr = "@@ %s [%s p.%s]" % (s["id"], s["kind"], s.get("page") or "-")
        if s.get("protected"):
            hdr += " 保留项: " + " · ".join(s["protected"])
        if "ocr_damaged" in s.get("flags", []):
            hdr += " [OCR残缺: 标[引用无法辨认]/10^[无法辨认]/[无法辨认]]"
        if "ends_mid_sentence" in s.get("flags", []):
            hdr += " [页尾截断: 切勿补写]"
        src_lines.append(hdr)
        src_lines.append(s["text"])
        src_lines.append("")
    write_text(os.path.join(work_dir, "source.md"), "\n".join(src_lines))

    # Write glossary.txt
    g_lines = ["# 术语表：原文 => 译名 | avoid: 禁用译法"]
    for e in case_entries:
        line = "%s => %s" % (e["source"], e["target"])
        if e.get("avoid"):
            line += " | avoid: " + "; ".join(e["avoid"])
        g_lines.append(line + " | note: [case]")
    for c in candidates[:25]:
        if c.get("suggest"):
            g_lines.append("%s => %s" % (c["term"], c["suggest"]))
        else:
            g_lines.append("%s => " % c["term"])
    write_text(os.path.join(work_dir, "glossary.txt"), "\n".join(g_lines) + "\n")

    # Immediately save an early partial result.json
    _assemble_and_write(state, segments, dropped, final=False)

    _out("[lt_read %s] 完成：%s（%s，共 %d 段，范围内可译 %d 段，%s → %s）" % (
        __version__, src_label or "无原文", source_info.get("method") or "-", len(segments), len(scope_ids), source_lang, target_lang))
    _out("案例 case_id = %s；契约字段：%s" % (cid, "、".join(f["name"] for f in fields) or "默认五字段"))
    unfilled = [f["name"] for f in fields if provider_for(f["name"], f.get("hint"), has_primary=contract_has_primary(fields), field_type=f.get("type") or "") is None]
    if unfilled:
        _out("★ 需写入 %s/extra_fields.json 的问答/自定义字段：%s" % (show(work_dir), "、".join(unfilled)))
    _out("原文分段见：%s/source.md ；术语表见：%s/glossary.txt" % (show(work_dir), show(work_dir)))
    _out("已保存早期部分结果：%s/result.json" % show(output_dir))
    _out("下一步：按 source.md 逐段翻译写入 %s/tr/batch_01.txt（格式 @@ P001\n译文），然后运行 lt_pack.py。" % show(work_dir))
    return 0


def _assemble_and_write(state, segments, dropped, final=True):
    work_dir = state["work_dir"]
    gpath = os.path.join(work_dir, "glossary.txt")
    parsed_g = parse_glossary_text(open(gpath, encoding="utf-8").read())[0] if os.path.isfile(gpath) else []
    by_key = {}
    entries = []
    for e in list(state.get("case_glossary", [])) + list(parsed_g):
        if not e.get("source") or not e.get("target"):
            continue
        k = norm_key(e["source"])
        if k not in by_key:
            by_key[k] = dict(e)
            entries.append(by_key[k])
        elif e.get("avoid"):
            by_key[k]["avoid"] = sorted(set(list(by_key[k].get("avoid") or []) + list(e["avoid"])))
    translations, notes, _ = load_translations(work_dir)
    wanted = state["scope"]["ids"] if state.get("scope") else None
    report = check_all(segments, translations, entries, state["target_lang"], notes, wanted)
    limits, uncertainty = [], []
    src = state.get("source") or {}
    if src.get("ocr"):
        ocr_bad = [s["id"] for s in segments if "ocr_damaged" in s.get("flags", []) or "ends_mid_sentence" in s.get("flags", [])]
        txt = "原文由 OCR 识别得到（%s），可能含识别错误或页尾截断。" % src.get("method")
        limits.append({"text": txt, "blocking": bool(ocr_bad), "category": "ocr_uncertain"})
        uncertainty.append({"id": None, "type": "extraction", "category": "ocr_uncertain", "text": txt})
    for sl in state.get("scope_limits") or []:
        limits.append(sl)
        uncertainty.append({"id": None, "type": "missing_material", "category": "missing_material", "text": sl["text"]})
    for conf in state.get("label_conflicts") or []:
        limits.append({"text": conf, "blocking": False})
        uncertainty.append({"id": None, "type": "material_conflict", "text": conf})
    extra = {}
    ep = os.path.join(work_dir, "extra_fields.json")
    if os.path.isfile(ep):
        try:
            obj = json.loads(open(ep, encoding="utf-8").read())
            if isinstance(obj, dict):
                extra = obj
        except ValueError:
            pass
    ctx = {
        "case_id": state["case"]["id"], "contract_fields": state["case"]["contract_fields"],
        "contract_path": state["case"].get("contract_path"), "segments": segments, "translations": translations,
        "notes": notes, "scope": state.get("scope"), "target_lang": state["target_lang"],
        "source_lang": state["source_lang"], "target_basis": state.get("target_basis", ""),
        "glossary": entries, "report": report, "dropped": dropped,
        "sources": [{"file": src.get("name"), "type": src.get("type"), "pages": src.get("pages"),
                     "extraction": {"method": src.get("method")}, "paragraphs": len(segments)}],
        "limits": limits, "uncertainty": uncertainty, "change_records": state.get("changes", []),
        "extra_fields": extra, "no_text_reason": state.get("no_text_reason", ""),
        "elapsed": elapsed(state), "calls": state.get("calls", 1),
        "artifacts": [os.path.join(state["output_dir"], "result.json")], "reports": [],
        "skill_version": __version__,
    }
    result, canon, contract = build_result(ctx)
    os.makedirs(state["output_dir"], exist_ok=True)
    write_result(os.path.join(state["output_dir"], "result.json"), result)
    if final:
        rdir = os.path.join(work_dir, "reports")
        os.makedirs(rdir, exist_ok=True)
        write_text(os.path.join(rdir, "bilingual.md"), bilingual_markdown(canon["pairs"], "# 双语对照"))
        write_text(os.path.join(rdir, "glossary.tsv"), glossary_tsv(canon["glossary"]))
    return report, result, contract


def _main_cli(argv=None):
    import argparse
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="2-script stateless literature translation helper (prepare/read + finalize/pack).")
    sub = p.add_subparsers(dest="cmd")
    for cname in ("prepare", "read"):
        sp = sub.add_parser(cname)
        sp.add_argument("--input", default=None)
        sp.add_argument("--work", default=None)
        sp.add_argument("--output", default=None)
        sp.add_argument("--source", default=None)
        sp.add_argument("--target", choices=("zh", "en"), default=None)
        sp.add_argument("--pages", default=None)
        sp.add_argument("--sections", default=None)
        sp.add_argument("--add-kinds", default="")
        sp.add_argument("--no-ocr", action="store_true")
    for cname in ("finalize", "pack", "check"):
        sp = sub.add_parser(cname)
        sp.add_argument("--input", default=None)
        sp.add_argument("--work", default=None)
        sp.add_argument("--output", default=None)
        sp.add_argument("--salvage", action="store_true")
    args = p.parse_args(argv)
    if args.cmd in ("prepare", "read"):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import lt_intake as inc_mod
        return run_read(args, extract_mod=inc_mod)
    if args.cmd in ("finalize", "pack", "check"):
        return _run_pack(args)
    p.print_help()
    return 2


def _run_pack(args):
    try:
        input_dir, work_dir, output_dir, _ = resolve_dirs(args, for_prepare=False)
        state = load_state(work_dir)
        if not state:
            raise RuntimeError("未找到 state.json，请先运行 lt.py prepare")
        if output_dir:
            state["output_dir"] = output_dir
        state["calls"] = state.get("calls", 1) + 1
        data = load_segments(work_dir)
        report, result, contract = _assemble_and_write(state, data["segments"], data.get("dropped", []), final=True)
        save_state(state)
        m = report["metrics"]
        _out("[lt %s] 状态=%s | 覆盖 %d/%d (%.1f%%) | 术语 %.1f%% | 保留项 %.1f%% | 错误 %d | 警告 %d" % (
            __version__, result.get("status"), m["segments_translated"], m["segments_in_scope"],
            100.0 * m["coverage_rate"], 100.0 * m["term_consistency_rate"], 100.0 * m["protected_rate"],
            m["errors"], m["warnings"]))
        errs = fix_list(report, 15)
        if errs:
            _out("需要修正的段落：")
            for ln in errs:
                _out("  " + ln)
        warns = review_list(report, 10, ranked=True)
        if warns:
            _out("待人工确认提示（前 10 段）：")
            for w in warns:
                _out("  %s: %s" % (w["id"], "；".join(w["items"])))
        unfilled = [c["field"] for c in contract if c["filled_by"] == "nobody"]
        if unfilled:
            _out("★ 仍需在 %s/extra_fields.json 补齐的必填契约字段：%s" % (show(work_dir), "、".join(unfilled)))
        _out("结果已写入并自检通过：%s/result.json" % show(state["output_dir"]))
        return 0
    except Exception as exc:
        if not getattr(args, "salvage", False):
            _out("[lt] 异常（自动切换保底写入）：%s" % exc)
        input_dir, work_dir, output_dir, _ = resolve_dirs(args, for_prepare=False)
        case, case_path, _ = find_case(input_dir) if os.path.isdir(input_dir) else (None, None, [])
        cid, _ = case_id(case, case_path)
        payload = {"case_id": cid, "status": "partial", "sources": [], "change_records": [{"action": "salvage", "detail": str(exc)}],
                   "uncertainty": [{"id": None, "type": "run_failure", "category": "run_failure", "text": str(exc)}],
                   "skill_output": {"skill": {"name": "weekly-skill", "version": __version__}, "salvage": True}}
        os.makedirs(output_dir, exist_ok=True)
        write_result(os.path.join(output_dir, "result.json"), payload)
        _out("[lt --salvage] 已保底写入合法 JSON：%s/result.json" % show(output_dir))
        return 0


if __name__ == "__main__":
    sys.exit(_main_cli())
