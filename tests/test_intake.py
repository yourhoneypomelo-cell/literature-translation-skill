"""Source intake: extraction, paragraph reconstruction, numbering, sentences, terms and the case.

Covers AC4 and AC7 of docs/specs/translation-skill/requirements.md.
"""
import json
import os
import subprocess
import unittest
from unittest import mock

from tests import helpers
from tests.helpers import HAVE_FITZ, make_case, read_json, run_lt, scratch, write

from ltlib import case as caselib  # noqa: E402
from ltlib import extract, segment, terms, textutil  # noqa: E402


class SentenceSplitting(unittest.TestCase):
    def test_abbreviations_do_not_split(self):
        text = ("As shown in Fig. 2, the rate rose by 3.5 nm per cycle, i.e. it doubled. "
                "Smith et al. reported the same trend. However, the yield fell.")
        self.assertEqual(textutil.split_sentences_en(text), [
            "As shown in Fig. 2, the rate rose by 3.5 nm per cycle, i.e. it doubled.",
            "Smith et al. reported the same trend.",
            "However, the yield fell.",
        ])

    def test_et_al_before_a_new_sentence(self):
        text = "The effect was first seen by Jones et al. The mechanism is still debated."
        self.assertEqual(len(textutil.split_sentences_en(text)), 2)

    def test_superscript_citation_after_the_period(self):
        text = "Many states are dominated by one function.\u00b3\u2075\u207b\u00b3\u2079 In these cases the cost is low."
        parts = textutil.split_sentences_en(text)
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[0].endswith("\u00b3\u2075\u207b\u00b3\u2079"))

    def test_unit_letter_ends_a_sentence_but_an_initial_does_not(self):
        text = "Cathodes degrade above 200 \u00b0C. The gap closes at 300 K. It was shown by J. Smith in 2020."
        self.assertEqual(len(textutil.split_sentences_en(text)), 3)

    def test_chinese_sentences(self):
        text = "氧化石墨烯膜的截留率为 97.3%。水通量达到 12.5 L。它稳定吗？是的！"
        self.assertEqual(len(textutil.split_sentences_zh(text)), 4)

    def test_ends_sentence_accepts_a_trailing_citation(self):
        self.assertTrue(textutil.ends_sentence("localized orbitals.\u00b2\u2079\u207b\u00b3\u2075"))
        self.assertTrue(textutil.ends_sentence("as reported before. [12, 13]"))
        self.assertFalse(textutil.ends_sentence("the point where the cathode begins to decom-"))


class JoiningLines(unittest.TestCase):
    def test_soft_hyphen_is_removed_and_compound_is_kept(self):
        vocab = textutil.vocabulary(["the computation of interactions is energy efficient and low-cost"])
        joined = textutil.join_lines(
            ["membrane desalination is energy-", "efficient and low-", "cost; the com-", "putation of inter-",
             "actions"], vocab)
        self.assertEqual(joined, "membrane desalination is energy-efficient and low-cost; "
                                 "the computation of interactions")

    def test_hyphenated_name_split_at_a_line_end(self):
        self.assertEqual(textutil.join_lines(["energy provided by CSF-", "ROKS theory"]),
                         "energy provided by CSF-ROKS theory")

    def test_chinese_lines_join_without_a_space(self):
        self.assertEqual(textutil.join_lines(["氧化石墨烯膜的", "截留率很高"]), "氧化石墨烯膜的截留率很高")


@unittest.skipUnless(HAVE_FITZ, "PyMuPDF is needed to build the PDF fixture")
class TwoColumnPdf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = scratch("intake-pdf")
        cls.path = helpers.build_two_column_pdf(os.path.join(folder, "two_column.pdf"))
        cls.ir = extract.extract_document(cls.path)
        cls.segments, cls.dropped, cls.stats = segment.build_segments(cls.ir, "zh")
        cls.by_text = {s["text"][:40]: s for s in cls.segments}

    def find(self, start):
        hits = [s for s in self.segments if s["text"].startswith(start)]
        self.assertEqual(len(hits), 1, "expected one segment starting with %r" % start)
        return hits[0]

    def test_text_layer_is_read(self):
        self.assertEqual(self.ir["method"], "pymupdf")
        self.assertEqual(self.ir["page_count"], 3)
        self.assertEqual(self.ir["text_layer"]["scanned_pages"], [])

    def test_ids_are_sequential_and_unique(self):
        ids = [s["id"] for s in self.segments]
        self.assertEqual(ids, ["P%03d" % (i + 1) for i in range(len(ids))])

    def test_title_front_matter_and_headings(self):
        self.assertEqual(self.find("Thermal stability")["kind"], "title")
        self.assertEqual(self.find("A. Author")["kind"], "front_matter")
        self.assertFalse(self.find("Department of Chemistry")["translate"])
        for heading in ("Abstract", "1 Introduction", "2 Methods", "References"):
            self.assertEqual(self.find(heading)["kind"], "heading")

    def test_running_header_and_page_numbers_are_dropped_and_listed(self):
        texts = " ".join(s["text"] for s in self.segments)
        self.assertNotIn("Journal of Test Results", texts)
        reasons = [d["reason"] for d in self.dropped]
        self.assertEqual(len([d for d in self.dropped if "Journal of Test Results" in d["text"]]), 3)
        self.assertEqual(len([r for r in reasons if r == "页码"]), 3)

    def test_paragraph_is_joined_across_columns_with_the_split_word_repaired(self):
        paragraph = self.find("Differential scanning calorimetry is the standard")
        self.assertIn("joined_across_columns", paragraph["flags"])
        self.assertIn("begins to decompose and to release oxygen into the electrolyte.", paragraph["text"])
        self.assertNotIn("decom-", paragraph["text"])

    def test_left_column_is_read_before_right_column(self):
        order = [s["text"][:20] for s in self.segments]
        self.assertLess(order.index("Lithium-ion batterie"), order.index("Figure 1 shows the h"))

    def test_paragraph_is_joined_across_pages(self):
        paragraph = self.find("The enthalpy of the nickel-rich sample")
        self.assertIn("joined_across_pages", paragraph["flags"])
        self.assertEqual((paragraph["page"], paragraph["page_end"]), (2, 3))
        self.assertTrue(paragraph["text"].endswith("from a single scan without a correction for thermal lag."))

    def test_sentence_about_a_figure_is_a_paragraph_and_the_caption_is_a_caption(self):
        self.assertEqual(self.find("Figure 1 shows the heat flow")["kind"], "paragraph")
        self.assertEqual(self.find("Figure 1: Heat flow")["kind"], "caption")

    def test_display_formula_is_kept_as_source_between_the_parts_of_its_sentence(self):
        formula = self.find("H = q / m")
        self.assertEqual(formula["kind"], "formula")
        self.assertFalse(formula["translate"])
        self.assertIn("(1)", formula["text"])
        index = self.segments.index(formula)
        self.assertIn("continues_into_formula", self.segments[index - 1]["flags"])
        self.assertIn("continues_after_formula", self.segments[index + 1]["flags"])

    def test_reference_list_is_split_and_kept_as_source(self):
        references = [s for s in self.segments if s["kind"] == "reference"]
        self.assertEqual(len(references), 4)
        self.assertTrue(all(not r["translate"] for r in references))
        self.assertTrue(references[0]["text"].startswith("[1] A. Author"))

    def test_sentences_of_the_abstract(self):
        abstract = self.find("Layered oxide cathodes lose capacity")
        self.assertEqual(abstract["role"], "abstract")
        self.assertEqual(len(abstract["sentences"]), 3)


@unittest.skipUnless(HAVE_FITZ, "PyMuPDF is needed to build the PDF fixture")
class ScannedPdf(unittest.TestCase):
    def test_a_pdf_without_text_layer_is_reported_not_invented(self):
        folder = scratch("intake-scan")
        path = helpers.build_scanned_pdf(os.path.join(folder, "scan.pdf"))
        ir = extract.extract_document(path, allow_ocr=False)
        self.assertEqual(ir["text_layer"]["chars"], 0)
        self.assertEqual(ir["text_layer"]["scanned_pages"], [1])
        self.assertTrue(any("no text layer" in w for w in ir["warnings"]))
        segments, _, _ = segment.build_segments(ir, "zh")
        self.assertEqual(segments, [])

    def with_ocr(self, recognize):
        """Patches that make OCR available and let `recognize(image_path)` stand in for tesseract."""
        return (mock.patch.object(extract, "ocr_available", lambda: {"renderer": "pymupdf", "engine": "tesseract"}),
                mock.patch.object(extract, "_tesseract_langs", lambda: ["eng"]),
                mock.patch.object(extract, "_ocr_image", lambda path, lang, work_dir=None: recognize(path)))

    def test_ocr_that_reads_nothing_is_reported_as_no_text_and_not_as_ocr_text(self):
        folder = scratch("intake-scan-blank")
        path = helpers.build_scanned_pdf(os.path.join(folder, "scan.pdf"))
        patches = self.with_ocr(lambda image: "  \n")
        with patches[0], patches[1], patches[2]:
            ir = extract.extract_document(path, cache_dir=folder)
        self.assertFalse(ir.get("ocr"))
        self.assertIn("recognized no text", ir["ocr_problem"])
        self.assertEqual([a["ok"] for a in ir["attempts"] if a["method"] == "ocr"], [False])
        self.assertEqual(segment.build_segments(ir, "zh")[0], [])

    def test_a_page_where_ocr_fails_is_named_and_tried_again_by_the_next_call(self):
        folder = scratch("intake-scan-two")
        path = os.path.join(folder, "scan.pdf")
        doc = helpers.fitz.open()
        for _ in range(2):
            page = doc.new_page(width=612, height=792)
            pix = helpers.fitz.Pixmap(helpers.fitz.csRGB, helpers.fitz.IRect(0, 0, 200, 260), False)
            pix.clear_with(235)
            page.insert_image(helpers.fitz.Rect(40, 40, 572, 752), pixmap=pix)
        doc.save(path)
        doc.close()

        def first_page_only(image):
            if image.endswith("0002.png"):
                raise extract.ExtractError("tesseract timed out on ocr_page_0002.png")
            return "The membrane rejects salt at a high rate and keeps a stable flux."

        patches = self.with_ocr(first_page_only)
        with patches[0], patches[1], patches[2]:
            ir = extract.extract_document(path, cache_dir=folder)
        self.assertTrue(ir["ocr"])
        self.assertEqual(ir["ocr_failed_pages"], [2])
        self.assertTrue(any("OCR failed on page 2" in w for w in ir["warnings"]))
        patches = self.with_ocr(lambda image: "Each membrane was tested at room temperature for one day.")
        with patches[0], patches[1], patches[2]:
            again = extract.extract_document(path, cache_dir=folder)
        self.assertEqual(again["ocr_failed_pages"], [])
        text = {page["number"]: " ".join(line["text"] for block in page["blocks"] for line in block["lines"])
                for page in again["pages"]}
        # Page 1 comes from the cache of the first call, page 2 from the second attempt.
        self.assertIn("rejects salt", text[1])
        self.assertIn("room temperature", text[2])


class OcrCall(unittest.TestCase):
    """tesseract is started inside the folder of the image and gets a bare ASCII file name.

    On Windows it cannot open a path with characters outside the console code page, and a project
    folder with a Chinese name is such a path.
    """

    def recognize(self, folder_name, file_name, returncode=0, stderr=b""):
        folder = scratch(folder_name)
        path = os.path.join(folder, file_name)
        with open(path, "wb") as handle:
            handle.write(b"image bytes")
        calls = []

        def fake_run(command, **kwargs):
            calls.append({"command": command, "cwd": kwargs.get("cwd"), "files": sorted(os.listdir(kwargs["cwd"]))})
            return subprocess.CompletedProcess(command, returncode, stdout="识别出的 text".encode("utf-8"),
                                               stderr=stderr)

        with mock.patch.object(extract.subprocess, "run", fake_run):
            text = extract._ocr_image(path, "eng", folder)
        return text, calls, folder

    def test_image_inside_a_folder_with_a_chinese_name(self):
        text, calls, folder = self.recognize("intake-ocr-中文目录", "ocr_page_0001.png")
        self.assertEqual(calls[0]["command"][:3], ["tesseract", "ocr_page_0001.png", "stdout"])
        self.assertEqual(calls[0]["cwd"], folder)
        self.assertEqual(text, "识别出的 text")

    def test_image_with_a_chinese_file_name_is_copied_to_an_ascii_name_first(self):
        text, calls, folder = self.recognize("intake-ocr-name", "扫描页.PNG")
        self.assertEqual(calls[0]["command"][1], "ocr_input.png")
        self.assertIn("ocr_input.png", calls[0]["files"])
        self.assertNotIn("ocr_input.png", os.listdir(folder))
        self.assertEqual(text, "识别出的 text")

    def test_failure_carries_the_message_of_the_engine(self):
        with self.assertRaises(extract.ExtractError) as caught:
            self.recognize("intake-ocr-fail", "page.png", 1, b"Error, cannot read input file\r\nError during processing.\r\n")
        self.assertIn("tesseract exited 1: Error, cannot read input file Error during processing.", str(caught.exception))


class LogicalSources(unittest.TestCase):
    def kinds(self, blocks):
        ir = {"layout": False, "blocks": blocks}
        segments, _, _ = segment.build_segments(ir, "zh")
        return segments

    def test_markdown(self):
        segments = self.kinds(extract.logical_from_text(helpers.SAMPLE_MARKDOWN, markdown=True))
        kinds = [s["kind"] for s in segments]
        self.assertEqual(kinds[0], "title")
        self.assertIn("formula", kinds)
        self.assertEqual(kinds.count("reference"), 3)
        formula = next(s for s in segments if s["kind"] == "formula")
        self.assertFalse(formula["translate"])
        self.assertTrue(formula["text"].startswith("$$"))
        caption = next(s for s in segments if s["kind"] == "caption")
        self.assertTrue(caption["text"].startswith("Table 1"))

    def test_plain_text_heading_without_blank_line(self):
        text = ("A Study of Enzymes\n\nABSTRACT\nEnzymes speed up reactions. They are proteins.\n\n"
                "1. Introduction\nThe field is old. It began in 1833.\n")
        segments = self.kinds(extract.logical_from_text(text, markdown=False))
        self.assertEqual([s["kind"] for s in segments], ["title", "heading", "paragraph", "heading", "paragraph"])

    def test_latex_keeps_commands_and_formulas(self):
        tex = (r"\title{A Note}\begin{document}\section{Intro}Text with $E_g = 1.55$ eV \cite{a}." "\n\n"
               r"\begin{equation}E = mc^2 \label{e}\end{equation}" "\n"
               r"\begin{figure}\caption{The curve.}\end{figure}"
               r"\begin{thebibliography}{9}\bibitem{a} A. Author, J. Test 1, 2 (2020).\end{thebibliography}"
               r"\end{document}")
        segments = self.kinds(extract.logical_from_tex(tex))
        kinds = [s["kind"] for s in segments]
        self.assertEqual(kinds[:3], ["title", "heading", "paragraph"])
        self.assertIn(r"\cite{a}", segments[2]["text"])
        self.assertIn("formula", kinds)
        self.assertIn("caption", kinds)
        self.assertEqual(kinds[-1], "reference")

    def test_html_superscript_and_table(self):
        html = ("<html><body><h1>Title</h1><p>Rate rose<sup>1,2</sup> at 25 &deg;C.</p>"
                "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table></body></html>")
        segments = self.kinds(extract.logical_from_html(html))
        self.assertIn("\u00b9,\u00b2", segments[1]["text"])
        self.assertEqual(segments[-1]["kind"], "table")
        self.assertEqual(segments[-1]["text"], "A | B\n1 | 2")

    def test_docx(self):
        path = os.path.join(scratch("intake-docx"), "paper.docx")
        helpers.build_docx(path, [("Title", "Battery ageing"), ("Heading1", "Abstract"),
                                  (None, "Capacity fade of 20% after 500 cycles is reported.")])
        ir = extract.extract_document(path)
        self.assertEqual(ir["method"], "docx-xml")
        segments, _, _ = segment.build_segments(ir, "zh")
        self.assertEqual([s["kind"] for s in segments], ["title", "heading", "paragraph"])

    def test_json_material_keeps_the_given_paragraph_ids(self):
        value = {"paragraphs": [{"id": "s1", "text": "The constant was 2.5 mM.", "page": 3},
                                {"id": "s2", "text": "No inhibition was observed."}]}
        segments = self.kinds(extract.logical_from_json_value(value))
        self.assertEqual([s["source_ref"] for s in segments], ["s1", "s2"])
        self.assertEqual(segments[0]["page"], 3)

    def test_text_already_in_the_target_language_is_not_translated(self):
        blocks = extract.logical_from_text("# 标题\n\n这一段已经是中文，不需要再翻译成中文了，应当原样保留。\n\n"
                                           "This paragraph is English and must be translated.\n", True)
        segments = self.kinds(blocks)
        self.assertFalse(segments[1]["translate"])
        self.assertIn("already_target", segments[1]["flags"])
        self.assertTrue(segments[2]["translate"])


class Terms(unittest.TestCase):
    def setUp(self):
        blocks = extract.logical_from_text(
            "# Density functional theory for oxides\n\n"
            "Density functional theory (DFT) predicts the band gap of metal oxides. The band gap from "
            "DFT is too small. Hybrid functionals correct the band gap, and the lattice constant changes "
            "little. We compare the lattice constant with experiment for ten metal oxides.\n\n"
            "TiO2 3.2 eV ZnO 3.4 eV NiO 4.0 eV MgO 7.8 eV band gap lattice constant\n", True)
        self.segments, _, _ = segment.build_segments({"layout": False, "blocks": blocks}, "zh")

    def test_acronym_definition_and_frequent_phrases(self):
        candidates = terms.mine_candidates(self.segments, (), (), 20)
        names = [c["term"].lower() for c in candidates]
        self.assertEqual(candidates[0]["term"].lower(), "density functional theory")
        self.assertEqual(candidates[0]["acronym"], "DFT")
        self.assertIn("band gap", names)
        self.assertIn("lattice constant", names)

    def test_known_terms_are_not_offered_again(self):
        known = [{"source": "band gap", "target": "带隙"}]
        names = [c["term"].lower() for c in terms.mine_candidates(self.segments, known, (), 20)]
        self.assertNotIn("band gap", names)

    def test_seed_glossary_suggests_a_translation(self):
        seed = [{"source": "lattice constant", "target": "晶格常数", "origin": "seed", "avoid": [], "note": ""}]
        candidates = terms.mine_candidates(self.segments, (), seed, 20)
        hit = next(c for c in candidates if c["term"].lower() == "lattice constant")
        self.assertEqual(hit["suggest"], "晶格常数")

    def test_the_seed_glossary_shipped_with_the_skill_is_read(self):
        # The file is tab-separated text with the extension .txt, because the platform refuses .tsv.
        # A missing file would give an empty list without an error, so its content is checked here.
        resources = os.path.join(helpers.SKILL_DIR, "resources")
        self.assertTrue(os.path.isfile(os.path.join(resources, "seed_glossary.txt")))
        seed = dict((entry["source"], entry) for entry in terms.load_seed(resources))
        self.assertGreater(len(seed), 300)
        self.assertEqual(seed["ablation study"]["target"], "消融实验")
        self.assertEqual(seed["confidence interval"]["origin"], "seed")
        self.assertNotIn("source", seed)

    def test_a_seed_glossary_kept_as_tsv_is_still_read(self):
        folder = scratch("intake-seed-tsv")
        write(os.path.join(folder, "seed_glossary.tsv"), "source\ttarget\tdomain\nband gap\t带隙\tphysics\n")
        self.assertEqual([(e["source"], e["target"]) for e in terms.load_seed(folder)], [("band gap", "带隙")])
        self.assertEqual(terms.load_seed(scratch("intake-seed-none")), [])


class CaseDiscovery(unittest.TestCase):
    def test_case_contract_materials_and_glossary(self):
        input_dir, _, _ = make_case("intake-case")
        case, path, problems = caselib.find_case(input_dir)
        self.assertEqual(problems, [])
        self.assertEqual(caselib.case_id(case, path)[0], "unit-case-01")
        contract, where = caselib.find_contract(case)
        self.assertEqual(where, "$.output_contract")
        fields = caselib.parse_contract(contract)
        self.assertEqual([f["name"] for f in fields][:3], ["translation", "bilingual_alignment", "glossary"])
        self.assertEqual(fields[0]["type"], "string")
        self.assertEqual(fields[1]["type"], "array")
        materials = caselib.discover_materials(input_dir, case, path, os.path.join(input_dir, "task.md"))
        self.assertEqual(materials["primary"]["name"], "paper.md")
        entries, sources = caselib.case_glossary_entries(materials)
        self.assertEqual({e["source"]: e["target"] for e in entries},
                         {"graphene oxide": "氧化石墨烯", "reverse osmosis": "反渗透"})
        self.assertEqual(sources[0]["entries"], 2)

    def test_contract_shapes(self):
        as_list = caselib.parse_contract(["a", "b"])
        self.assertEqual([f["name"] for f in as_list], ["a", "b"])
        as_schema = caselib.parse_contract({"type": "object", "required": ["x"],
                                            "properties": {"x": {"type": "array"}, "y": {"type": "string"}}})
        self.assertEqual([(f["name"], f["type"], f["required"]) for f in as_schema],
                         [("x", "array", True), ("y", "string", False)])
        as_objects = caselib.parse_contract([{"name": "t", "type": "string", "description": "译文"}])
        self.assertEqual(as_objects[0]["hint"], "译文")
        nested = caselib.find_contract({"spec": {"output_contract": {"z": "string"}}})
        self.assertEqual(nested[1], "$.spec.output_contract")

    def test_contract_children_item_keys_and_listed_values(self):
        fields = caselib.parse_contract({
            "pairs": [{"id": "", "src": ""}],
            "result": {"text": "string", "terms": "array"},
            "status": {"enum": ["ok", "partial"]},
            "note": {"description": "备注"},
            "rows": "list of {id, src, tgt}",
            "schema_rows": {"type": "array", "items": {"type": "object", "properties": {"a": {"type": "string"}}}},
            "plain": "string: 全文译文",
        })
        by_name = {f["name"]: f for f in fields}
        pairs, result = by_name["pairs"], by_name["result"]
        self.assertEqual((pairs["type"], pairs["per_item"], pairs["children"]), ("array", True, ["id", "src"]))
        self.assertEqual((result["type"], result["per_item"], result["children"]), ("object", False, ["text", "terms"]))
        self.assertEqual([(f["name"], f["type"]) for f in result["fields"]], [("text", "string"), ("terms", "array")])
        self.assertEqual(result["hint"], "")
        self.assertEqual((by_name["status"]["type"], by_name["status"]["enum"]), ("string", ["ok", "partial"]))
        self.assertEqual((by_name["note"]["type"], by_name["note"]["hint"]), (None, "备注"))
        self.assertEqual((by_name["rows"]["type"], by_name["rows"]["per_item"], by_name["rows"]["children"]),
                         ("array", True, ["id", "src", "tgt"]))
        self.assertEqual((by_name["schema_rows"]["per_item"], by_name["schema_rows"]["children"]), (True, ["a"]))
        self.assertEqual((by_name["plain"]["type"], by_name["plain"]["children"], by_name["plain"]["enum"]),
                         ("string", [], []))

    def test_source_text_inside_the_case(self):
        base = scratch("intake-inline")
        long_text = " ".join(["The membrane rejects salt at a high rate and keeps a stable flux."] * 12)
        case = {"case_id": "inline-1", "source_text": long_text, "output_contract": ["translation"]}
        write(os.path.join(base, "case.json"), json.dumps(case))
        materials = caselib.discover_materials(base, case, os.path.join(base, "case.json"), None)
        self.assertTrue(materials["primary"]["inline"])
        self.assertEqual(materials["primary"]["json_path"], "$.source_text")

    def test_a_readme_counts_as_the_task_only_inside_the_input_folder(self):
        base = scratch("intake-task")
        input_dir, project = os.path.join(base, "input"), os.path.join(base, "project")
        os.makedirs(input_dir)
        write(os.path.join(project, "README.md"), "# 项目说明\n\n支持英译中和中译英。\n")
        self.assertEqual(caselib.find_task(input_dir, (project,)), ("", None))
        write(os.path.join(project, "task.md"), "翻译成英文。")
        self.assertEqual(caselib.find_task(input_dir, (project,))[1], os.path.join(project, "task.md"))
        write(os.path.join(input_dir, "README.md"), "任务：把论文翻译成中文。")
        self.assertEqual(caselib.find_task(input_dir, (project,)),
                         ("任务：把论文翻译成中文。", os.path.join(input_dir, "README.md")))

    def test_target_language(self):
        self.assertEqual(caselib.detect_target("请把论文翻译成中文。", {}, "en")[0], "zh")
        self.assertEqual(caselib.detect_target("Translate the abstract into English.", {}, "zh")[0], "en")
        self.assertEqual(caselib.detect_target("", {"target_language": "zh-CN"}, "en")[0], "zh")
        self.assertEqual(caselib.detect_target("", {}, "zh")[0], "en")


class PrepareCommand(unittest.TestCase):
    def test_prepare_numbers_the_source_and_saves_a_partial_result(self):
        input_dir, work_dir, output_dir = make_case("intake-prepare")
        code, text = run_lt(["prepare"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        self.assertIn("case_id = unit-case-01", text)
        data = read_json(os.path.join(work_dir, "segments.json"))
        self.assertGreaterEqual(len(data["segments"]), 10)
        self.assertTrue(os.path.isfile(os.path.join(work_dir, "source.md")))
        with open(os.path.join(work_dir, "glossary.txt"), encoding="utf-8") as handle:
            glossary = handle.read()
        self.assertIn("graphene oxide => 氧化石墨烯", glossary)
        result = read_json(os.path.join(output_dir, "result.json"))
        self.assertEqual(result["case_id"], "unit-case-01")
        for field in helpers.SAMPLE_CASE["output_contract"]:
            self.assertIn(field, result)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["status_detail"]["label"], "部分完成")

    def test_the_demo_case_of_the_skill_runs_with_its_glossary_in_a_txt_file(self):
        # examples/demo_case is what a reader of the Skill runs first. Its glossary is glossary.txt.
        demo = os.path.join(helpers.SKILL_DIR, "examples", "demo_case")
        base = scratch("intake-demo")
        code, text = run_lt(["prepare"], demo, os.path.join(base, "work"), os.path.join(base, "output"))
        self.assertEqual(code, 0, text)
        self.assertIn("case_id = demo-translation-example", text)
        self.assertIn("案例术语表 2 条", text)
        self.assertIn("原文：source.md", text)
        with open(os.path.join(base, "work", "glossary.txt"), encoding="utf-8") as handle:
            glossary = handle.read()
        self.assertIn("graphene oxide => 氧化石墨烯", glossary)
        self.assertIn("reverse osmosis => 反渗透", glossary)
        result = read_json(os.path.join(base, "output", "result.json"))
        self.assertIn({"file": "glossary.txt", "type": "glossary", "entries": 2},
                      [{k: s.get(k) for k in ("file", "type", "entries")} for s in result["sources"]])
        # Nothing was written into the Skill folder by the run.
        self.assertEqual(sorted(os.listdir(demo)), ["case.json", "glossary.txt", "source.md", "task.md"])

    def test_prepare_without_material_reports_cannot_judge(self):
        base = scratch("intake-empty")
        input_dir = os.path.join(base, "input")
        write(os.path.join(input_dir, "case.json"), json.dumps({"case_id": "empty-1", "output_contract": ["status"]}))
        write(os.path.join(input_dir, "task.md"), "翻译论文。")
        code, text = run_lt(["prepare"], input_dir, os.path.join(base, "work"), os.path.join(base, "output"))
        self.assertEqual(code, 0, text)
        result = read_json(os.path.join(base, "output", "result.json"))
        self.assertEqual(result["case_id"], "empty-1")
        self.assertEqual(result["status"]["state"], "cannot_judge")
        self.assertIn("--source", text)


if __name__ == "__main__":
    unittest.main()
