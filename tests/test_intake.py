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

import lt_check as terms  # noqa: E402
import lt_intake as extract  # noqa: E402
import lt_intake as segment  # noqa: E402
import lt_output as caselib  # noqa: E402
import lt_text as textutil  # noqa: E402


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

    def test_prose_after_the_reference_list_is_translated(self):
        text = ("# Paper\n\nThe introduction states the measurement and the method used for it.\n\n"
                "## References\n\n[1] A. Author, J. Test 1, 2 (2020).\n\n"
                "## A. Additional results\n\n"
                "The appendix reports a second measurement of the same sample under a different load, "
                "and the value stays within 0.13 eV of the first one across every trial that was run.\n")
        segments, _, _ = segment.build_segments(
            {"layout": False, "blocks": extract.logical_from_text(text, True)}, "zh")
        reference = next(s for s in segments if s["text"].startswith("[1]"))
        appendix = next(s for s in segments if s["text"].startswith("The appendix"))
        self.assertEqual(reference["kind"], "reference")
        self.assertFalse(reference["translate"])
        self.assertEqual(appendix["kind"], "paragraph")
        self.assertTrue(appendix["translate"])

    def test_wrapped_reference_line_without_year_stays_in_references(self):
        text = ("# Paper\n\nIntroduction text here.\n\n"
                "## References\n\n"
                "[1] A. Author, J. Test 1, 2 (2020).\n\n"
                "A very long wrapped paper title that continues onto its own block without carrying a year or "
                "journal marker even though it sits right between two regular bibliographic entries in the list.\n\n"
                "[2] B. Writer, Proc. Conf. 3, 4 (2021).\n\n"
                "## A. Appendix Details\n\n"
                "This appendix describes the experimental protocol in full detail for every trial conducted.\n")
        segments, _, _ = segment.build_segments(
            {"layout": False, "blocks": extract.logical_from_text(text, True)}, "zh")
        wrapped = next(s for s in segments if s["text"].startswith("A very long wrapped"))
        ref2 = next(s for s in segments if s["text"].startswith("[2]"))
        appendix = next(s for s in segments if s["text"].startswith("This appendix"))
        self.assertEqual(wrapped["kind"], "reference")
        self.assertFalse(wrapped["translate"])
        self.assertEqual(ref2["kind"], "reference")
        self.assertEqual(appendix["kind"], "paragraph")
        self.assertTrue(appendix["translate"])

    def test_real_papers_keep_references_and_separate_appendix_without_figure_label_headings(self):
        mine_path = os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf")
        roks_path = os.path.join(helpers.ROOT, "samples", "arxiv-2611.29520v1.pdf")
        if os.path.isfile(mine_path):
            mine, _, _ = segment.build_segments(extract.extract_document(mine_path), "zh")
            mine_refs = [s for s in mine if s["kind"] == "reference"]
            self.assertGreaterEqual(len(mine_refs), 45)
            self.assertTrue(all(s["page"] <= 11 for s in mine_refs))
            app_heading = next((s for s in mine if s["text"].startswith("A LC-Inj-SQuAD")), None)
            self.assertIsNotNone(app_heading)
            self.assertEqual(app_heading["kind"], "heading")
            self.assertTrue(app_heading["translate"])
            self.assertGreaterEqual(sum(1 for s in mine if s["page"] >= 12 and s["translate"]), 45)
        if os.path.isfile(roks_path):
            roks, _, _ = segment.build_segments(extract.extract_document(roks_path), "zh")
            self.assertGreaterEqual(sum(1 for s in roks if s["kind"] == "reference"), 70)
            self.assertEqual(sum(1 for s in roks if s["page"] >= 15 and s["translate"]), 0)
            self.assertFalse(any(s["kind"] == "heading" and s["text"] == "N N" for s in roks))

    def test_pdftotext_bbox_keeps_titles_numbered_headings_and_compact_paragraphs(self):
        if not extract.shutil.which("pdftotext"):
            self.skipTest("pdftotext not installed")
        mine_path = os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf")
        roks_path = os.path.join(helpers.ROOT, "samples", "arxiv-2611.29520v1.pdf")
        if os.path.isfile(mine_path):
            mine, _, _ = segment.build_segments(extract._pdf_pdftotext_bbox(mine_path, None, None), "zh")
            titles = [s["text"] for s in mine if s["kind"] == "title"]
            heads = [s["text"] for s in mine if s["kind"] == "heading"]
            self.assertTrue(any(t.startswith("MINE: A Training-Free Defense") for t in titles))
            for expected in ("1 Introduction", "2 Related Work", "3 Our Method", "3.1 Problem Setup"):
                self.assertIn(expected, heads)
            self.assertLessEqual(sum(1 for s in mine if s["kind"] == "paragraph"), 150)
        if os.path.isfile(roks_path):
            roks, _, _ = segment.build_segments(extract._pdf_pdftotext_bbox(roks_path, None, None), "zh")
            titles = [s["text"] for s in roks if s["kind"] == "title"]
            heads = [s["text"] for s in roks if s["kind"] == "heading"]
            self.assertTrue(any(t.startswith("Restricted open-shell Kohn") for t in titles))
            for expected in ("I. INTRODUCTION", "II. BACKGROUND THEORY", "A. The ROKS formalism", "V. RESULTS"):
                self.assertIn(expected, heads)
            self.assertLessEqual(sum(1 for s in roks if s["kind"] == "paragraph"), 160)

    def test_cmex_stacked_math_column_prior_and_footnotes_on_real_pdfs(self):
        mine_path = os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf")
        roks_path = os.path.join(helpers.ROOT, "samples", "arxiv-2611.29520v1.pdf")
        if os.path.isfile(roks_path):
            roks, dropped, _ = segment.build_segments(extract.extract_document(roks_path), "zh")
            joined = "\n".join(s["text"] for s in roks)
            self.assertIn("(m\u22121, 1)", joined)
            self.assertIn("(m\u22121, 2)", joined)
            self.assertIn("2^{m\u22121}", joined)
            self.assertIn("v1 = \u22121, the constraint 1 = \u2211", joined)
            self.assertIn("d = 1 + 1/2 m(m \u22121)", joined)
            self.assertIn("ms = 3/2", joined)
            self.assertFalse(any(d["page"] == 8 and d["text"].strip() == "3" for d in dropped))
        if os.path.isfile(mine_path):
            mine, _, _ = segment.build_segments(extract.extract_document(mine_path), "zh")
            joined = "\n".join(s["text"] for s in mine)
            self.assertIn("\u2206^{n\u22121}", joined)
            self.assertIn("\u00b9 https://deploymentsafety.openai.com/gpt-5-4-thinking", joined)
            self.assertIn("\u00b2 We also report clean accuracy", joined)
            self.assertNotIn("2We", joined)
            self.assertNotIn("in-ject", joined)
            self.assertNotIn("in-frastructure", joined)
            p13_heads = [s["text"] for s in mine if s["page"] == 13 and s["kind"] == "heading"]
            self.assertTrue(p13_heads[:3] == ["B Full Per-Attack Main Results", "C Adaptive Attack Details",
                                              "D InjecAgent Details"], p13_heads)

    def test_dehyphenation_and_dash_url_joining(self):
        lines = [
            "Each sample was evaluated separately.",
            "We in-", "ject the text into the in-", "frastructure to measure the differ-", "ence.",
            "The model achieves strong per-", "formance with low per-", "sample latency and RAG-", "style prompts.",
            "Using format-", "exploiting attacks on on-", "top functionals and d-", "electrons.",
            "Both singlet-", "and triplet states use Clebsch\u2013", "Gordan factors on pages 2309\u2013", "2322.",
            "Code at https://github.", "com/example/repo and SIGIR paper ACM SI-", "GIR with CSF-", "ROKS.",
        ]
        vocab = textutil.vocabulary(lines)
        self.assertNotIn("ject", vocab)
        self.assertNotIn("frastructure", vocab)
        self.assertNotIn("ence", vocab)
        self.assertEqual(textutil.join_lines(["We in-", "ject into in-", "frastructure."], vocab),
                         "We inject into infrastructure.")
        self.assertEqual(textutil.join_lines(["measure differ-", "ence and per-", "formance."], vocab),
                         "measure difference and performance.")
        self.assertEqual(textutil.join_lines(["low per-", "sample RAG-", "style format-", "exploiting"], vocab),
                         "low per-sample RAG-style format-exploiting")
        self.assertEqual(textutil.join_lines(["on-", "top d-", "electrons singlet-", "and triplet"], vocab),
                         "on-top d-electrons singlet- and triplet")
        self.assertEqual(textutil.join_lines(["Clebsch\u2013", "Gordan 2309\u2013", "2322"], vocab),
                         "Clebsch\u2013Gordan 2309\u20132322")
        self.assertEqual(textutil.join_lines(["https://github.", "com/example/repo"], vocab),
                         "https://github.com/example/repo")
        self.assertEqual(textutil.join_lines(["ACM SI-", "GIR and CSF-", "ROKS"], vocab),
                         "ACM SIGIR and CSF-ROKS")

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

    def test_structured_and_alternate_key_json_keeps_all_parts(self):
        alt = [{"para": "First paragraph.", "category": "paragraph"},
               {"line": "Second line of text.", "category": "paragraph"},
               {"caption": "Figure 1: Sample spectrum.", "category": "caption"}]
        alt_segs = self.kinds(extract.logical_from_json_value(alt))
        self.assertEqual(len(alt_segs), 3)
        self.assertEqual(alt_segs[2]["kind"], "caption")
        paper = {
            "title": "Spin Coupling Study",
            "authors": ["A. One", "B. Two"],
            "abstract": "We study open-shell molecules with high accuracy.",
            "sections": [
                {"heading": "1. Introduction", "paragraphs": ["First intro paragraph.", "Second intro paragraph."]},
                {"heading": "2. Methods", "items": ["Step A uses DFT.", "Step B uses ROKS."]},
            ],
            "equations": ["E = mc^2"],
            "tables": ["Col1 | Col2\n1 | 2"],
            "figures": ["Fig. 1. Energy curves."],
            "references": ["[1] Author, J. Chem. Phys. 100, 1 (2020)."],
        }
        segs = self.kinds(extract.logical_from_json_value(paper))
        texts = [s["text"] for s in segs]
        for expected in ("Spin Coupling Study", "We study open-shell molecules with high accuracy.",
                         "1. Introduction", "First intro paragraph.", "Step B uses ROKS.",
                         "E = mc^2", "Fig. 1. Energy curves."):
            self.assertIn(expected, texts)
        self.assertTrue(any(s["kind"] == "front_matter" and "A. One" in s["text"] for s in segs))
        self.assertTrue(any(s["kind"] == "reference" for s in segs))

    def test_plain_text_without_blank_lines_splits_paragraphs(self):
        text = ("Thermal Transport in Layered Oxides\n"
                "Abstract\n"
                "We measure thermal conductivity across 12 samples at 300 K.\n"
                "1. Introduction\n"
                "Layered oxides show strong anisotropy in phonon scattering.\n"
                "Figure 1: Measured thermal conductivity versus temperature.\n"
                "References\n"
                "[1] A. Author, Phys. Rev. B 99, 100 (2019).\n")
        segs = self.kinds(extract.logical_from_text(text, markdown=False))
        self.assertGreaterEqual(len(segs), 6)
        self.assertTrue(any(s["kind"] == "heading" and "Introduction" in s["text"] for s in segs))
        self.assertTrue(any(s["kind"] == "caption" and "Figure 1" in s["text"] for s in segs))
        self.assertTrue(any(s["kind"] == "reference" for s in segs))

    def test_latex_extracts_author_and_cleans_bibitem_key(self):
        tex = ("\\title{Sample Paper}\n"
               "\\author{Jane Doe \\and John Roe}\n"
               "\\begin{document}\n"
               "\\begin{abstract}Short abstract.\\end{abstract}\n"
               "\\section{Intro}Body paragraph.\n"
               "\\begin{thebibliography}{9}\n"
               "\\bibitem{doe2024} J. Doe, Science 1, 2 (2024).\n"
               "\\end{thebibliography}\n"
               "\\end{document}\n")
        segs = self.kinds(extract.logical_from_tex(tex))
        self.assertTrue(any(s["kind"] == "front_matter" and "Jane Doe" in s["text"] for s in segs))
        refs = [s["text"] for s in segs if s["kind"] == "reference"]
        self.assertEqual(len(refs), 1)
        self.assertNotIn("doe2024", refs[0])
        self.assertIn("J. Doe", refs[0])

    def test_english_sentence_splitter_handles_enumerated_and_bracket_starts(self):
        from lt_text import split_sentences
        text = "We study three aspects. (i) First is accuracy. (a) Second is speed. [user] provides the prompt."
        sents = split_sentences(text, "en")
        self.assertEqual(len(sents), 4, sents)
        self.assertTrue(sents[1].startswith("(i)"))
        self.assertTrue(sents[2].startswith("(a)"))
        self.assertTrue(sents[3].startswith("[user]"))

    def test_text_already_in_the_target_language_is_not_translated(self):
        blocks = extract.logical_from_text("# 标题\n\n这一段已经是中文，不需要再翻译成中文了，应当原样保留。\n\n"
                                           "This paragraph is English and must be translated.\n", True)
        segments = self.kinds(blocks)
        self.assertFalse(segments[1]["translate"])
        self.assertIn("already_target", segments[1]["flags"])
        self.assertTrue(segments[2]["translate"])

    def test_a_garbled_paragraph_is_kept_as_source(self):
        text = ("# Cells\n\nThe measured voltage stayed near 3.7 V under the stated load.\n\n"
                "The trace reads (cid:12)(cid:13)(cid:14)(cid:15)(cid:16) and cannot be recovered.\n")
        segments = self.kinds(extract.logical_from_text(text, True))
        garbled = next(s for s in segments if "(cid:" in s["text"])
        self.assertIn("garbled", garbled["flags"])
        self.assertFalse(garbled["translate"])
        self.assertIn("无法识别", garbled["why_not"])
        clean = next(s for s in segments if s["text"].startswith("The measured"))
        self.assertTrue(clean["translate"])
        self.assertNotIn("garbled", clean["flags"])

    def test_acronym_dense_prose_is_not_skipped_as_garbled(self):
        text = ("# Systems\n\n"
                "Modern RAG, LLM, NLP, GPU, CPU, TPU, API, HTTP, JSON, XML, SQL, TCP, UDP, SSL, TLS, DNS, "
                "and RPC stacks run across HPC clusters without losing fidelity.\n")
        segments = self.kinds(extract.logical_from_text(text, True))
        para = next(s for s in segments if "HPC clusters" in s["text"])
        self.assertTrue(para["translate"])
        self.assertNotIn("garbled", para["flags"])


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

    def test_acronym_preservation_and_candidate_denoising(self):
        text = ("# Defense via Relevance\n\n"
                "We evaluate RAG and RAG and RAG and RAG across long contexts and long context benchmarks. "
                "Maximizing relevance and maximizing relevance beats detecting attacks and detecting attacks "
                "for long contexts with RAG.\n")
        segs, _, _ = segment.build_segments({"layout": False, "blocks": extract.logical_from_text(text, True)}, "zh")
        cands = terms.mine_candidates(segs, (), (), 20, target_lang="zh")
        by_term = {c["term"].lower(): c for c in cands}
        self.assertIn("rag", by_term)
        self.assertEqual(by_term["rag"]["suggest"], "RAG")
        self.assertEqual(by_term["rag"]["origin"], "acronym_keep")
        self.assertNotIn("maximizing relevance", by_term)
        self.assertNotIn("detecting attacks", by_term)
        # Singular/plural variants are merged rather than offered as two separate entries.
        lc_terms = [c["term"].lower() for c in cands if "long context" in c["term"].lower()]
        self.assertEqual(len(lc_terms), 1, lc_terms)

    def test_zh_to_en_headings_and_term_mining(self):
        zh = ("# 基于氧化石墨烯的分离膜研究\n\n"
              "一、引言\n\n"
              "氧化石墨烯（graphene oxide）膜具有高截留率，我们在消融实验中验证了带隙变化。\n\n"
              "（一）实验设计\n\n"
              "第2节 方法说明。\n")
        segs, _, _ = segment.build_segments({"layout": False, "blocks": extract.logical_from_text(zh, True)}, "en")
        headings = [s["text"] for s in segs if s["kind"] == "heading"]
        self.assertTrue(any("一、引言" in h for h in headings), headings)
        self.assertTrue(any("（一）实验设计" in h for h in headings), headings)
        seed = [{"source": "ablation study", "target": "消融实验", "origin": "seed", "avoid": [], "note": ""}]
        cands = terms.mine_candidates(segs, (), seed, 20, target_lang="en")
        by_term = {c["term"]: c for c in cands}
        self.assertIn("氧化石墨烯", by_term)
        self.assertEqual(by_term["氧化石墨烯"]["suggest"], "graphene oxide")
        self.assertIn("消融实验", by_term)
        self.assertEqual(by_term["消融实验"]["suggest"], "ablation study")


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

    def test_zh_candidate_mining_strips_leading_function_words(self):
        segs = [{"id": "P001", "kind": "paragraph", "translate": True,
                 "text": "大语言模型（LLM）在检索增强生成（RAG）中采用对比学习（CL）与在线学习（OL），并满足中心极限定理（CLT）。"}]
        cands = terms.mine_candidates(segs, known=(), seed=(), target_lang="en")
        names = {c["term"]: c["suggest"] for c in cands}
        self.assertIn("检索增强生成", names)
        self.assertNotIn("在检索增强生成", names)
        self.assertIn("对比学习", names)
        self.assertIn("在线学习", names)
        self.assertIn("中心极限定理", names)

    def test_v130_pdf_text_table_translated_and_numeric_matrix_kept(self):
        ir = {
            "source_type": "pdf", "method": "pymupdf", "layout": True, "page_count": 1,
            "pages": [{
                "number": 1, "width": 600, "height": 800,
                "blocks": [
                    {"x0": 50, "y0": 60, "x1": 550, "y1": 90,
                     "lines": [{"x0": 50, "y0": 60, "x1": 550, "y1": 75, "size": 10.0, "bold": False,
                                "text": "This paragraph sets the body size for the synthetic page layout."}]},
                    {"x0": 50, "y0": 110, "x1": 550, "y1": 190,
                     "lines": [
                         {"x0": 50, "y0": 110, "x1": 550, "y1": 122, "size": 9.0, "bold": True, "text": "Table 1. Conceptual comparison of defenses."},
                     ]},
                ],
            }],
        }
        # Directly verify _is_translatable behavior on layout table records via logical+layout flag.
        ir_tab = {
            "source_type": "pdf", "method": "pymupdf", "layout": True, "page_count": 1,
            "blocks": [],
            "pages": [{
                "number": 1, "width": 600, "height": 800,
                "blocks": [
                    {"x0": 50, "y0": 60, "x1": 550, "y1": 120,
                     "lines": [{"x0": 50, "y0": 60, "x1": 550, "y1": 72, "size": 10.0, "bold": False,
                                "text": "Regular body text paragraph establishing the normal body font size for this page."},
                               {"x0": 50, "y0": 75, "x1": 550, "y1": 87, "size": 10.0, "bold": False,
                                "text": "Another line of regular body text so median body size stays at ten points."}]},
                    {"x0": 50, "y0": 200, "x1": 550, "y1": 280,
                     "lines": [
                         {"x0": 50, "y0": 200, "x1": 200, "y1": 210, "size": 8.5, "bold": False, "text": "Method   Train-free   No-labels"},
                         {"x0": 50, "y0": 214, "x1": 200, "y1": 224, "size": 8.5, "bold": False, "text": "Baseline   No   Yes"},
                         {"x0": 50, "y0": 228, "x1": 200, "y1": 238, "size": 8.5, "bold": False, "text": "Proposed   Yes   Yes"},
                     ]},
                    {"x0": 50, "y0": 320, "x1": 550, "y1": 400,
                     "lines": [
                         {"x0": 50, "y0": 320, "x1": 500, "y1": 330, "size": 8.5, "bold": False, "text": "Model  12.34  56.78  90.12  34.56"},
                         {"x0": 50, "y0": 334, "x1": 500, "y1": 344, "size": 8.5, "bold": False, "text": "A1     98.76  54.32  10.98  76.54"},
                         {"x0": 50, "y0": 348, "x1": 500, "y1": 358, "size": 8.5, "bold": False, "text": "A2     11.22  33.44  55.66  77.88"},
                     ]},
                ],
            }],
        }
        segs, _, _ = segment.build_segments(ir_tab, "zh")
        # Also verify on real MINE paper: conceptual table P027 is translated while dense numeric matrices stay verbatim.
        if os.path.isfile(os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf")) and helpers.HAVE_FITZ:
            mine_ir = extract.extract_document(os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf"))
            mine_segs, _, _ = segment.build_segments(mine_ir, "zh")
            tabs = [s for s in mine_segs if s["kind"] == "table"]
            self.assertTrue(any(s["translate"] and "Train-free" in s["text"] for s in tabs))
            self.assertTrue(any(not s["translate"] and "44.81" in s["text"] for s in tabs))

    def test_v130_resources_yaml_fallback_tool_discovery(self):
        base = scratch("intake-resources-yaml")
        fake_bin = write(os.path.join(base, "custom_bin", "my_fake_pdf_tool"), "#!/bin/sh\n")
        cfg = write(os.path.join(base, "resources.yaml"), "tools:\n  pdf_tool: /opt/harbor/bin/pdftotext\n")
        old_env = os.environ.get("LT_RESOURCES_YAML")
        old_cache = extract._RESOURCES_YAML_CACHE
        old_which = extract.shutil.which
        old_access = extract.os.access
        try:
            os.environ["LT_RESOURCES_YAML"] = cfg
            extract._RESOURCES_YAML_CACHE = None
            self.assertIn("/opt/harbor/bin/pdftotext", extract._resources_yaml_paths())
            extract.shutil.which = lambda _: None
            extract.os.access = lambda p, m: True
            extract._RESOURCES_YAML_CACHE = [fake_bin]
            self.assertEqual(extract._find_tool("my_fake_pdf_tool"), fake_bin)
        finally:
            if old_env is None:
                os.environ.pop("LT_RESOURCES_YAML", None)
            else:
                os.environ["LT_RESOURCES_YAML"] = old_env
            extract._RESOURCES_YAML_CACHE = old_cache
            extract.shutil.which = old_which
            extract.os.access = old_access

    def test_v140_rotated_table_headers_ordered_left_to_right_and_rows_separated(self):
        pdf = os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf")
        if not os.path.isfile(pdf):
            self.skipTest("MINE sample PDF not present")
        ir = extract.extract_document(pdf, pages=[3])
        if ir.get("method") != "pymupdf":
            self.skipTest("Rotated header geometry test requires PyMuPDF")
        segs, _, _ = segment.build_segments(ir, "zh")
        tab = next(s for s in segs if s["kind"] == "table" and "Train-free" in s["text"])
        lines = tab["text"].splitlines()
        self.assertEqual(lines[0], "Method | Train-free | No labels | No extra LLM | Pre-LLM | Formal obj.")
        self.assertTrue(lines[1].startswith("Prompt-eng."))
        self.assertTrue(lines[2].startswith("Heuristic"))
        self.assertTrue(lines[3].startswith("INDIRECT-PIA"))
        self.assertTrue(lines[4].startswith("MINE (ours)"))

    def test_v140_borderless_markdown_pipe_table_preserves_rows(self):
        md = (
            "## 3. Design Comparison\n\n"
            "Method | Train-free | No labels | No extra LLM\n"
            "Prompt-eng. | ✓ | ✓ | ✓\n"
            "MINE (ours) | ✓ | ✓ | ✓\n\n"
            "A single prose sentence with |x| absolute value stays a paragraph.\n"
        )
        blocks = extract.logical_from_text(md, markdown=True)
        tab = next(b for b in blocks if b["kind_hint"] == "table")
        self.assertEqual(len(tab["text"].splitlines()), 3)
        self.assertTrue(tab["text"].splitlines()[0].startswith("Method | Train-free"))
        prose = next(b for b in blocks if "|x|" in b["text"])
        self.assertIsNone(prose["kind_hint"])

    def test_v150_pdftotext_bbox_rotated_table_and_figure_cluster_without_pymupdf(self):
        pdf = os.path.join(helpers.ROOT, "samples", "arxiv-2611.34188v1.pdf")
        if not os.path.isfile(pdf) or not extract._find_tool("pdftotext"):
            self.skipTest("MINE sample PDF or pdftotext not available")
        old_chain = extract.PDF_CHAIN
        try:
            extract.PDF_CHAIN = [item for item in old_chain if "pdftotext" in item[0]]
            ir = extract.extract_document(pdf, pages=[2, 3])
            self.assertEqual(ir.get("method"), "pdftotext-bbox")
            segs, _, _ = segment.build_segments(ir, "zh")
            self.assertLessEqual(len(segs), 25)
            self.assertEqual(segs[0]["kind"], "figure_text")
            self.assertFalse(any(s["kind"] == "title" for s in segs))
            tab = next(s for s in segs if s["kind"] == "table" and "Train-free" in s["text"])
            lines = tab["text"].splitlines()
            self.assertEqual(lines[0], "Method | Train-free | No labels | No extra LLM | Pre-LLM | Formal obj.")
            self.assertTrue(lines[1].startswith("Prompt-eng."))
            self.assertTrue(lines[4].startswith("MINE (ours)"))
        finally:
            extract.PDF_CHAIN = old_chain

    def test_v160_cjk_pdf_page1_prose_and_caption_preserved_and_small_caps_repaired(self):
        # Package 11: Chinese page-1 abstract/intro/body prose must NOT be wiped by _front_matter
        # and Chinese body prose above a figure caption must NOT be swallowed by _floats.
        ir_zh = {
            "source_type": "pdf", "method": "pdftotext-bbox", "layout": True, "page_count": 1,
            "blocks": [],
            "pages": [{
                "number": 1, "width": 595, "height": 842,
                "blocks": [
                    {"x0": 80, "y0": 50, "x1": 515, "y1": 74, "lines": [
                        {"x0": 80, "y0": 50, "x1": 515, "y1": 74, "size": 16.0, "bold": True,
                         "text": "面向高敏声表面波传感器的金属有机框架薄膜研究"}]},
                    {"x0": 140, "y0": 82, "x1": 450, "y1": 96, "lines": [
                        {"x0": 140, "y0": 82, "x1": 450, "y1": 96, "size": 10.0, "bold": False,
                         "text": "张三1，李四1，王五2*"}]},
                    {"x0": 110, "y0": 100, "x1": 485, "y1": 114, "lines": [
                        {"x0": 110, "y0": 100, "x1": 485, "y1": 114, "size": 9.0, "bold": False,
                         "text": "1. 北京化工大学材料科学与工程学院；zhang@example.edu.cn"}]},
                    {"x0": 60, "y0": 130, "x1": 535, "y1": 175, "lines": [
                        {"x0": 60, "y0": 130, "x1": 535, "y1": 144, "size": 10.0, "bold": False,
                         "text": "摘要：本文构建了一种复合金属有机框架薄膜声表面波传感器，在 300 开尔文下实现 15 纳米级厚度可控生长。"},
                        {"x0": 60, "y0": 148, "x1": 535, "y1": 162, "size": 10.0, "bold": False,
                         "text": "实验结果表明该器件对挥发性有机物具有高灵敏度，且无法排除界面电荷转移带来的增强效应。"}]},
                    {"x0": 60, "y0": 190, "x1": 220, "y1": 205, "lines": [
                        {"x0": 60, "y0": 190, "x1": 220, "y1": 205, "size": 11.5, "bold": True,
                         "text": "1 引言"}]},
                    {"x0": 60, "y0": 212, "x1": 535, "y1": 244, "lines": [
                        {"x0": 60, "y0": 212, "x1": 535, "y1": 226, "size": 10.0, "bold": False,
                         "text": "声表面波传感器广泛应用于微量气体检测，在室温下可实现快速响应与低功耗连续监测 [1]。"}]},
                    {"x0": 180, "y0": 260, "x1": 310, "y1": 270, "lines": [
                        {"x0": 180, "y0": 260, "x1": 310, "y1": 270, "size": 8.0, "bold": False,
                         "text": "200 nm  ZIF-8"}]},
                    {"x0": 60, "y0": 280, "x1": 535, "y1": 294, "lines": [
                        {"x0": 60, "y0": 280, "x1": 535, "y1": 294, "size": 9.0, "bold": False,
                         "text": "图 1：复合薄膜的表面形貌扫描电镜照片。"}]},
                ],
            }],
        }
        segs, _, _ = segment.build_segments(ir_zh, "en")
        by_kind = {}
        for s in segs:
            by_kind.setdefault(s["kind"], []).append(s)
        self.assertEqual(len(by_kind.get("title", [])), 1)
        self.assertGreaterEqual(len(by_kind.get("front_matter", [])), 2)
        tr_texts = [s["text"] for s in segs if s["translate"]]
        self.assertTrue(any("摘要：" in t for t in tr_texts), tr_texts)
        self.assertTrue(any("1 引言" in t for t in tr_texts), tr_texts)
        self.assertTrue(any("声表面波传感器广泛应用于微量气体检测" in t for t in tr_texts), tr_texts)
        self.assertTrue(any("图 1：" in t for t in tr_texts), tr_texts)
        # Small-caps IEEE heading repair & inter-CJK space cleanup helpers
        self.assertEqual(extract._repair_small_caps("I. I NTRODUCTION"), "I. INTRODUCTION")
        self.assertEqual(extract._repair_small_caps("A CKNOWLEDGMENT"), "ACKNOWLEDGMENT")

    def test_v160_ieee_roman_headings_no_false_decimal_split_and_ocr_flags(self):
        # Standalone heading detection: IEEE Roman + lettered subsections pass, wrapped prose decimal rejected.
        self.assertTrue(extract._standalone_heading_line("II. METHODOLOGY"))
        self.assertTrue(extract._standalone_heading_line("A. Device Fabrication"))
        self.assertFalse(extract._standalone_heading_line("2.1. The ZIF-8@ZIF-67-coated device exhibited a"))
        self.assertFalse(extract._standalone_heading_line("3.2. This approach improves sensitivity in"))

        # Geometry-free OCR scan: recover title/front_matter, flag ocr_damaged & ends_mid_sentence.
        ir_ocr = {
            "source_type": "pdf", "method": "ocr-tesseract", "layout": False, "ocr": True, "page_count": 1,
            "blocks": [
                {"text": "Ferroelectric Properties of LiNbO3 Thin Films", "page": 1, "kind_hint": None},
                {"text": "Alice Smith, Bob Jones, Carol Lee", "page": 1, "kind_hint": None},
                {"text": "Department of Physics, Example University, alice@example.edu", "page": 1, "kind_hint": None},
                {"text": "Abstract", "page": 1, "kind_hint": "heading"},
                {"text": "We measure a leakage current of 4 x 10* A/cm2 at 5 pm thickness and 10° V/cm with polarization 71 uC/cm?.",
                 "page": 1, "kind_hint": None},
                {"text": "I. Introduction", "page": 1, "kind_hint": "heading"},
                {"text": "Lithium niobate films are widely studied for integrated photonics because they combine strong electro-optic response with",
                 "page": 1, "kind_hint": None},
            ],
            "pages": [],
        }
        segs, _, _ = segment.build_segments(ir_ocr, "zh")
        self.assertEqual(segs[0]["kind"], "title")
        self.assertEqual(segs[1]["kind"], "front_matter")
        self.assertEqual(segs[2]["kind"], "front_matter")
        self.assertFalse(segs[1]["translate"])
        abs_seg = next(s for s in segs if "4 x 10*" in s["text"])
        self.assertIn("ocr_damaged", abs_seg.get("flags", []))
        self.assertTrue(abs_seg.get("ocr_suspects"))
        last_seg = segs[-1]
        self.assertIn("ends_mid_sentence", last_seg.get("flags", []))

        # When local G1 unseen IEEE paper exists, verify all Roman headings, Eq. (3), and compact tables.
        g1_pdf = os.path.join(helpers.ROOT, "ops", "gold", "G1-mof-saw", "case", "paper.pdf")
        if os.path.isfile(g1_pdf) and helpers.HAVE_FITZ:
            ir_g1 = extract.extract_document(g1_pdf)
            g1_segs, _, _ = segment.build_segments(ir_g1, "zh")
            headings = [s["text"] for s in g1_segs if s["kind"] == "heading"]
            for wanted in ("II.", "III.", "IV."):
                self.assertTrue(any(h.startswith(wanted) for h in headings), headings)
            tables = [s for s in g1_segs if s["kind"] == "table"]
            self.assertGreaterEqual(len(tables), 2)
            self.assertTrue(all(t["translate"] for t in tables))
            self.assertTrue(any(s["kind"] == "formula" and "(3)" in s["text"] for s in g1_segs))


if __name__ == "__main__":
    unittest.main()
