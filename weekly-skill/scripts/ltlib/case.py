"""The case: case.json, task.md, the output contract and the materials.

Nothing here assumes field names. The contract is searched for, its shape is normalized, and every
string of the case that names an existing file is treated as a material. What cannot be found is
reported, never guessed.
"""
import json
import os
import re

from .extract import DOC_EXT, JSON_EXT, detect_type, read_text_file
from .terms import parse_glossary_value

CONTRACT_KEY_RE = re.compile(
    r"^(output[_\- ]?contract|output[_\- ]?schema|output[_\- ]?spec|output[_\- ]?format|expected[_\- ]?outputs?|"
    r"required[_\- ]?outputs?|required[_\- ]?fields|result[_\- ]?schema|result[_\- ]?contract|deliverables?|"
    r"outputs?)$", re.I)
GLOSSARY_NAME_RE = re.compile(r"glossar|terminolog|termbase|term[_\- ]?(list|table|base|bank)|术语|词表|词汇表", re.I)
GLOSSARY_KEY_RE = re.compile(r"^(glossary|terminology|terms?|term[_\- ]?(list|table|base)|术语表?|词表)$", re.I)
SKIP_NAME_RE = re.compile(r"^(case\.json|task\.md|readme(\..*)?|resources\.ya?ml|license.*|result\.json)$", re.I)
SOURCE_KEY_RE = re.compile(r"paper|source|material|document|article|pdf|text|content|manuscript|原文|文献|材料|论文", re.I)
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
        meta = case.get("meta") or case.get("metadata")
        if isinstance(meta, dict):
            for key in ID_KEYS:
                value = meta.get(key)
                if isinstance(value, (str, int)) and str(value).strip():
                    return str(value).strip(), "case.json 字段 meta.%s" % key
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
        return json.dumps(value, ensure_ascii=False)[:400]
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
        for key in ("fields", "required_fields", "required", "keys", "outputs"):
            if isinstance(contract.get(key), (list, dict)) and contract[key]:
                inner = parse_contract(contract[key])
                if inner:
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
                continue
            key = json_path.rsplit(".", 1)[-1]
            if CONTRACT_KEY_RE.match(key.split("[")[0]) or "output_contract" in json_path:
                continue
            if len(stripped) >= 400 and len(stripped.split()) >= 40 or \
                    (len(stripped) >= 200 and SOURCE_KEY_RE.search(key) and not
                     re.search(r"task|instruction|prompt|requirement|description|rubric|说明|要求|任务", key, re.I)):
                inline.append({"json_path": json_path, "chars": len(stripped), "text": stripped,
                               "role": "document" if SOURCE_KEY_RE.search(key) else "text"})
    documents = [f for f in files if f["role"] == "document" and f["type"] != "json"]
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
        primary = {"inline": True, "json_path": best["json_path"], "chars": best["chars"], "name":
                   "case.json " + best["json_path"], "type": "inline"}
    elif json_docs:
        primary = max(json_docs, key=lambda f: f["bytes"])
    return {"files": files, "inline": inline, "glossaries": [f for f in files if f["role"] == "glossary"],
            "glossary_values": glossary_values, "primary": primary}


def case_glossary_entries(materials):
    """Entries of the glossaries that came with the case, with where each one came from."""
    from .terms import load_glossary_file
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
            blob += "\n" + json.dumps({k: v for k, v in case.items() if isinstance(v, (str, int, float))},
                                      ensure_ascii=False)[:6000]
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
