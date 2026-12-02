"""The whole pipeline on real papers, driven the way an agent drives it.

Covers AC3 to AC8 of docs/specs/translation-skill/requirements.md on the papers in samples/.

A scripted translator stands in for the model. For each paragraph it keeps every protected token and
every locked term, writes references to figures, tables, sections and cited authors the way SKILL.md
tells a translator to write them, and pads with Chinese filler. It says nothing about translation
quality. It lets these tests show two things on real text: a translation that keeps everything gets
no error, and one defect put into it is reported with the ID of its paragraph.
"""
import json
import os
import re
import shutil
import time
import unittest

from tests import helpers
from tests.helpers import read_json, run_lt, translation_file, write

import lt_check as invariants  # noqa: E402
import lt_check as terms  # noqa: E402
import lt_intake as extract  # noqa: E402
from lt_text import words  # noqa: E402

SAMPLES = os.path.join(helpers.ROOT, "samples")
PAPER_A = "arxiv-2611.34188v1.pdf"      # two columns, citations by author and year, tables
PAPER_B = "arxiv-2611.29520v1.pdf"      # two columns, 55 display equations
SHELL_LIMIT_SECONDS = 60                 # the DeepSeek Harness stops a shell command after this (D4)
CONTRACT = {
    "translation": "string: 译文全文", "bilingual_alignment": "array: 段落级双语对照", "glossary": "array",
    "verification": "object", "evidence": "array: 每段在原文中的页码与位置", "status": "string",
    "sources": "array", "uncertainty": "array", "change_records": "array",
}
HONESTY_FIELDS = ("status", "sources", "uncertainty", "change_records")
CASE_GLOSSARY = "source\ttarget\nindirect prompt injection\t间接提示注入\nretrieval-augmented generation\t检索增强生成\n"
AGENT_GLOSSARY = ("indirect prompt injection => 间接提示注入\n"
                  "retrieval-augmented generation => 检索增强生成 | avoid: 检索增强的生成\n"
                  "mutual information => 互信息\nlarge language model => 大语言模型\n")
TASK = "# 任务\n\n请把 paper.pdf 的摘要和第 1 节（Introduction）翻译成中文，输出段落级双语对照，并给出术语表。\n"


def pdf_ready():
    """True when this machine can read the text layer of a PDF with coordinates."""
    return helpers.HAVE_FITZ or bool(shutil.which("pdftotext"))


PDF_READY = pdf_ready()
REF_WORDS = (
    (r"^Fig(?:ure)?s?\.?\s*", "图 "), (r"^(?:Tables?|Tab\.)\s*", "表 "), (r"^Eq(?:uation|n)?s?\.?\s*", "式 "),
    (r"^Appendi(?:x|ces)\s*", "附录 "), (r"^Algorithms?\s*", "算法 "),
)


def as_translator_writes(token):
    """A protected token in the form the translation rules of SKILL.md ask for: 图 2a, 表 1, 第 3.2 节."""
    raw = token["raw"]
    if token["kind"] == "ref":
        section = re.match(r"^(?:Sec(?:tion)?s?\.?|\u00a7)\s*", raw)
        if section:
            return "第 " + re.sub(r"\s*\band\b\s*", " 和 ", raw[section.end():]) + " 节"
        for pattern, word in REF_WORDS:
            if re.match(pattern, raw):
                rest = re.sub(r"\s*\b(?:and|&)\b\s*", " 和 ", re.sub(pattern, "", raw))
                return word + re.sub(r"\s*\bto\b\s*", " 至 ", rest)
    if token["kind"] == "citation" and token.get("style") == "author-year":
        text = re.sub(r"\s+and\s+", " 和 ", re.sub(r"\s+et\s+al\.?", " 等", raw))
        return text.replace("(", "（").replace(")", "）")
    return raw


def scripted(segment, matcher):
    """The scripted translation of one paragraph: one target sentence for each source sentence."""
    text = segment["text"]
    sentences = segment.get("sentences") or [text]
    slots = [[] for _ in sentences]
    for entry, count in matcher.find(text):
        slots[0].extend([entry["target"]] * count)
    for token in invariants.extract(text):
        place = next((i for i, sentence in enumerate(sentences) if token["raw"] in sentence), len(sentences) - 1)
        slots[place].append(as_translator_writes(token))
    out = []
    for sentence, parts in zip(sentences, slots):
        pad = "译" * max(4, int(1.3 * len(words(sentence))))
        out.append(pad + ("，" + "、".join(parts) if parts else ""))
    return "。".join(out) + "。"


class Run(object):
    """One case folder and the commands run in it, each kept with its output, its time and the result it left."""

    def __init__(self, name, paper, task=TASK, contract=None, glossary=CASE_GLOSSARY, source=None):
        base = helpers.scratch("pipeline-" + name)
        self.case_id = "pipeline-" + name
        self.input_dir, self.work_dir, self.output_dir = (os.path.join(base, part) for part in
                                                          ("input", "work", "output"))
        os.makedirs(self.input_dir)
        if source is None:
            shutil.copyfile(os.path.join(SAMPLES, paper), os.path.join(self.input_dir, "paper.pdf"))
        else:
            source(os.path.join(self.input_dir, "paper.pdf"))
        case = {"case_id": self.case_id, "materials": {"paper": "paper.pdf"},
                "output_contract": CONTRACT if contract is None else contract}
        if glossary:
            write(os.path.join(self.input_dir, "glossary.tsv"), glossary)
            case["materials"]["glossary"] = "glossary.tsv"
        write(os.path.join(self.input_dir, "case.json"), json.dumps(case, ensure_ascii=False, indent=1))
        write(os.path.join(self.input_dir, "task.md"), task)
        self.steps = []

    def lt(self, *args):
        started = time.time()
        code, text = run_lt(list(args), self.input_dir, self.work_dir, self.output_dir)
        step = {"args": args, "code": code, "text": text, "seconds": time.time() - started, "result": None,
                "problem": None}
        try:
            step["result"] = read_json(os.path.join(self.output_dir, "result.json"))
        except (OSError, ValueError) as exc:
            step["problem"] = "%s: %s" % (type(exc).__name__, exc)
        self.steps.append(step)
        return step

    def work(self, name):
        return read_json(os.path.join(self.work_dir, name))

    def segments(self):
        return self.work("segments.json")["segments"]

    def set_glossary(self, text):
        write(os.path.join(self.work_dir, "glossary.txt"), text)

    def blocks(self, ids):
        """The scripted translation of these paragraphs, with the glossary as it is locked now."""
        matcher = terms.Matcher(self.work("glossary.lock.json")["entries"])
        by_id = {segment["id"]: segment for segment in self.segments()}
        return {sid: scripted(by_id[sid], matcher) for sid in ids}

    def translate(self, change=None, batches=None):
        """Follow the protocol: `next` prints a batch, its file is written, `next` again, until none is left.

        `change(blocks)` may alter a batch before it is written. `batches` stops after that many.
        A paragraph that `change` left out is printed again by `next`. This translator does not go
        back to it, so the loop ends when a batch holds nothing new. Returns the last `next` step.
        """
        written = 0
        offered = set()
        for _ in range(60):
            step = self.lt("next")
            target = re.search(r"tr/(batch_\w+\.txt) =====", step["text"])
            ids = re.findall(r"^@@ (P\d+)", step["text"], re.M)
            if step["code"] != 0 or not target or (batches is not None and written >= batches):
                return step
            if set(ids) <= offered:
                return step
            offered.update(ids)
            blocks = self.blocks(ids)
            if change is not None:
                blocks = change(blocks)
            write(os.path.join(self.work_dir, "tr", target.group(1)), translation_file(blocks))
            written += 1
        raise AssertionError("next printed 60 batches without coming to an end")

    def shift_clock(self, seconds):
        """Move the start of the run into the past, as if this many seconds had been used."""
        state = self.work("state.json")
        state["t0"] -= seconds
        write(os.path.join(self.work_dir, "state.json"), json.dumps(state, ensure_ascii=False))


def source_numbers(sentence_map):
    """The source sentence numbers a sentence map names: "1=1 2-3=2 4=-" names 1, 2, 3 and 4."""
    numbers = []
    for unit in sentence_map.split():
        left = unit.split("=")[0]
        if left == "-":
            continue
        for part in left.split(","):
            low, _, high = part.partition("-")
            numbers.extend(range(int(low), int(high or low) + 1))
    return sorted(numbers)


def introduction_ids(segments):
    """IDs of the translatable paragraphs from the heading Abstract up to the heading of section 2."""
    start = next(i for i, s in enumerate(segments) if s["kind"] == "heading" and s["text"].strip() == "Abstract")
    end = next(i for i, s in enumerate(segments) if s["kind"] == "heading" and s["text"].startswith("2 "))
    return [s["id"] for s in segments[start:end] if s.get("translate")], segments[start]["id"], segments[end - 1]["id"]


@unittest.skipUnless(PDF_READY, "no tool on this machine reads the text layer of a PDF")
class CleanRun(unittest.TestCase):
    """Abstract and section 1 of a real two-column paper, from `prepare` to `finalize`."""

    @classmethod
    def setUpClass(cls):
        run = cls.run_ = Run("clean", PAPER_A)
        cls.prepare = run.lt("prepare")
        cls.segments = run.segments()
        cls.dropped = run.work("segments.json")["dropped"]
        # Small batches, so that this short scope still takes several of them.
        cls.scope = run.lt("scope", "--sections", "Abstract;1", "--batch-chars", str(cls.BATCH_CHARS))
        run.set_glossary(AGENT_GLOSSARY)
        cls.last_next = run.translate()
        cls.check = run.lt("check")
        cls.finalize = run.lt("finalize")
        cls.result = cls.finalize["result"]
        cls.state = run.work("state.json")
        cls.expected_ids, cls.first_id, cls.last_id = introduction_ids(cls.segments)

    BATCH_CHARS = 2500

    def test_every_command_succeeds_within_the_time_a_shell_call_may_take(self):
        self.assertGreaterEqual(len(self.run_.steps), 6)
        for step in self.run_.steps:
            self.assertEqual(step["code"], 0, "%s failed:\n%s" % (step["args"], step["text"]))
            self.assertLess(step["seconds"], SHELL_LIMIT_SECONDS, step["args"])

    def test_a_valid_result_exists_after_every_command(self):
        states = []
        for step in self.run_.steps:
            self.assertIsNone(step["problem"], step["args"])
            result = step["result"]
            self.assertEqual(result["case_id"], self.run_.case_id)
            for field in tuple(CONTRACT) + HONESTY_FIELDS:
                self.assertIn(field, result, "%s after %s" % (field, step["args"]))
            self.assertEqual(result["status"], result["status_detail"]["state"])
            states.append(result["status"])
        # Partial from the first command on, success only once every paragraph in scope is translated.
        self.assertEqual(states[0], "partial")
        self.assertEqual(states[-2:], ["success", "success"])
        self.assertEqual(set(states), {"partial", "success"})
        first_success = states.index("success")
        self.assertTrue(all(state == "success" for state in states[first_success:]))

    def test_source_paragraphs_are_numbered_in_reading_order(self):
        ids = [segment["id"] for segment in self.segments]
        self.assertEqual(ids, ["P%03d" % number for number in range(1, len(ids) + 1)])
        self.assertGreaterEqual(len(ids), 200)
        self.assertEqual(self.segments[0]["kind"], "title")
        self.assertTrue(self.segments[0]["text"].startswith("MINE: A Training-Free Defense"))
        pages = [segment["page"] for segment in self.segments]
        self.assertEqual(pages, sorted(pages))
        self.assertEqual((pages[0], pages[-1]), (1, 14))

    def test_paragraphs_cut_by_a_column_or_a_page_are_joined(self):
        across_columns = [s for s in self.segments if "joined_across_columns" in s.get("flags", [])]
        across_pages = [s for s in self.segments if "joined_across_pages" in s.get("flags", [])]
        self.assertGreaterEqual(len(across_columns), 5)
        self.assertGreaterEqual(len(across_pages), 3)
        for segment in across_pages:
            self.assertGreater(segment["page_end"], segment["page"])
        self.assertIn("已自动接续跨栏/跨页段落", self.prepare["text"])

    def test_what_is_not_translated_is_kept_and_named(self):
        references = [s for s in self.segments if s["kind"] == "reference"]
        self.assertGreaterEqual(len(references), 45)
        self.assertLessEqual(len(references), 55)
        self.assertTrue(all(s["page"] <= 11 for s in references))
        self.assertFalse(any(s["translate"] for s in references))
        self.assertTrue(all(s["why_not"] for s in references))
        # Appendix sections after the reference list (pages 12-14) are body text, not references (F15/T20).
        appendix = [s for s in self.segments if s["page"] >= 12 and s["translate"]]
        self.assertGreaterEqual(len(appendix), 45)
        # The sideways preprint stamp of page 1 is taken out and listed, not lost.
        self.assertTrue(any(item["text"].startswith("arXiv:2611.34188v1") and item["page"] == 1
                            for item in self.dropped))
        self.assertEqual(self.result["verification"]["dropped_from_source"], self.dropped)

    def test_scope_is_the_part_the_task_names(self):
        self.assertIn("共 %d 段" % len(self.expected_ids), self.scope["text"])
        self.assertEqual(len(self.expected_ids), 14)
        # The scope holds every paragraph of the two sections. The figure text among them is kept as source,
        # so it is in the scope and not among the paragraphs to translate.
        scope = self.state["scope"]["ids"]
        ids = [segment["id"] for segment in self.segments]
        self.assertEqual(scope, ids[ids.index(self.first_id):ids.index(self.last_id) + 1])
        translate = {segment["id"] for segment in self.segments if segment["translate"]}
        self.assertEqual([sid for sid in scope if sid in translate], self.expected_ids)
        self.assertEqual(len(scope) - len(self.expected_ids), 1)
        task = self.result["skill_output"]["task"]
        self.assertEqual(task["source_paragraphs_total"], len(self.segments))
        self.assertGreater(task["paragraphs_after_scope"], 190)

    def test_batches_cover_the_scope_once_and_keep_to_their_size(self):
        printed = []
        for step in self.run_.steps:
            if step["args"] == ("next",):
                printed.extend(re.findall(r"^@@ (P\d+)", step["text"], re.M))
        self.assertEqual(printed, self.expected_ids)
        batches = self.state["batches"]
        self.assertEqual([sid for batch in batches for sid in batch["ids"]], self.expected_ids)
        self.assertGreaterEqual(len(batches), 3)
        for batch in batches:
            # A batch stays under the limit, unless one paragraph alone, with its heading, is longer.
            self.assertTrue(batch["chars"] <= self.BATCH_CHARS or len(batch["ids"]) <= 2, batch)
        files = sorted(os.listdir(os.path.join(self.run_.work_dir, "tr")))
        self.assertEqual(files, ["batch_%02d.txt" % (index + 1) for index in range(len(batches))])
        self.assertIn("全部 %d 批已译完" % len(batches), self.last_next["text"])

    def test_glossary_of_the_case_is_locked_with_the_terms_of_the_agent(self):
        first_next = next(step for step in self.run_.steps if step["args"] == ("next",))
        self.assertIn("术语表已锁定 4 条（案例 2，种子", first_next["text"])
        glossary = {item["source"]: item for item in self.result["glossary"]}
        self.assertEqual(glossary["indirect prompt injection"]["origin"], "case")
        self.assertEqual(glossary["retrieval-augmented generation"]["origin"], "case")
        self.assertIn(glossary["mutual information"]["origin"], ("agent", "seed"))
        for item in glossary.values():
            self.assertGreaterEqual(item["paragraphs"], 1, item["source"])
            self.assertEqual(item["paragraphs"], item["paragraphs_consistent"], item["source"])

    def test_translation_that_keeps_everything_has_no_error(self):
        metrics = self.result["verification"]["metrics"]
        self.assertEqual((metrics["segments_in_scope"], metrics["segments_translated"]), (14, 14))
        self.assertEqual(metrics["errors"], 0, self.result["verification"]["errors"])
        self.assertEqual((metrics["coverage_rate"], metrics["term_consistency_rate"], metrics["protected_rate"]),
                         (1.0, 1.0, 1.0))
        by_kind = metrics["protected_by_kind"]
        self.assertGreaterEqual(by_kind["citation"]["total"], 15)
        self.assertGreaterEqual(by_kind["ref"]["total"], 5)
        self.assertGreaterEqual(by_kind["number"]["total"], 4)
        self.assertEqual(self.result["status"], "success")

    def test_references_are_checked_in_the_form_a_translator_writes(self):
        translation = self.result["translation"]
        for written in ("图 1a", "图 1b", "第 5.4 节", "第 6 节", "Perez 和 Ribeiro, 2022", "Lewis 等, 2020"):
            self.assertIn(written, translation)
        for source_form in ("Figure 1", "Section 5.4", "et al.", "Perez and Ribeiro"):
            self.assertNotIn(source_form, translation)

    def test_every_translated_paragraph_points_back_to_the_source(self):
        pairs = self.result["bilingual_alignment"]
        self.assertEqual((pairs[0]["id"], pairs[-1]["id"]), (self.first_id, self.last_id))
        by_id = {segment["id"]: segment for segment in self.segments}
        for pair in pairs:
            self.assertEqual(pair["source"], by_id[pair["id"]]["text"])
            self.assertIn("p.%d" % by_id[pair["id"]]["page"], pair["location"])
        translated = [pair for pair in pairs if pair["state"] == "translated"]
        self.assertEqual([pair["id"] for pair in translated], self.expected_ids)
        for pair in translated:
            if pair["kind"] != "paragraph":
                continue
            self.assertIn("§", pair["location"])
            # Every sentence of the source is named by its number, and none of its text is repeated.
            sentences = pair["sentences"]
            self.assertEqual(sentences["source"], len(by_id[pair["id"]]["sentences"]), pair["id"])
            self.assertEqual(source_numbers(sentences["map"]), list(range(1, sentences["source"] + 1)), pair["id"])
            self.assertEqual(sorted(sentences), ["confidence", "map", "source", "target"])

    def test_figure_text_inside_the_scope_stays_in_place_as_source(self):
        kept = [pair for pair in self.result["bilingual_alignment"] if pair["state"] == "kept_as_source"]
        self.assertEqual([pair["kind"] for pair in kept], ["figure_text"])
        self.assertEqual(kept[0]["translation"], kept[0]["source"])
        self.assertTrue(kept[0]["reason"])
        self.assertTrue(any("图内文字" in item["text"] for item in self.result["uncertainty"]))

    def test_evidence_names_file_page_and_place_of_every_paragraph(self):
        pairs = self.result["bilingual_alignment"]
        evidence = self.result["evidence"]
        self.assertEqual([item["id"] for item in evidence], [pair["id"] for pair in pairs])
        for item, pair in zip(evidence, pairs):
            self.assertEqual((item["file"], item["page"], item["location"]), ("paper.pdf", pair["page"], pair["location"]))
            # The source text of the paragraph is in the paragraph list. The evidence does not quote it again.
            self.assertEqual(sorted(item), ["file", "id", "kind", "location", "page", "state"])
        source = self.result["sources"][0]
        self.assertEqual((source["file"], source["pages"], source["extraction"]["method"] is not None),
                         ("paper.pdf", 14, True))
        with open(os.path.join(SAMPLES, PAPER_A), "rb") as handle:
            import hashlib
            self.assertEqual(source["sha256"], hashlib.sha256(handle.read()).hexdigest())

    def test_output_folder_holds_the_result_alone_and_the_reports_are_in_the_work_folder(self):
        self.assertEqual(os.listdir(self.run_.output_dir), ["result.json"])
        reports = os.path.join(self.run_.work_dir, "reports")
        for name in ("bilingual.md", "glossary.tsv", "sentence_alignment.tsv", "verification_report.md"):
            self.assertGreater(os.path.getsize(os.path.join(reports, name)), 200, name)
        with open(os.path.join(reports, "bilingual.md"), encoding="utf-8") as handle:
            text = handle.read()
        for sid in self.expected_ids:
            self.assertIn("## %s " % sid, text)

    def test_result_file_stays_close_to_the_texts_it_must_hold(self):
        # The contract of this run asks for the translation as one text and again paragraph by paragraph,
        # so the file must hold the source once and the translation twice. Before D14 it held every
        # sentence a second time, an excerpt of every paragraph in the evidence, and indentation.
        pairs = self.result["bilingual_alignment"]
        must = sum(len(pair["source"].encode("utf-8")) for pair in pairs) + \
            2 * sum(len(pair["translation"].encode("utf-8")) for pair in pairs)
        size = os.path.getsize(os.path.join(self.run_.output_dir, "result.json"))
        # Allowed beside the texts: a quarter for JSON escapes and separators, 400 bytes for each paragraph
        # (ID, kind, place, state, terms, kept tokens, sentence numbers) and 8 KB for what does not grow
        # with the paper (status, sources, glossary, verification, the record of the run).
        # Measured on this run: 52883 bytes before D14, 31602 after, for 15760 bytes of text.
        allowed = 1.25 * must + 400 * len(pairs) + 8000
        self.assertLess(size, allowed, "result.json has %d bytes for %d bytes of text in %d paragraphs"
                        % (size, must, len(pairs)))
        with open(os.path.join(self.run_.output_dir, "result.json"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertFalse([line for line in lines if line[:1] in (" ", "\t")])


@unittest.skipUnless(PDF_READY, "no tool on this machine reads the text layer of a PDF")
class InjectedDefects(unittest.TestCase):
    """Five defects in five paragraphs of the same run. Each must be reported with its paragraph, then fixed."""

    @classmethod
    def setUpClass(cls):
        run = cls.run_ = Run("defects", PAPER_A)
        run.lt("prepare")
        run.lt("scope", "--sections", "Abstract;1")
        run.set_glossary(AGENT_GLOSSARY)
        segments = run.segments()

        def having(part, kind="paragraph"):
            ids, _, _ = introduction_ids(segments)
            return next(s["id"] for s in segments if s["id"] in ids and s["kind"] == kind and part in s["text"])

        # The dropped paragraph is the last one in scope: `next` prints an earlier one again before it
        # goes on, so a real run cannot skip a paragraph in the middle and still reach the end.
        cls.dropped = having("Our contributions: Method. We introduce MINE")
        cls.number = having("with an average of 4,032 words per context")
        cls.citation = having("(Lewis et al., 2020; Karpukhin et al., 2020;")
        cls.term = having("high mutual information (MI) with the query")
        cls.label = having("(Figure 1a)")
        cls.backfilled = cls.citation
        cls.touched = {}

        def spoil(blocks):
            def edit(sid, old, new):
                if sid in blocks:
                    assert old in blocks[sid], (sid, old, blocks[sid])
                    cls.touched[sid] = blocks[sid]
                    blocks[sid] = blocks[sid].replace(old, new)

            if cls.dropped in blocks:
                cls.touched[cls.dropped] = blocks.pop(cls.dropped)
            edit(cls.number, "4,032", "4,023")
            edit(cls.citation, "Karpukhin 等, 2020、", "")
            edit(cls.term, "互信息", "共同信息")
            edit(cls.label, "图 1a", "图 1")
            if cls.backfilled in blocks:
                # A variant the glossary lists under avoid: the script puts the locked translation back.
                assert "检索增强生成" in blocks[cls.backfilled]
                blocks[cls.backfilled] = blocks[cls.backfilled].replace("检索增强生成", "检索增强的生成")
            return blocks

        run.translate(spoil)
        cls.first_check = run.lt("check")
        cls.first_result = cls.first_check["result"]
        cls.first_errors = run.work("verification.json")["errors"]
        write(os.path.join(run.work_dir, "tr", "fix_01.txt"), translation_file(cls.touched))
        cls.second_check = run.lt("check")
        cls.finalize = run.lt("finalize")
        cls.result = cls.finalize["result"]

    def errors(self, sid):
        return [(error["kind"], error["message"]) for error in self.first_errors if error["id"] == sid]

    def test_the_five_paragraphs_are_different_and_all_were_changed(self):
        ids = [self.dropped, self.number, self.citation, self.term, self.label]
        self.assertEqual(len(set(ids)), 5)
        self.assertEqual(sorted(self.touched), sorted(ids))

    def test_dropped_paragraph(self):
        self.assertEqual(self.errors(self.dropped), [("coverage", "该段没有译文")])
        self.assertIn("未译段落 1 段：%s" % self.dropped, self.first_check["text"])
        self.assertIn(self.dropped, self.first_result["status_detail"]["handover"])
        self.assertEqual(self.first_result["verification"]["metrics"]["segments_translated"], 13)

    def test_changed_number(self):
        self.assertEqual(self.errors(self.number), [("number", "数字 4032 缺失或被改动")])
        self.assertIn("%s: 数字 4032 缺失或被改动 [4,032]" % self.number, self.first_check["text"])

    def test_lost_citation(self):
        self.assertEqual(self.errors(self.citation),
                         [("citation", "引用 Karpukhin 2020 缺失（作者姓名须保留原文拼写）")])

    def test_wrong_term(self):
        self.assertEqual(self.errors(self.term), [("term", "术语“mutual information”须译为“互信息”")])

    def test_lost_part_letter_of_a_figure_label(self):
        self.assertEqual(self.errors(self.label), [("ref", "图/表/公式/章节编号缺失：1a")])

    def test_nothing_else_is_reported_and_the_status_is_partial(self):
        self.assertEqual(len(self.first_errors), 5, self.first_errors)
        self.assertIn("需要修正的段落（5 段）", self.first_check["text"])
        self.assertIn("fix_01.txt", self.first_check["text"])
        self.assertEqual(self.first_result["status"], "partial")
        unresolved = [item for item in self.first_result["uncertainty"] if item["type"] == "unresolved_check"]
        self.assertEqual(len(unresolved), 5)

    def test_avoided_variant_is_put_back_by_the_script_and_recorded(self):
        self.assertFalse(any(kind == "term" for kind, _ in self.errors(self.backfilled)))
        pair = next(p for p in self.result["bilingual_alignment"] if p["id"] == self.backfilled)
        self.assertIn("检索增强生成", pair["translation"])
        self.assertNotIn("检索增强的生成", pair["translation"])
        records = [r["detail"] for r in self.first_result["change_records"] if r["action"] == "glossary_backfill"]
        self.assertTrue(any("检索增强的生成 -> 检索增强生成" in detail and self.backfilled in detail for detail in records))
        self.assertGreaterEqual(self.first_result["verification"]["metrics"]["term_backfilled"], 1)

    def test_corrected_paragraphs_clear_every_error(self):
        self.assertIn("未解决错误 0", self.second_check["text"])
        self.assertEqual(self.result["status"], "success")
        self.assertEqual(self.result["verification"]["errors"], [])
        self.assertEqual(self.result["verification"]["metrics"]["coverage_rate"], 1.0)
        revisions = [r["detail"] for r in self.result["change_records"] if r["action"] == "revision"]
        self.assertEqual(len(revisions), 1)
        for sid in self.touched:
            self.assertIn(sid, revisions[0])


@unittest.skipUnless(PDF_READY, "no tool on this machine reads the text layer of a PDF")
class BudgetAndRecovery(unittest.TestCase):
    """The whole paper is in scope and the run is cut short: by the clock, and by simply not going on."""

    @classmethod
    def setUpClass(cls):
        run = cls.run_ = Run("budget", PAPER_A, task="# 任务\n\n请把 paper.pdf 全文翻译成中文。\n")
        run.lt("prepare")
        run.set_glossary(AGENT_GLOSSARY)
        cls.after_one = run.translate(batches=1)          # batch 1 written, batch 2 printed, then nothing
        cls.batches = run.work("state.json")["batches"]
        cls.again = run.lt("prepare")                    # the agent lost track and starts over
        cls.kept = run.lt("status")
        run.shift_clock(540)                             # 580 s used: past the soft stop at 560 s
        cls.soft = run.lt("next")
        run.shift_clock(160)                             # 740 s used: past the hard stop at 700 s
        cls.hard = run.lt("next")
        cls.late_check = run.lt("check")
        cls.finalize = run.lt("finalize")
        cls.result = cls.finalize["result"]

    def test_result_left_by_an_interrupted_run_is_an_honest_partial(self):
        result = self.after_one["result"]
        metrics = result["verification"]["metrics"]
        done = len(self.batches[0]["ids"])
        self.assertGreaterEqual(len(self.batches), 5)
        self.assertEqual((metrics["segments_in_scope"], metrics["segments_translated"]), (151, done))
        self.assertEqual(result["status"], "partial")
        detail = result["status_detail"]
        self.assertIn("151 段中已译 %d 段" % done, detail["reason"])
        self.assertIn(self.batches[1]["ids"][0], detail["handover"])
        self.assertIn("lt.py\" next", detail["handover"])
        self.assertIn("lt.py\" finalize", detail["handover"])
        states = {pair["state"] for pair in result["bilingual_alignment"]}
        self.assertEqual(states, {"translated", "untranslated", "kept_as_source"})
        self.assertIn("【未译 %s】" % self.batches[1]["ids"][0], result["translation"])

    def test_running_prepare_again_keeps_what_was_translated(self):
        self.assertEqual(self.again["code"], 0, self.again["text"])
        done = len(self.batches[0]["ids"])
        self.assertIn("151 段中已译 %d 段" % done, self.kept["text"])
        self.assertIn("未完成批次：2", self.kept["text"])
        self.assertEqual(self.kept["result"]["verification"]["metrics"]["segments_translated"], done)
        state = self.run_.work("state.json")
        self.assertEqual(state["glossary_locked"], True)
        self.assertEqual(state["batches"], self.batches)

    def test_past_the_soft_stop_the_batch_in_hand_is_the_last(self):
        self.assertIn("⚠", self.soft["text"])
        self.assertIn("译完手头这一批就运行 finalize", self.soft["text"])
        self.assertIn("@@ %s" % self.batches[1]["ids"][0], self.soft["text"])

    def test_past_the_hard_stop_no_batch_is_printed(self):
        self.assertIn("⛔", self.hard["text"])
        self.assertIn("剩余批次不再输出。请立刻运行", self.hard["text"])
        self.assertNotIn("@@ P", self.hard["text"])
        # A check this late asks for no correction and no further translation: it points at finalize only.
        self.assertNotIn("需要修正的段落", self.late_check["text"])
        self.assertNotIn("继续翻译请运行", self.late_check["text"])
        self.assertIn("下一步运行", self.late_check["text"])
        self.assertIn("finalize", self.late_check["text"])

    def test_finalize_at_the_end_of_the_budget_names_what_is_left(self):
        self.assertEqual(self.finalize["code"], 0, self.finalize["text"])
        self.assertLess(self.finalize["seconds"], SHELL_LIMIT_SECONDS)
        self.assertEqual(self.result["status"], "partial")
        detail = self.result["status_detail"]
        self.assertIn("其余未译", detail["reason"])
        self.assertIn("未译段落", detail["handover"])
        self.assertGreater(self.result["skill_output"]["timing"]["elapsed_s"], 700)
        self.assertIn("人工接管位置", self.finalize["text"])
        self.assertIn("结果摘要：共 ", self.finalize["text"])
        self.assertIn("uncertainty 共 ", self.finalize["text"])
        self.assertEqual(os.listdir(self.run_.output_dir), ["result.json"])
        for name in ("bilingual.md", "verification_report.md"):
            self.assertTrue(os.path.isfile(os.path.join(self.run_.work_dir, "reports", name)), name)

    def test_request_budget_stops_batches_from_script_call_count_alone(self):
        run = Run("req-budget", PAPER_A, task="# 任务\n\n请把 paper.pdf 全文翻译成中文。\n")
        run.lt("prepare")
        run.set_glossary(AGENT_GLOSSARY)
        run.translate(batches=1)
        # Normal mid-run call count (e.g. ROKS 15 calls -> est 36) stays well below soft stop (48).
        state_path = os.path.join(run.work_dir, "state.json")
        state = helpers.read_json(state_path)
        state["calls"] = 14
        helpers.write(state_path, json.dumps(state, ensure_ascii=False))
        normal = run.lt("status")
        self.assertIn("估计请求约 36/64 次", normal["text"])
        self.assertNotIn("⚠", normal["text"])
        self.assertNotIn("⛔", normal["text"])
        # Soft stop at calls=21 -> est=48/64 (elapsed time is still <100 s): prints warning AND current batch.
        state = helpers.read_json(state_path)
        state["calls"] = 20
        helpers.write(state_path, json.dumps(state, ensure_ascii=False))
        soft = run.lt("next")
        self.assertIn("⚠", soft["text"])
        self.assertIn("48/64 次请求", soft["text"])
        self.assertIn("@@ P", soft["text"])
        # Hard stop at calls=25 -> est=56/64: refuses to print another batch and directs check/next to finalize.
        state = helpers.read_json(state_path)
        state["calls"] = 24
        helpers.write(state_path, json.dumps(state, ensure_ascii=False))
        hard = run.lt("next")
        self.assertIn("⛔", hard["text"])
        self.assertIn("56/64 次请求", hard["text"])
        self.assertIn("剩余批次不再输出。请立刻运行", hard["text"])
        self.assertNotIn("@@ P", hard["text"])
        late_check = run.lt("check")
        self.assertNotIn("需要修正的段落", late_check["text"])
        self.assertNotIn("继续翻译请运行", late_check["text"])
        self.assertIn("finalize", late_check["text"])


@unittest.skipUnless(PDF_READY, "no tool on this machine reads the text layer of a PDF")
class EquationHeavyPaper(unittest.TestCase):
    """Two pages of a paper with many display equations: a second layout, and sentences cut by formulas."""

    @classmethod
    def setUpClass(cls):
        run = cls.run_ = Run("equations", PAPER_B, task="# 任务\n\n请把 paper.pdf 第 3 至 4 页翻译成中文。\n",
                             glossary="")
        cls.prepare = run.lt("prepare")
        cls.scope = run.lt("scope", "--pages", "3-4")
        run.set_glossary("configuration state function => 组态函数\nspin coupling => 自旋耦合\n")
        run.translate()
        cls.check = run.lt("check")
        cls.finalize = run.lt("finalize")
        cls.result = cls.finalize["result"]
        cls.segments = run.segments()

    def test_every_command_succeeds_in_time(self):
        for step in self.run_.steps:
            self.assertEqual(step["code"], 0, "%s failed:\n%s" % (step["args"], step["text"]))
            self.assertLess(step["seconds"], SHELL_LIMIT_SECONDS, step["args"])

    def test_scope_by_pages(self):
        in_scope = self.run_.work("state.json")["scope"]["ids"]
        by_id = {segment["id"]: segment for segment in self.segments}
        self.assertGreaterEqual(len(in_scope), 10)
        for sid in in_scope:
            segment = by_id[sid]
            self.assertTrue(segment["page"] in (3, 4) or segment.get("page_end") in (3, 4), sid)
        self.assertIn("第 3-4 页", self.result["skill_output"]["task"]["scope"])

    def test_display_equations_stay_as_source_between_the_parts_of_their_sentence(self):
        pairs = self.result["bilingual_alignment"]
        formulas = [pair for pair in pairs if pair["kind"] == "formula"]
        self.assertGreaterEqual(len(formulas), 5)
        for pair in formulas:
            self.assertEqual((pair["state"], pair["translation"]), ("kept_as_source", pair["source"]))
        flags = [flag for pair in pairs for flag in pair.get("flags", [])]
        self.assertIn("continues_into_formula", flags)
        self.assertIn("continues_after_formula", flags)
        note = [item["text"] for item in self.result["uncertainty"] if "行间公式" in item["text"]]
        self.assertEqual(len(note), 1)
        self.assertIn("%d 处行间公式" % len(formulas), note[0])
        self.assertIn("以原 PDF 对应页为准", note[0])

    def test_translation_that_keeps_everything_has_no_error(self):
        metrics = self.result["verification"]["metrics"]
        self.assertEqual(metrics["errors"], 0, self.result["verification"]["errors"])
        self.assertEqual((metrics["coverage_rate"], metrics["protected_rate"]), (1.0, 1.0))
        self.assertEqual(self.result["status"], "success")


def scan_first_page(target):
    """Write a PDF that holds page 1 of paper A as one picture, the way a scanner would deliver it."""
    fitz = helpers.fitz
    source = fitz.open(os.path.join(SAMPLES, PAPER_A))
    scan = fitz.open()
    page = scan.new_page(width=source[0].rect.width, height=source[0].rect.height)
    page.insert_image(page.rect, pixmap=source[0].get_pixmap(dpi=200))
    scan.save(target)
    scan.close()
    source.close()


@unittest.skipUnless(helpers.HAVE_FITZ, "PyMuPDF is needed to build the scanned page")
class ScannedPage(unittest.TestCase):
    """A page without a text layer: reported as unreadable when nothing can read it, read by OCR when a tool can."""

    def test_without_ocr_the_result_is_cannot_judge_and_says_why(self):
        run = Run("scan-no-ocr", PAPER_A, source=scan_first_page, glossary="")
        prepare = run.lt("prepare", "--no-ocr")
        self.assertEqual(prepare["code"], 0, prepare["text"])
        self.assertIn("原文：未能读取。原因：PDF 共 1 页，没有可读的文字层", prepare["text"])
        finalize = run.lt("finalize")
        self.assertEqual(finalize["code"], 0, finalize["text"])
        result = finalize["result"]
        self.assertEqual(result["status"], "cannot_judge")
        detail = result["status_detail"]
        self.assertIn("没有可读的文字层", detail["reason"])
        self.assertIn("--no-ocr", detail["reason"])
        self.assertTrue(any("第 1 页" in limit for limit in detail["limits"]))
        # Nothing is invented: no paragraph, no translation, and every contract field is still there.
        self.assertEqual(result["bilingual_alignment"], [])
        self.assertEqual(result["translation"], "")
        self.assertEqual(result["sources"][0]["paragraphs"], 0)
        for field in CONTRACT:
            self.assertIn(field, result)

    @unittest.skipUnless(extract.ocr_available(), "no OCR engine (tesseract) on this machine")
    def test_with_ocr_the_page_is_read_and_the_result_says_that_it_was(self):
        run = Run("scan-ocr", PAPER_A, source=scan_first_page, glossary="")
        prepare = run.lt("prepare")
        self.assertEqual(prepare["code"], 0, prepare["text"])
        self.assertLess(prepare["seconds"], SHELL_LIMIT_SECONDS)
        self.assertIn("抽取方式 ocr-", prepare["text"])
        segments = run.segments()
        self.assertGreaterEqual(len(segments), 8)
        text = " ".join(segment["text"] for segment in segments)
        for phrase in ("indirect prompt injection", "Abstract", "Introduction"):
            self.assertIn(phrase, text)
        result = prepare["result"]
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("OCR" in limit for limit in result["status_detail"]["limits"]))
        self.assertTrue(any(item["type"] == "extraction" and "OCR" in item["text"] for item in result["uncertainty"]))
        source = result["sources"][0]
        self.assertTrue(source["extraction"]["method"].startswith("ocr-"))
        self.assertEqual(source["extraction"]["text_layer"]["scanned_pages"], [1])


if __name__ == "__main__":
    unittest.main()
