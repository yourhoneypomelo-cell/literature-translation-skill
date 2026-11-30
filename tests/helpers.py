"""Shared test helpers: import path, scratch folders, a synthetic two-column PDF, a CLI runner.

Everything a test writes goes under `.tmp/test-work/`, which the workspace tool does not watch.
"""
import json
import os
import shutil
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(ROOT, "weekly-skill")
SCRIPTS = os.path.join(SKILL_DIR, "scripts")
LT = os.path.join(SCRIPTS, "lt.py")
SCRATCH = os.path.join(ROOT, ".tmp", "test-work")

if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

try:
    import fitz  # PyMuPDF, only needed to build the PDF fixture
    HAVE_FITZ = True
except Exception:  # noqa: BLE001
    fitz = None
    HAVE_FITZ = False


def scratch(name):
    """Return an empty scratch folder for one test."""
    path = os.path.join(SCRATCH, name)
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path, exist_ok=True)
    return path


def write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def run_lt(args, input_dir, work_dir, output_dir):
    """Run lt.py as the agent would. Returns (exit code, stdout)."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("LT_INPUT_DIR", None)
    env.pop("LT_WORK_DIR", None)
    env.pop("LT_OUTPUT_DIR", None)
    command = [sys.executable, "-B", LT] + list(args) + ["--input", input_dir, "--work", work_dir,
                                                        "--output", output_dir]
    proc = subprocess.run(command, capture_output=True, env=env, timeout=120)
    return proc.returncode, proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")


LEFT = 54.0
RIGHT_COLUMN = 318.0
COLUMN_WIDTH = 240.0
LINE = 12.0


def _put_lines(page, x, y, lines, size=10.0, font="helv"):
    """Write lines of text one under another. Returns the y below the last line."""
    for line in lines:
        page.insert_text((x, y), line, fontsize=size, fontname=font)
        y += LINE if size <= 10.5 else size + 3
    return y


def build_two_column_pdf(path):
    """Write a three-page, two-column paper with the layout traps the segmenter must handle.

    Page 1: title, author line, full-width abstract, a paragraph that runs from the bottom of the left
    column to the top of the right column with a word split by a hyphen, a figure caption.
    Page 2: a paragraph that ends on page 3, a display equation with its number.
    Page 3: the end of that paragraph, then the reference list.
    Every page has a running header, and pages carry page numbers.
    """
    doc = fitz.open()
    header = "Journal of Test Results 12 (2026) 100-110"

    def new_page(number):
        page = doc.new_page(width=612, height=792)
        page.insert_text((LEFT, 40), header, fontsize=8, fontname="helv")
        page.insert_text((300, 770), str(number), fontsize=9, fontname="helv")
        return page

    page = new_page(1)
    page.insert_text((LEFT, 90), "Thermal stability of layered oxide cathodes", fontsize=17, fontname="hebo")
    page.insert_text((LEFT, 112), "A. Author, B. Writer and C. Scholar", fontsize=10, fontname="helv")
    page.insert_text((LEFT, 126), "Department of Chemistry, Test University, Beijing 100029, China",
                     fontsize=9, fontname="helv")
    page.insert_text((LEFT, 160), "Abstract", fontsize=11, fontname="hebo")
    _put_lines(page, LEFT, 178, [
        "Layered oxide cathodes lose capacity when they are heated above 200 °C. We measured the heat flow of",
        "charged cathodes with differential scanning calorimetry (DSC) and found an onset temperature of 215 °C.",
        "The capacity retention after 500 cycles was 91.5%, which is 4 times better than the reference [1, 2].",
    ])
    page.insert_text((LEFT, 240), "1 Introduction", fontsize=11, fontname="hebo")
    y = _put_lines(page, LEFT, 258, [
        "Lithium-ion batteries power most portable devices",
        "and electric vehicles [3]. Their safety depends on",
        "the thermal stability of the cathode material.",
    ])
    y = _put_lines(page, LEFT, y + 10, [
        "   Differential scanning calorimetry is the standard",
        "tool for this purpose. It records the heat that a",
        "sample releases while the temperature rises at a",
        "constant rate, and the onset of the exotherm marks",
        "the point where the cathode begins to decom-",
    ])
    # The same paragraph goes on at the top of the right column.
    y2 = _put_lines(page, RIGHT_COLUMN, 258, [
        "pose and to release oxygen into the electrolyte.",
    ])
    y2 = _put_lines(page, RIGHT_COLUMN, y2 + 10, [
        "   Figure 1 shows the heat flow of three samples.",
        "The onset shifts from 215 °C to 242 °C when the",
        "nickel content decreases from 80% to 60%.",
    ])
    page.insert_text((RIGHT_COLUMN, 420), "Figure 1: Heat flow of charged cathodes measured at 5 K/min.",
                     fontsize=8, fontname="helv")

    page = new_page(2)
    page.insert_text((LEFT, 90), "2 Methods", fontsize=11, fontname="hebo")
    y = _put_lines(page, LEFT, 108, [
        "Cathodes were charged to 4.3 V and washed with",
        "dimethyl carbonate. The heat flow q was converted",
        "to the reaction enthalpy with",
    ])
    page.insert_text((LEFT + 60, y + 14), "H = q / m", fontsize=10, fontname="helv")
    page.insert_text((LEFT + 210, y + 14), "(1)", fontsize=10, fontname="helv")
    y = _put_lines(page, LEFT, y + 40, [
        "where m is the mass of the sample. Three cells were",
        "measured for each composition.",
    ])
    y2 = _put_lines(page, RIGHT_COLUMN, 108, [
        "   The enthalpy of the nickel-rich sample was",
        "1250 J/g, which agrees with earlier reports [4]. The",
        "value did not change when the scan rate was halved,",
        "so the reaction is not limited by heat transfer, and",
        "the kinetic parameters can be taken from a single",
    ])

    page = new_page(3)
    y = _put_lines(page, LEFT, 90, [
        "scan without a correction for thermal lag.",
    ])
    page.insert_text((LEFT, y + 20), "References", fontsize=11, fontname="hebo")
    _put_lines(page, LEFT, y + 40, [
        "[1] A. Author, J. Power Sources 400, 12 (2020).",
        "[2] B. Writer, Electrochim. Acta 300, 45 (2021).",
        "[3] C. Scholar, Nature 500, 100 (2019).",
        "[4] D. Fellow, Chem. Mater. 30, 77 (2018).",
    ], size=9)
    doc.save(path)
    doc.close()
    return path


def build_scanned_pdf(path):
    """Write a one-page PDF that holds only a picture, as a scanner would."""
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 260), False)
    pix.clear_with(235)
    page.insert_image(fitz.Rect(40, 40, 572, 752), pixmap=pix)
    doc.save(path)
    doc.close()
    return path


def build_docx(path, paragraphs):
    """Write a minimal DOCX. `paragraphs` is a list of (style or None, text)."""
    body = []
    for style, text in paragraphs:
        props = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
        body.append('<w:p>%s<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (props, text))
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body>%s</w:body></w:document>' % "".join(body))
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document)
    return path


SAMPLE_MARKDOWN = """# Graphene Oxide Membranes for Water Desalination

## Abstract

Graphene oxide (GO) membranes reject 97.3% of NaCl at 5 bar [1, 2]. The water flux reaches
12.5 L m^-2 h^-1 (Fig. 2a), which is 3 times higher than that of commercial membranes.
Graphene oxide is not stable in strong base, unless it is cross-linked.

## 1. Introduction

Water scarcity affects more than 2 billion people [3]. Reverse osmosis (RO) is the dominant
desalination technology. The energy consumption of reverse osmosis is about 3.5 kWh per cubic
metre, as reported by Smith et al. (2020).

$$ J = A (\\Delta P - \\Delta \\pi) $$

where J is the water flux and A is the water permeability, see Eq. (1) and Table 1.

Table 1: Performance of the graphene oxide membranes.

## References

[1] Smith J. et al. Nature 2020, 580, 100.
[2] Lee K. et al. Science 2021, 371, 200.
[3] UN Water Report 2019.
"""

SAMPLE_CASE = {
    "case_id": "unit-case-01",
    "domain_label": "materials science",
    "materials": {"paper": "paper.md", "glossary": "glossary.tsv"},
    "output_contract": {
        "translation": "string: the full translation",
        "bilingual_alignment": "array: paragraph pairs with their source location",
        "glossary": "array",
        "verification": "object",
        "status": "string",
        "sources": "array",
        "uncertainty": "array",
        "change_records": "array",
        "answer_summary": "string: one sentence on the main finding",
    },
}

SAMPLE_TASK = "# 任务\n\n请把 paper.md 翻译成中文，输出段落级双语对照，并给出术语表。\n"
SAMPLE_GLOSSARY = "source\ttarget\ngraphene oxide\t氧化石墨烯\nreverse osmosis\t反渗透\n"

GOOD_TRANSLATION = {
    "title": "用于海水淡化的氧化石墨烯膜",
    "Abstract": "摘要",
    "abstract": ("氧化石墨烯（graphene oxide，GO）膜在 5 bar 下对 NaCl 的截留率为 97.3% [1, 2]。水通量达到 "
                 "12.5 L m^-2 h^-1（图 2a），是商用膜的 3 倍。氧化石墨烯在强碱中不稳定，除非经过交联。"),
    "1. Introduction": "1. 引言",
    "intro": ("水资源短缺影响着超过 20 亿人 [3]。反渗透（reverse osmosis，RO）是主流的海水淡化技术。"
              "据 Smith et al.（2020）报道，反渗透的能耗约为每立方米 3.5 kWh。"),
    "where": "其中 J 为水通量，A 为水渗透系数，见式 (1) 和表 1。",
    "caption": "表 1：氧化石墨烯膜的性能。",
    "References": "参考文献",
}


def make_case(name, markdown=SAMPLE_MARKDOWN, case=None, glossary=SAMPLE_GLOSSARY, task=SAMPLE_TASK):
    """Create a case folder with input, work and output. Returns (input, work, output)."""
    base = scratch(name)
    input_dir = os.path.join(base, "input")
    write(os.path.join(input_dir, "case.json"), json.dumps(case or SAMPLE_CASE, ensure_ascii=False, indent=1))
    write(os.path.join(input_dir, "task.md"), task)
    write(os.path.join(input_dir, "paper.md"), markdown)
    if glossary:
        write(os.path.join(input_dir, "glossary.tsv"), glossary)
    return input_dir, os.path.join(base, "work"), os.path.join(base, "output")


def translate_sample(segments):
    """A correct Chinese translation of SAMPLE_MARKDOWN, keyed by segment ID."""
    out = {}
    for segment in segments:
        if not segment.get("translate"):
            continue
        text = segment["text"]
        if segment["kind"] == "title":
            out[segment["id"]] = GOOD_TRANSLATION["title"]
        elif segment["kind"] == "heading":
            out[segment["id"]] = GOOD_TRANSLATION[text]
        elif segment["kind"] == "caption":
            out[segment["id"]] = GOOD_TRANSLATION["caption"]
        elif text.startswith("Graphene oxide (GO)"):
            out[segment["id"]] = GOOD_TRANSLATION["abstract"]
        elif text.startswith("Water scarcity"):
            out[segment["id"]] = GOOD_TRANSLATION["intro"]
        elif text.startswith("where J"):
            out[segment["id"]] = GOOD_TRANSLATION["where"]
    return out


def translation_file(translations):
    return "\n\n".join("@@ %s\n%s" % (sid, text) for sid, text in translations.items()) + "\n"
