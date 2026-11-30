"""Protected tokens: what must come through a translation unchanged.

The source of a paragraph is scanned for numbers with their units, citation markers, references to
figures, tables, equations and sections, inline formulas, identifiers such as chemical formulas, and
links. `compare` then looks for each of them in the translation and reports what is missing.

Two levels are used. "error" marks a loss that changes facts: a number, a citation marker, a figure
or equation label, an inline formula, a link. "warn" marks something a person should look at: a unit
written differently, an identifier or acronym that was replaced by a word.
"""
import re

from .textutil import SUPERSCRIPT_REVERSE, fold_scripts, halfwidth, to_superscript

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
MULTIPLIERS = {"hundred": 1e2, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
ZH_MULTIPLIERS = (("万亿", 1e12), ("千亿", 1e11), ("百亿", 1e10), ("十亿", 1e9), ("亿", 1e8), ("千万", 1e7),
                  ("百万", 1e6), ("十万", 1e5), ("万", 1e4), ("千", 1e3), ("百", 1e2), ("兆", 1e12))
ZH_DIGITS = {0: "零〇", 1: "一", 2: "二两", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}
DIMENSION_WORDS = {"0D": "零维", "1D": "一维", "2D": "二维", "3D": "三维", "4D": "四维"}

REF_CLASSES = (
    ("supp_fig", r"(?:Supplementary|Supporting|Supp\.?|Extended\s+Data)\s+Fig(?:ure)?s?\.?",
     r"补充图|附图|扩展数据图|图\s*S|Supplementary\s+Fig(?:ure)?s?\.?|Extended\s+Data\s+Fig(?:ure)?s?\.?|Fig(?:ure)?s?\.?\s*S|图"),
    ("supp_table", r"(?:Supplementary|Supporting|Supp\.?|Extended\s+Data)\s+Tables?",
     r"补充表|附表|扩展数据表|表\s*S|Supplementary\s+Tables?|Tables?\s*S|表"),
    ("supp_note", r"(?:Supplementary|Supporting)\s+(?:Notes?|Sections?|Movies?|Videos?|Text|Methods|Discussion)",
     r"补充说明|补充注释|补充材料|补充章节|补充视频|补充文本|补充方法|补充讨论|补充|附|Supplementary"),
    ("fig", r"Fig(?:ure)?s?\.?", r"图|Fig(?:ure)?s?\.?"),
    ("table", r"Tables?|Tab\.", r"表|Tables?|Tab\."),
    ("eq", r"Eq(?:uation|n)?s?\.?", r"式|公式|方程|等式|Eq(?:uation|n)?s?\.?"),
    ("scheme", r"Schemes?", r"方案|路线|流程|示意图|图式|Schemes?"),
    ("chart", r"Charts?", r"图表|图|Charts?"),
    ("sec", r"Sec(?:tion)?s?\.?|§", r"节|章|部分|小节|Sec(?:tion)?s?\.?|§"),
    ("chapter", r"Chapters?|Chap\.", r"章|Chapters?"),
    ("app", r"Appendi(?:x|ces)", r"附录|Appendi(?:x|ces)"),
    ("ref", r"Refs?\.?|References?", r"文献|参考文献|Refs?\.?|References?"),
    ("alg", r"Algorithms?|Alg\.", r"算法|Algorithms?"),
    ("thm", r"Theorems?|Lemmas?|Propositions?|Corollar(?:y|ies)|Definitions?|Remarks?|Assumptions?",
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
    r")\s*(?P<labels>" + _LABEL + r"(?:\s*(?:,|;|-|and|to|or|&|through)\s*(?:and\s+)?" + _LABEL + r")*)")
_LABEL_ITEM_RE = re.compile(r"[A-Z]?\d+(?:\.\d+)*[a-zA-Z]?(?:\s*\(?[a-z]\)?(?![a-z]))?")

_LATEX_RE = re.compile(r"\$[^$\n]{1,200}\$|\\\([^\n]{1,200}?\\\)|\\(?:cite[a-z]*|ref|eqref|autoref|cref|label)\*?\{[^{}]+\}")
_URL_RE = re.compile(r"https?://[^\s)\]>\u3002\uff0c]+|\bdoi:\s*10\.\d{4,9}/[^\s)\]>]+|\b10\.\d{4,9}/[^\s)\]>\u3002\uff0c]+|"
                     r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_BRACKET_CITE_RE = re.compile(r"\[\s*\d{1,3}[a-z]?(?:\s*[,;\-]\s*\d{1,3}[a-z]?)*\s*\]")
_AUTHOR_YEAR_RE = re.compile(
    r"(?P<name>[A-Z][A-Za-z'\u00c0-\u024f\-]+)(?P<group>\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z'\u00c0-\u024f\-]+|"
    r"&\s+[A-Z][A-Za-z'\u00c0-\u024f\-]+))?,?\s*(?P<open>\(?)(?P<year>(?:19|20)\d{2}[a-z]?)(?![\d])")
_IDENT_RE = re.compile(
    r"(?<![A-Za-z0-9\u4e00-\u9fff])(?:[A-Za-z\u0370-\u03ff][A-Za-z\u0370-\u03ff]*\d[A-Za-z0-9\u0370-\u03ff]*"
    r"(?:[-/][A-Z0-9][A-Za-z0-9]*)*|\d+[A-Z][A-Za-z0-9]*(?:[-/][A-Z0-9][A-Za-z0-9]*)*)(?![A-Za-z0-9])")
_ACRONYM_RE = re.compile(r"(?<![A-Za-z0-9\-])[A-Z][A-Z0-9]{1,}(?:-[A-Z0-9]{2,})*s?(?![A-Za-z0-9])")
_UNIT_ONE = r"(?:" + _UNIT_ALT + r")"
# A unit may continue with further units: after a slash or a dot (mg/L, N·m), or after a space when
# the next unit carries an exponent (L m^-2 h^-1, mA cm-2). A bare word after a space is not a unit.
_NUMBER_RE = re.compile(
    r"(?P<sign>(?<![A-Za-z0-9.)\]^])-)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<exp>\s*[x\u00d7*\u00b7]\s*10\s*\^?\s*\{?\(?-?\d+\)?\}?|[eE][-+]?\d+(?![A-Za-z]))?"
    r"(?P<gap>\s*-?\s*)?(?P<unit>" + _UNIT_ONE + r"(?:\^?-?\d)?(?:(?:\s*[/\u00b7]\s*|\.)" + _UNIT_ONE +
    r"(?:\^?-?\d)?|\s+" + _UNIT_ONE + r"(?:\^-?\d|-\d))*)?(?![A-Za-z])")
_BRACED_EXP_RE = re.compile(r"\^\s*[{(]\s*([-+]?\d+)\s*[})]")
_UNIT_EXPONENT_LEAD_RE = re.compile(r"[A-Za-z\u0370-\u03ff\u00b5\u00c5\u2126\u00b0%]\^[-+]?$")
_COMMON_ACRONYMS = {"USA", "UK", "US", "EU", "UN", "PR", "CEO", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI",
                    "XII", "OK", "AM", "PM", "AD", "BC", "ID", "TV", "PC", "FAQ", "VS"}
NEGATION_CUES = (
    (r"\bnot\b|n't\b|\bno\b|\bnone\b|\bnever\b|\bneither\b|\bnor\b|\bwithout\b|\bcannot\b|\bfail(?:s|ed)? to\b|"
     r"\bunable\b|\babsence\b|\black(?:s|ing|ed)?\b|\binsufficient\b|\bhardly\b|\bbarely\b|\bscarcely\b|"
     r"\bno longer\b|\bnon[- ]", "不|未|无|非|没|否|勿|莫|缺乏|缺少|难以|失败|不能|无法|不再|几乎不|尚未", "negation"),
    (r"\bonly\b|\bsolely\b|\bexclusively\b|\bmerely\b", "仅|只|唯一|单纯|专门|才", "restriction"),
    (r"\bunless\b|\bexcept\b|\bother than\b|\bapart from\b|\bexcluding\b", "除非|除了|除|以外|之外|不包括|否则", "exception"),
    (r"\bat least\b|\bno less than\b|\bnot less than\b|\bminimum\b", "至少|不少于|不低于|不小于|最少|最低|以上", "lower bound"),
    (r"\bat most\b|\bno more than\b|\bnot more than\b|\bup to\b|\bmaximum\b|\bnot exceed", "至多|最多|不超过|不大于|不高于|高达|可达|最高|最大|以内|以下|上限", "upper bound"),
    (r"\bless than\b|\bfewer than\b|\blower than\b|\bsmaller than\b",
     "小于|少于|低于|不足|不到|以下|之下|下|小|低|少|弱|差|不及|不如|逊", "less than"),
    (r"\bmore than\b|\bgreater than\b|\bhigher than\b|\blarger than\b|\bexceed(?:s|ed|ing)?\b",
     "大于|多于|高于|超过|以上|之上|超|逾|余|高|大|多|倍|强|优|胜|好于", "more than"),
    (r"\bapproximately\b|\babout\b|\broughly\b|\bnearly\b|\bca\.|\baround\b|~|\u2248", "约|大约|近|左右|近似|大致|接近|将近|~|≈", "approximation"),
    (r"\bmay\b|\bmight\b|\bcould\b|\bpossibly\b|\bperhaps\b|\blikely\b|\bpresumably\b|\bsuggest(?:s|ed|ing)?\b|"
     r"\bappear(?:s|ed)? to\b|\bseem(?:s|ed)? to\b", "可能|或许|也许|大概|似乎|可|能|表明|提示|暗示|推测|认为|看来|很可能|或|有望", "hedging"),
    (r"\brespectively\b", "分别|依次|各自|相应", "respectively"),
    (r"\balthough\b|\bthough\b|\bdespite\b|\bin spite of\b|\bnevertheless\b|\bhowever\b|\bwhereas\b|\byet\b|\bbut\b",
     "尽管|虽然|虽|然而|但是|但|不过|却|而|仍|可是|即便|即使", "concession"),
    (r"\bbecause\b|\bdue to\b|\bowing to\b|\btherefore\b|\bthus\b|\bhence\b|\bconsequently\b|\bas a result\b|"
     r"\bresult(?:s|ed|ing)? in\b|\blead(?:s|ing)? to\b|\bled to\b",
     "因为|由于|因此|所以|因而|故|从而|导致|致使|使得|结果|引起|造成|源于|归因|于是|以致", "cause"),
)


CUE_LABEL = {
    "negation": "否定", "restriction": "限定（仅、只）", "exception": "例外条件（除非、除了）", "lower bound": "下限（至少）",
    "upper bound": "上限（至多、高达）", "less than": "比较（小于）", "more than": "比较（大于）", "approximation": "约数",
    "hedging": "推测或不确定", "respectively": "分别对应", "concession": "让步或转折", "cause": "因果",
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
    # Superscript runs: a citation marker after a word, an exponent after a number or a unit.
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
        if not is_exponent and re.match(r"^\d{1,3}(?:[,-]\d{1,3})*$", folded):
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
        number = _norm_number(match.group("num"))
        unit = _norm_unit(match.group("unit"))
        if unit and unit not in UNITS and not re.match(r"^(%s)" % _UNIT_ALT, unit):
            unit = ""
        tail = work[match.end():match.end() + 12].lower()
        scale = next((word for word in MULTIPLIERS if re.match(r"\s*%s\b" % word, tail)), None)
        key = number + _norm_exp(match.group("exp"))
        add("number", match.group(0), key, "error", sign="-" if match.group("sign") else "", unit=unit,
            number=number, scale=scale)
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


def compare(source_tokens, target_text, glossary_sources=()):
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
            count = used.get(key, 0)
            present = target_numbers.get(key, 0) > count
            if present:
                used[key] = count + 1
            elif key in target_numbers or ("e" not in key and number in loose_numbers):
                # The same value appears fewer times, or inside another token. A power of ten is not
                # accepted this way: 3 × 10^-5 is not kept by a "3" somewhere else in the paragraph.
                present = True
            if not present and token.get("scale"):
                value = float(number) * MULTIPLIERS[token["scale"]]
                present = any(abs(v - value) <= 1e-9 * max(1.0, value) for v in zh_values) or \
                    ("%g" % value) in loose_numbers
            if not present and re.match(r"^\d+$", number) and int(number) <= 10 and not token["unit"] and \
                    "e" not in key:
                present = any(c in target for c in ZH_DIGITS[int(number)])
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
                base = re.match(r"^(%s)" % _UNIT_ALT, unit)
                if base and base.group(1) != unit:
                    aliases += [base.group(1)] + [a for a in UNITS.get(base.group(1), "").split("|") if a]
                compact = target_nospace.replace("^", "").replace("µ", "μ")
                if not any(alias.replace("^", "") in compact for alias in aliases):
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
    return findings


def negation_findings(source_text, target_text):
    """Cues of negation, limits, hedging and logic in the source that have no counterpart in the target."""
    findings = []
    low = prep(source_text).lower()
    for pattern, zh, name in NEGATION_CUES:
        hits = re.findall(pattern, low)
        if not hits:
            continue
        if not any(word in target_text for word in zh.split("|")):
            findings.append({"kind": "logic", "raw": "/".join(sorted(set(h.strip() for h in hits)))[:60],
                             "level": "warn", "cue": name,
                             "message": "原文的%s表达在译文中没有找到常见的对应说法" % CUE_LABEL.get(name, name)})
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
