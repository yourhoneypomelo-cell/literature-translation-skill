"""Terminology: candidates, glossary files, locking, enforcement and backfill.

A glossary entry is {"source", "target", "avoid", "note", "origin"}. Once locked, every paragraph whose
source holds the term must hold the target in its translation. A translation that uses a listed
"avoid" variant is corrected by the script, and the change is recorded.

Working format, one entry per line, written by the translator:

    graphene oxide => 氧化石墨烯 | avoid: 石墨烯氧化物; 氧化的石墨烯 | note: 首次出现括注 GO

Tab-separated files, CSV, JSON and Markdown tables are read as well, so that a glossary from a case
or from another project can be used as it is.
"""
import csv
import io
import json
import os
import re

from .textutil import cjk_count, guess_lang, squeeze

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


def norm_key(term):
    return re.sub(_TERM_JOIN, " ", term.strip().lower())


def _entry(source, target="", note="", avoid=(), origin="agent"):
    return {"source": squeeze(source), "target": squeeze(target), "note": squeeze(note),
            "avoid": [squeeze(a) for a in avoid if squeeze(a)], "origin": origin}


def _split_avoid(text):
    return [part for part in re.split(r"[;\uff1b\u3001|/]+", text) if part.strip()]


def parse_glossary_text(text, origin="agent"):
    """Parse glossary lines in any supported form. Returns (entries, problems)."""
    entries = []
    problems = []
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
            continue                                   # header row
        source = cells[0].strip("`*\"\u201c\u201d ")
        target = cells[1].strip("`*\"\u201c\u201d ") if len(cells) > 1 else ""
        note = ""
        avoid = []
        for cell in cells[2:]:
            cell = cell.strip()
            lowered = cell.lower()
            if re.match(r"^(avoid|forbid|forbidden|variants?|避免|禁用|勿用|不用)\s*[:\uff1a]", lowered):
                avoid.extend(_split_avoid(cell.split(":", 1)[-1] if ":" in cell else cell.split("\uff1a", 1)[-1]))
            elif re.match(r"^(note|basis|remark|备注|说明|依据|注)\s*[:\uff1a]", lowered):
                note = (note + " " + re.split(r"[:\uff1a]", cell, 1)[-1]).strip()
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
        for row in csv.reader(io.StringIO(text)):
            if len(row) >= 2 and row[0].strip() and row[1].strip():
                if row[0].strip().lower() in ("source", "term", "english", "en", "原文", "术语"):
                    continue
                entries.append(_entry(row[0], row[1], row[2] if len(row) > 2 else "", (), origin))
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
    term = term.strip()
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
        work = text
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


# --- candidates ----------------------------------------------------------------------------------

def _tokens(text):
    return _WORD_RE.findall(text)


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


def mine_candidates(segments, known=(), seed=(), limit=40):
    """Rank term candidates of a document.

    `known` are entries that are already decided, for example from the case. `seed` are entries of a
    reusable glossary. Returns a list of {"term", "count", "where", "first", "suggest", "origin"}.
    """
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
        if segment["kind"] in ("paragraph", "list_item", "footnote"):
            # Rows of a table that slipped through as paragraphs have almost no function words.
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
                    if any(len(t) < 2 for t in gram):
                        continue
                    inner = gram[1:-1]
                    if any(t in STOPWORDS and t not in INNER_OK for t in inner):
                        continue
                    if size == 2 and (gram[0] in STOPWORDS or gram[1] in STOPWORDS):
                        continue
                    key = " ".join(gram)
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
        form = max(forms[key].items(), key=lambda item: item[1])[0]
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
