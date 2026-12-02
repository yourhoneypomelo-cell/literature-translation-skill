"""Text normalization, language detection, sentence splitting, and DP sentence alignment.

Only the Python standard library is required.
"""
import math
import re

__version__ = "1.6.1-craft"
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


def _length(text):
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
    src_len = [_length(s) for s in source_sentences]
    tgt_len = [_length(s) for s in target_sentences]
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
