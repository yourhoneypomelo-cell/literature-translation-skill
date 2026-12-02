"""Case discovery, contract-driven result.json assembly, reader reports, and run state.

Only the Python standard library is required.
"""
import json
import math
import os
import re
import sys
import time

from lt_check import load_glossary_file, parse_glossary_value
from lt_intake import DOC_EXT, JSON_EXT, detect_type, read_text_file
from lt_check import SKILL_NAME, __version__, cjk_count, shorten, split_sentences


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
