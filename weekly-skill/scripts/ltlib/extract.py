"""Text extraction from the materials of a case.

Two shapes come out of this module, both called an IR (intermediate representation):

layout IR, for PDF and OCR
    {"method", "layout": True, "page_count", "pages": [{"number", "width", "height", "chars",
     "image_ratio", "blocks": [{"page", "x0", "y0", "x1", "y1", "lines": [{"text", "x0", "y0",
     "x1", "y1", "size", "bold", "math"}]}]}], "warnings", "attempts"}

logical IR, for Markdown, plain text, LaTeX, HTML, XML, DOCX and JSON
    {"method", "layout": False, "blocks": [{"text", "kind_hint", "level", "page", "source_ref"}],
     "warnings", "attempts"}

Every extractor is optional. The first one that works is used, the others are listed in "attempts"
with the reason they were skipped, so a run can always say how the text was obtained.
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

from .textutil import ends_sentence, join_lines, normalize_text, squeeze, to_superscript, vocabulary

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

MATH_FONT_RE = re.compile(
    r"cmmi|cmsy|cmex|msbm|msam|symbol|mtsy|mtex|mtmi|rmtmi|mathematicalpi|cambria\s*math|stix.*math|"
    r"lmmath|math|rsfs|eufm|wasy|stmary|txsy|pxsy|esint|euex", re.I)
SUPER_CORE_RE = re.compile(r"^[0-9,\-\u2013\u2212+ ]+$")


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
                parts = []
                total = 0
                bold = 0
                math = 0
                sizes = {}
                spans = raw_line.get("spans", [])
                largest = max([float(s.get("size") or 0.0) for s in spans if (s.get("text") or "").strip()]
                              or [0.0])
                for span in spans:
                    text = span.get("text") or ""
                    if not text:
                        continue
                    flags = int(span.get("flags") or 0)
                    font = span.get("font") or ""
                    core = text.strip()
                    count = len(core)
                    # The superscript flag alone is not reliable: in a line that starts with a subscript
                    # every other span is flagged. A real superscript is also set in a smaller size.
                    superscript = bool(flags & 1) and float(span.get("size") or 0.0) <= 0.82 * largest
                    if superscript and core and len(core) <= 14 and SUPER_CORE_RE.match(core):
                        text = text.replace(core, to_superscript(core))
                    parts.append(text)
                    total += count
                    if not superscript:
                        key = round(float(span.get("size") or 0.0), 1)
                        sizes[key] = sizes.get(key, 0) + count
                    if flags & 16 or "bold" in font.lower() or font.lower().endswith(("-b", ".b", "-bd")):
                        bold += count
                    if MATH_FONT_RE.search(font):
                        math += count
                text = normalize_text("".join(parts))
                if not text.strip():
                    continue
                x0, y0, x1, y1 = raw_line["bbox"]
                # The size of a line is the size most of its characters have, superscripts left out, so
                # that citation marks and exponents do not make a line look smaller than its neighbours.
                dominant = max(sizes.items(), key=lambda item: item[1])[0] if sizes else round(largest, 1)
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
            "blocks": order_blocks(blocks, width, height),
        })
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


def _pdf_pdftotext_bbox(path, pages, deadline):
    if not shutil.which("pdftotext"):
        raise ExtractError("pdftotext is not installed")
    data = _run(["pdftotext", "-bbox-layout", "-enc", "UTF-8", path, "-"], _timeout(deadline))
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
                word_texts = [w.text or "" for w in line.iter("word")]
                content = normalize_text(" ".join(t for t in word_texts if t))
                if not content.strip():
                    continue
                y0 = float(line.get("yMin") or 0)
                y1 = float(line.get("yMax") or 0)
                x0 = float(line.get("xMin") or 0)
                x1 = float(line.get("xMax") or 0)
                # A line much taller than wide is text set sideways, such as a preprint stamp.
                rotated = (y1 - y0) > 2.5 * max(1.0, x1 - x0) and len(content) >= 6
                lines.append({"text": content, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                              "size": round((y1 - y0) * 0.75, 2) if not rotated else 0.0, "bold": False,
                              "math": 0.0, "rotated": rotated})
            if lines:
                blocks.append({"page": number, "x0": float(block.get("xMin") or 0),
                               "y0": float(block.get("yMin") or 0), "x1": float(block.get("xMax") or 0),
                               "y1": float(block.get("yMax") or 0), "lines": lines})
        chars = sum(len(line["text"]) for block in blocks for line in block["lines"])
        out_pages.append({"number": number, "width": width, "height": height, "chars": chars,
                          "image_ratio": 0.0, "blocks": order_blocks(blocks, width, height)})
    return {"method": "pdftotext-bbox", "layout": True, "page_count": number, "pages": out_pages,
            "warnings": ["font sizes are estimated from line heights"], "meta": {}}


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
    if not shutil.which("pdftotext"):
        raise ExtractError("pdftotext is not installed")
    data = _run(["pdftotext", "-enc", "UTF-8", path, "-"], _timeout(deadline))
    parts = data.decode("utf-8", "replace").split("\f")
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    texts = [(i + 1, part) for i, part in enumerate(parts) if not pages or (i + 1) in pages]
    return _plain_ir("pdftotext", texts, len(parts))


def _pdf_mutool(path, pages, deadline):
    if not shutil.which("mutool"):
        raise ExtractError("mutool is not installed")
    data = _run(["mutool", "draw", "-F", "txt", "-o", "-", path], _timeout(deadline))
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

def order_blocks(blocks, width, height):
    """Order the text blocks of one page: full-width blocks by height, columns left before right."""
    blocks = [b for b in blocks if b.get("x0") is not None]
    if len(blocks) < 2:
        return blocks
    left_edge = min(b["x0"] for b in blocks)
    right_edge = max(b["x1"] for b in blocks)
    content = max(1.0, right_edge - left_edge)
    middle = (left_edge + right_edge) / 2.0
    slack = 0.03 * content

    def weight(block):
        return sum(len(line["text"]) for line in block["lines"])

    def is_wide(block):
        return (block["x1"] - block["x0"]) > 0.62 * content or \
            (block["x0"] < middle - slack and block["x1"] > middle + slack and
             (block["x1"] - block["x0"]) > 0.45 * content)

    narrow = [b for b in blocks if not is_wide(b)]
    left = [b for b in narrow if b["x1"] <= middle + slack]
    right = [b for b in narrow if b["x0"] >= middle - slack]
    left_weight = sum(weight(b) for b in left)
    right_weight = sum(weight(b) for b in right)
    two_columns = (len(left) >= 2 and len(right) >= 2 and
                   min(left_weight, right_weight) >= 0.2 * max(left_weight, right_weight) and
                   (len(left) + len(right)) >= 0.7 * len(narrow))
    if not two_columns:
        return sorted(blocks, key=lambda b: (round(b["y0"] / 3.0), b["x0"]))
    ordered = []
    band = []

    def flush():
        band_left = sorted((b for b in band if (b["x0"] + b["x1"]) / 2.0 < middle), key=lambda b: b["y0"])
        band_right = sorted((b for b in band if (b["x0"] + b["x1"]) / 2.0 >= middle), key=lambda b: b["y0"])
        ordered.extend(band_left)
        ordered.extend(band_right)
        del band[:]

    for block in sorted(blocks, key=lambda b: (b["y0"], b["x0"])):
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
    return ordered


# --- OCR -----------------------------------------------------------------------------------------

def ocr_available():
    """Return a description of the OCR route that can run here, or None."""
    renderer = None
    try:
        import fitz  # noqa: F401
        renderer = "pymupdf"
    except Exception:  # noqa: BLE001
        if shutil.which("pdftoppm"):
            renderer = "pdftoppm"
        elif shutil.which("mutool"):
            renderer = "mutool"
    engine = None
    if shutil.which("tesseract"):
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
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, timeout=10)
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
        out = subprocess.run(["tesseract", name, "stdout", "-l", lang, "--psm", "3"],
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
            if not shutil.which("pdftoppm"):
                raise ExtractError("no renderer for OCR: PyMuPDF and pdftoppm are both missing")
            info = subprocess.run(["pdfinfo", path], capture_output=True, timeout=20) \
                if shutil.which("pdfinfo") else None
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
                    _run(["pdftoppm", "-r", "200", "-png", "-f", str(number), "-l", str(number),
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
            if _MD_TABLE_RE.match(line):
                flush()
                rows = []
                while index < len(lines) and _MD_TABLE_RE.match(lines[index]):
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
                    joined = squeeze(item.replace("\n", " "))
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
            joined = squeeze(text[match.end():end].replace("\n", " "))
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


_TEXT_KEYS = ("text", "content", "source", "source_text", "paragraph", "sentence", "en", "src", "original",
              "body", "value")
_ID_KEYS = ("id", "pid", "para_id", "paragraph_id", "segment_id", "index", "no", "idx")
_KIND_KEYS = ("kind", "type", "role", "tag")


def logical_from_json_value(value, path="$"):
    """Blocks from JSON material: a list of paragraphs, or an object that holds one."""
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
                if text_key:
                    ident = next((str(item[k]) for k in _ID_KEYS if k in item and item[k] not in (None, "")), None)
                    kind = next((str(item[k]).lower() for k in _KIND_KEYS if isinstance(item.get(k), str)), None)
                    hint = kind if kind in ("heading", "title", "caption", "formula", "table", "reference",
                                            "list_item", "footnote") else None
                    page = item.get("page") if isinstance(item.get("page"), int) else None
                    blocks.append(_block(squeeze(normalize_text(item[text_key])), hint, page=page,
                                         source_ref=ident or ref))
                else:
                    blocks.extend(logical_from_json_value(item, ref))
            elif isinstance(item, list):
                blocks.extend(logical_from_json_value(item, ref))
        return blocks
    if isinstance(value, dict):
        for key in ("paragraphs", "segments", "sections", "pages", "blocks", "content", "body", "text",
                    "source_text", "document", "material"):
            if key in value and isinstance(value[key], (list, dict, str)):
                found = logical_from_json_value(value[key], "%s.%s" % (path, key))
                if found:
                    if isinstance(value.get("title"), str) and value["title"].strip():
                        found.insert(0, _block(squeeze(value["title"]), "title",
                                               source_ref="%s.title" % path))
                    return found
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
                     indent=1))
