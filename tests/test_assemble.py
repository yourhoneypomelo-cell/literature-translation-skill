"""Contract-driven assembly of result.json and the run from prepare to finalize.

Covers AC3 and AC8 of docs/specs/translation-skill/requirements.md.
"""
import json
import os
import unittest

from tests import helpers
from tests.helpers import make_case, read_json, run_lt, translate_sample, translation_file, write

import lt_output as assemble  # noqa: E402
import lt_output as caselib  # noqa: E402

HONESTY_FIELDS = ("status", "sources", "uncertainty", "change_records")


def canon_stub(state="success"):
    pairs = [{"id": "P001", "kind": "paragraph", "state": "translated", "source": "A.", "translation": "甲。",
              "location": "p.1", "page": 1,
              "basis": {"terms": ["band gap → 带隙"], "translator_notes": ["it 指催化剂"]},
              "sentences": {"source": 1, "target": 1, "map": "1=1", "confidence": "high"}}]
    glossary = [{"source": "band gap", "target": "带隙", "origin": "agent", "note": "", "avoid": [],
                 "source_occurrences": 2, "paragraphs": 1, "paragraphs_consistent": 1, "backfilled": 0,
                 "first_paragraph": "P001"}]
    evidence = [{"id": "P001", "file": "paper.pdf", "page": 1, "location": "p.1", "kind": "paragraph",
                 "state": "translated", "excerpt": "A."}]
    return {
        "case_id": "c1", "status": {"state": state, "label": assemble.STATE_LABEL[state], "reason": "r",
                                    "limits": [], "handover": ""},
        "pairs": pairs, "bilingual_text": "# 双语对照", "translation": "甲。",
        "glossary": glossary, "glossary_text": "source\ttarget\n",
        "verification": {"metrics": {}}, "verification_text": "ok", "uncertainty": [], "uncertainty_text": "",
        "sources": [{"file": "paper.pdf"}], "change_records": [], "limits": [], "metrics": {"errors": 0},
        "formulas": [], "citations": [], "references": [], "captions": [],
        "languages": {"source": "en", "target": "zh"}, "title": None, "artifacts": [], "elapsed": 10,
        "method": "m", "notes": "n",
        "evidence": evidence, "evidence_text": "P001 | paper.pdf | p.1",
        "main_result": {"bilingual_paragraphs": pairs, "glossary": glossary, "verification_summary": "ok"},
    }


class ContractMapping(unittest.TestCase):
    def fill(self, contract, extra=None, state="success"):
        fields = caselib.parse_contract(contract)
        values, report = assemble.fill_contract(fields, canon_stub(state), extra or {})
        return dict(values), {item["field"]: item for item in report}

    def test_field_names_go_to_the_product_they_name(self):
        expected = {
            "case_id": "case_id", "input_id": "case_id", "id": "case_id",
            "translation": "translation", "translated_text": "translation", "全文译文": "translation",
            "bilingual_pairs": "pairs", "aligned_paragraphs": "pairs", "sentence_alignment": "pairs", "段落对照": "pairs",
            "glossary": "glossary", "term_table": "glossary", "term_pairs": "glossary", "术语对照表": "glossary",
            "verification": "verification", "self_check": "verification", "translation_quality": "verification",
            "alignment_check": "verification", "自检清单": "verification",
            "uncertainty": "uncertainty", "needs_human_review": "uncertainty", "translation_uncertainty": "uncertainty",
            "warnings": "uncertainty", "待确认": "uncertainty",
            "evidence": "evidence", "source_locations": "evidence", "证据定位": "evidence",
            "sources": "sources", "provenance": "sources", "来源": "sources",
            "change_records": "change_records", "revision_history": "change_records", "修改记录": "change_records",
            "limitations": "limits", "known_issues": "limits",
            "status": "status", "run_status": "status", "translation_status": "status", "运行状态": "status",
            "status_reason": "status_reason", "failure_reason": "status_reason", "原因": "status_reason",
            "metrics": "metrics", "coverage_rate": "metrics", "term_consistency_rate": "metrics",
            "untranslated": "untranslated", "untranslated_segments": "untranslated", "未译段落": "untranslated",
            "translator_notes": "translator_notes", "译注": "translator_notes", "notes": "notes",
            "verification_summary": "verification_summary", "run_summary": "notes",
            "target_language": "languages", "formulas": "formulas", "citation_markers": "citations",
            "references": "references", "captions": "captions", "output_files": "artifacts",
            "result": "main_result", "final_answer": "main_result", "主要结果": "main_result",
            # Written by the agent: the script holds no summary, conclusion, score or count of the paper.
            "summary": None, "answer_summary": None, "translation_summary": None, "译文摘要": None, "abstract": None,
            "conclusion": None, "key_findings": None, "recommendation": None, "score": None, "rating": None,
            "paragraph_count": None, "abstract_in_one_sentence": None, "reviewer": None, "keywords": None,
        }
        found = {name: assemble.provider_for(name) for name in expected}
        self.assertEqual(found, expected)

    def test_generic_main_result_names_get_the_translation_deliverable(self):
        names = ["result", "results", "answer", "main_result", "final_output", "output", "deliverable", "结果",
                 "主要结果", "输出"]
        values, report = self.fill(names)
        for name in names:
            self.assertEqual(report[name]["provider"], "main_result", name)
            self.assertEqual(values[name]["bilingual_paragraphs"][0]["id"], "P001", name)
            self.assertEqual(values[name]["glossary"][0]["target"], "带隙", name)
            # The translation is written once, paragraph by paragraph, and not a second time as one text.
            self.assertEqual(values[name]["bilingual_paragraphs"][0]["translation"], "甲。", name)
            self.assertNotIn("translation", values[name], name)

    def test_generic_main_result_takes_the_type_the_contract_asks_for(self):
        values, _ = self.fill({"result": "string", "answer": "array", "output": "object"})
        self.assertTrue(values["result"].startswith("# 双语对照"))
        self.assertEqual(values["answer"][0]["translation"], "甲。")
        self.assertIn("bilingual_paragraphs", values["output"])

    def test_fields_only_a_model_can_write_are_left_to_the_agent(self):
        names = ["summary", "answer_summary", "key_findings", "abstract_in_one_sentence", "recommendation"]
        values, report = self.fill(names)
        for name in names:
            self.assertEqual(report[name]["filled_by"], "nobody", name)
            self.assertEqual(values[name]["status"], "not_provided", name)

    def test_evidence_fields_get_paragraph_locations_and_sources_the_files(self):
        values, report = self.fill(["evidence", "source_locations", "证据定位", "sources", "来源"])
        for name in ("evidence", "source_locations", "证据定位"):
            self.assertEqual(report[name]["provider"], "evidence", name)
            # Where the paragraph sits. Its text is in the paragraph list and is not quoted a second time.
            self.assertEqual(values[name][0], {"id": "P001", "file": "paper.pdf", "page": 1, "location": "p.1",
                                               "kind": "paragraph", "state": "translated"})
        for name in ("sources", "来源"):
            self.assertEqual(report[name]["provider"], "sources", name)
            self.assertEqual(values[name], [{"file": "paper.pdf"}])
        as_object, _ = self.fill({"evidence": "object", "locations": "string"})
        self.assertEqual(as_object["evidence"]["files"], [{"file": "paper.pdf"}])
        self.assertEqual(as_object["evidence"]["paragraphs"][0],
                         {"id": "P001", "file": "paper.pdf", "page": 1, "location": "p.1", "kind": "paragraph",
                          "state": "translated"})
        self.assertEqual(as_object["locations"], "P001 | paper.pdf | p.1")

    def test_evidence_quotes_the_source_when_the_contract_names_a_key_for_the_quote(self):
        item = self.fill({"evidence": [{"para_id": "", "page": 0, "quote": ""}]})[0]["evidence"][0]
        self.assertEqual((item["para_id"], item["page"], item["quote"]), ("P001", 1, "A."))
        self.assertNotIn("excerpt", item)

    def test_status_uses_the_words_the_contract_lists(self):
        listed = {"status": {"type": "string", "enum": ["completed", "partial", "unable_to_judge", "refused"]}}
        self.assertEqual(self.fill(listed)[0]["status"], "completed")
        self.assertEqual(self.fill(listed, state="partial")[0]["status"], "partial")
        self.assertEqual(self.fill(listed, state="cannot_judge")[0]["status"], "unable_to_judge")
        self.assertEqual(self.fill(listed, state="refused")[0]["status"], "refused")
        described = {"run_status": "string: 成功/部分完成/无法判断/拒答，并给出原因"}
        self.assertEqual(self.fill(described)[0]["run_status"], "成功")
        self.assertEqual(self.fill(described, state="partial")[0]["run_status"], "部分完成")
        self.assertEqual(self.fill(described, state="cannot_judge")[0]["run_status"], "无法判断")
        self.assertEqual(self.fill(described, state="refused")[0]["run_status"], "拒答")
        untyped = {"status": {"enum": ["success", "partial", "failed"]}}
        self.assertEqual(self.fill(untyped, state="partial")[0]["status"], "partial")

    def test_status_keeps_its_own_word_when_the_contract_has_none_for_it(self):
        listed = {"status": {"type": "string", "enum": ["success", "failed"]}}
        self.assertEqual(self.fill(listed, state="cannot_judge")[0]["status"], "cannot_judge")
        self.assertEqual(self.fill({"status": "string"}, state="partial")[0]["status"], "partial")
        self.assertEqual(self.fill({"status": "string: the run status and its reason"})[0]["status"], "success")

    def test_array_items_carry_the_keys_the_contract_names(self):
        contract = {"paragraphs": [{"para_id": "", "source_text": "", "target_text": "", "source_page": 0,
                                    "translation_note": "", "confidence": "", "reviewer": ""}]}
        item = self.fill(contract)[0]["paragraphs"][0]
        self.assertEqual((item["para_id"], item["source_text"], item["target_text"], item["source_page"]),
                         ("P001", "A.", "甲。", 1))
        self.assertIn("it 指催化剂", item["translation_note"])
        self.assertEqual(item["confidence"], "high")
        self.assertIsNone(item["reviewer"])
        # No text is written twice: our own key goes when a key of the contract holds its content.
        for moved in ("id", "source", "translation", "page"):
            self.assertNotIn(moved, item)
        self.assertEqual(list(item)[:7], ["para_id", "source_text", "target_text", "source_page", "translation_note",
                                          "confidence", "reviewer"])
        self.assertEqual((item["kind"], item["location"], item["state"]), ("paragraph", "p.1", "translated"))
        self.assertEqual(item["sentences"]["map"], "1=1")

    def test_item_keys_given_in_a_json_schema_or_in_a_description(self):
        schema = {"type": "object", "properties": {"pairs": {"type": "array", "items": {
            "type": "object", "properties": {"index": {"type": "string"}, "en": {"type": "string"},
                                             "zh": {"type": "string"}, "location": {"type": "string"}}}}}}
        item = self.fill(schema)[0]["pairs"][0]
        self.assertEqual((item["index"], item["en"], item["zh"], item["location"]), ("P001", "A.", "甲。", "p.1"))
        described = {"bilingual": "list of {id, src, tgt, page}"}
        item = self.fill(described)[0]["bilingual"][0]
        self.assertEqual((item["src"], item["tgt"], item["page"]), ("A.", "甲。", 1))

    def test_glossary_items_carry_the_keys_the_contract_names(self):
        item = self.fill({"glossary": [{"term": "", "zh": "", "count": 0, "owner": ""}]})[0]["glossary"][0]
        self.assertEqual((item["term"], item["zh"], item["count"]), ("band gap", "带隙", 2))
        self.assertIsNone(item["owner"])
        item = self.fill({"terms": [{"source_term": "", "target_term": "", "basis": ""}]})[0]["terms"][0]
        self.assertEqual((item["source_term"], item["target_term"]), ("band gap", "带隙"))

    def test_object_field_without_a_known_name_is_filled_child_by_child(self):
        contract = {"paper_package": {"translated_text": "string", "term_table": "array",
                                      "reviewer_summary": "string"}}
        values, report = self.fill(contract)
        package = values["paper_package"]
        self.assertEqual(package["translated_text"], "甲。")
        self.assertEqual(package["term_table"][0]["target"], "带隙")
        self.assertIsNone(package["reviewer_summary"])
        self.assertEqual(report["paper_package"]["filled_by"], "skill")
        self.assertEqual(report["paper_package"]["missing"], ["paper_package.reviewer_summary"])
        values, report = self.fill(contract, {"paper_package.reviewer_summary": "术语一致。"})
        self.assertEqual(values["paper_package"]["reviewer_summary"], "术语一致。")
        self.assertEqual(report["paper_package"]["missing"], [])

    def test_object_field_whose_children_are_all_unknown_is_left_to_the_agent(self):
        values, report = self.fill({"review_panel": {"chair": "string", "verdict": "string"}})
        self.assertEqual(report["review_panel"]["filled_by"], "nobody")
        self.assertEqual(values["review_panel"]["status"], "not_provided")

    def test_object_field_with_a_known_name_keeps_its_content_and_adds_the_named_children(self):
        values, report = self.fill({"result": {"translated_text": "string", "term_table": "array",
                                               "layout": "string"}})
        result = values["result"]
        self.assertEqual(result["translated_text"], "甲。")
        self.assertEqual(result["term_table"][0]["source"], "band gap")
        self.assertIsNone(result["layout"])
        self.assertEqual(report["result"]["filled_by"], "skill")
        self.assertEqual(report["result"]["missing"], ["result.layout"])
        # What the named members do not carry is added; what they carry is not written a second time.
        self.assertEqual(result["bilingual_paragraphs"][0]["id"], "P001")
        self.assertEqual(result["verification_summary"], "ok")
        self.assertNotIn("translation", result)
        self.assertNotIn("glossary", result)
        self.assertEqual(list(result)[:3], ["translated_text", "term_table", "layout"])

    def test_members_named_like_ours_take_the_shape_the_contract_gives_them(self):
        contract = {"answer": {"paragraphs": [{"para_id": "", "source_text": "", "target_text": ""}],
                               "glossary": [{"term": "", "translation": ""}], "summary": "string"}}
        values, report = self.fill(contract)
        answer = values["answer"]
        self.assertEqual(answer["paragraphs"][0]["target_text"], "甲。")
        self.assertEqual((answer["glossary"][0]["term"], answer["glossary"][0]["translation"]), ("band gap", "带隙"))
        self.assertNotIn("source", answer["glossary"][0])
        self.assertIsNone(answer["summary"])
        self.assertEqual(report["answer"]["missing"], ["answer.summary"])
        self.assertNotIn("bilingual_paragraphs", answer)
        self.assertNotIn("translation", answer)

    def test_fields_are_filled_by_meaning_of_their_names(self):
        values, report = self.fill(["translated_text", "aligned_pairs", "term_table", "self_check",
                                    "needs_human_review", "evidence", "revision_history", "run_status"])
        self.assertEqual(values["translated_text"], "甲。")
        self.assertEqual(values["aligned_pairs"][0]["id"], "P001")
        self.assertEqual(values["term_table"][0]["target"], "带隙")
        self.assertIn("metrics", values["self_check"])
        self.assertEqual(values["needs_human_review"], [])
        self.assertEqual(values["evidence"][0]["file"], "paper.pdf")
        self.assertEqual(values["revision_history"], [])
        self.assertEqual(values["run_status"]["state"], "success")
        self.assertTrue(all(item["filled_by"] == "skill" for item in report.values()))

    def test_chinese_field_names_and_descriptions(self):
        values, _ = self.fill({"译文": "string", "术语表": "array", "结果": "段落级双语对照 aligned pairs"})
        self.assertEqual(values["译文"], "甲。")
        self.assertEqual(values["术语表"][0]["source"], "band gap")
        self.assertEqual(values["结果"][0]["id"], "P001")

    def test_generic_result_not_hijacked_by_secondary_hints(self):
        for hint in ("译文与术语表、双语对照",
                     "the translation result with glossary and bilingual alignment",
                     "译文正文（需经术语与数字核验）",
                     "翻译结果，不确定之处须标注"):
            values, report = self.fill({"result": hint, "status": "string"})
            self.assertEqual(report["result"]["provider"], "main_result", hint)
            self.assertIn("bilingual_paragraphs", values["result"], hint)
            self.assertEqual(values["result"]["bilingual_paragraphs"][0]["translation"], "甲。", hint)

    def test_nested_status_state_wrappers_and_nested_case_id(self):
        values, _ = self.fill({"status": {"state": "success|partial|cannot_judge|refused", "reason": "string"}},
                              state="partial")
        self.assertEqual(values["status"]["state"], "partial")
        self.assertEqual(values["status"]["reason"], "r")
        # Wrapper contracts C13/C14/C16/C17
        for wrapped in (
            {"file": "/app/output/result.json", "schema": {"type": "object", "properties": {
                "translation": {"type": "string"}, "glossary": {"type": "array"}}}},
            {"result.json": {"translation": "string", "glossary": "array"}},
            {"example": {"translation": "...", "glossary": []}},
            {"required": ["translation", "glossary"], "optional": ["notes"]},
        ):
            names = [f["name"] for f in caselib.parse_contract(wrapped)]
            self.assertIn("translation", names, wrapped)
            self.assertIn("glossary", names, wrapped)
        opt = {f["name"]: f["required"] for f in caselib.parse_contract(
            {"required": ["translation"], "optional": ["notes"]})}
        self.assertEqual(opt, {"translation": True, "notes": False})
        # Nested case.id (C19)
        self.assertEqual(caselib.case_id({"case_id": None, "case": {"id": "T03-0007"}}, None)[0], "T03-0007")

    def test_value_takes_the_type_the_contract_asks_for(self):
        values, _ = self.fill({"translation": "array", "status": "string", "glossary": "object",
                               "bilingual": "string"})
        self.assertIsInstance(values["translation"], list)
        self.assertEqual(values["status"], "success")
        self.assertEqual(values["glossary"], {"band gap": "带隙"})
        self.assertTrue(values["bilingual"].startswith("# 双语对照"))

    def test_a_translation_field_of_type_object_holds_the_paragraphs_once(self):
        values, report = self.fill({"translation": "object"})
        self.assertEqual(values["translation"]["paragraphs"][0]["translation"], "甲。")
        self.assertNotIn("full_text", values["translation"])
        self.assertEqual(report["translation"]["carries"], ["pairs"])

    def test_the_bilingual_text_counts_as_the_paragraph_list(self):
        # A field that holds the bilingual text holds every paragraph with its source. The list of
        # paragraphs is then not written a second time under skill_output.
        _, report = self.fill({"bilingual": "string", "result": "string"})
        self.assertEqual(report["bilingual"]["carries"], ["pairs"])
        self.assertEqual(report["result"]["carries"], ["pairs"])

    def test_unknown_field_is_kept_and_reported(self):
        values, report = self.fill(["translation", "answer_summary"])
        self.assertEqual(values["answer_summary"]["status"], "not_provided")
        self.assertEqual(report["answer_summary"]["filled_by"], "nobody")

    def test_agent_supplied_field_wins(self):
        values, report = self.fill(["translation", "answer_summary"], {"answer_summary": "本文提出……"})
        self.assertEqual(values["answer_summary"], "本文提出……")
        self.assertEqual(report["answer_summary"]["filled_by"], "agent")


class CompactText(unittest.TestCase):
    """How result.json is written (D14): no indentation, and sentence numbers instead of sentence texts."""

    def test_sentence_map_pairs_numbers_of_source_and_target_sentences(self):
        beads = [{"src": [1], "tgt": [1]}, {"src": [2, 3], "tgt": [2]}, {"src": [4], "tgt": []},
                 {"src": [], "tgt": [3]}, {"src": [5], "tgt": [4, 5, 6]}]
        self.assertEqual(assemble.sentence_map(beads), "1=1 2-3=2 4=- -=3 5=4-6")
        self.assertEqual(assemble.sentence_map([]), "")

    def test_result_text_has_no_indentation_and_one_line_per_field_and_per_list_item(self):
        pairs = [{"id": "P%03d" % number, "source": "Source sentence number %d of the paper." % number,
                  "translation": "论文的第 %d 句译文。" % number, "basis": {"terms": ["a → 甲"]}} for number in range(1, 5)]
        value = {"case_id": "c1", "status": "success", "bilingual": pairs, "small": [1, 2, 3],
                 "result": {"paragraphs": pairs, "summary": "ok"}}
        text = assemble.result_text(value)
        self.assertEqual(json.loads(text), value)
        lines = text.splitlines()
        self.assertFalse([line for line in lines if line[:1] in (" ", "\t")])
        # No space after a comma or a colon between two values; the test texts hold neither.
        self.assertNotIn(", ", text)
        self.assertNotIn('": ', text)
        self.assertIn('"case_id":"c1",', lines)
        self.assertIn('"small":[1,2,3],', lines)
        # Each paragraph is one line, wherever its list sits, so that a line-based tool can find it.
        self.assertEqual(len([line for line in lines if line.startswith('{"id":"P')]), 8)
        self.assertTrue(text.endswith("}\n"))

    def test_result_text_of_values_that_are_not_objects(self):
        self.assertEqual(assemble.result_text({}), "{}\n")
        self.assertEqual(json.loads(assemble.result_text({"a": {"b": {"c": [{"d": "深层"}]}}})),
                         {"a": {"b": {"c": [{"d": "深层"}]}}})


class Status(unittest.TestCase):
    def decide(self, **kwargs):
        metrics = {"segments_in_scope": 10, "segments_translated": 10, "errors": 0, "warnings": 0}
        metrics.update(kwargs.pop("metrics", {}))
        context = {"metrics": metrics, "segments_total": 12, "limits": []}
        context.update(kwargs)
        return assemble.decide_status(context)

    def test_success(self):
        status = self.decide()
        self.assertEqual((status["state"], status["label"]), ("success", "成功"))

    def test_untranslated_paragraphs_make_it_partial(self):
        status = self.decide(metrics={"segments_translated": 7}, handover="未译段落：P008")
        self.assertEqual(status["state"], "partial")
        self.assertIn("7", status["reason"])
        self.assertIn("P008", status["handover"])

    def test_unresolved_errors_make_it_partial(self):
        self.assertEqual(self.decide(metrics={"errors": 2})["state"], "partial")

    def test_unreadable_material_makes_it_partial(self):
        status = self.decide(limits=[{"text": "第 3 页没有文字层", "blocking": True}])
        self.assertEqual(status["state"], "partial")
        self.assertEqual(status["limits"], ["第 3 页没有文字层"])

    def test_no_source_text_is_cannot_judge(self):
        status = self.decide(segments_total=0, no_text_reason="原文无法读取")
        self.assertEqual((status["state"], status["reason"]), ("cannot_judge", "原文无法读取"))


class NotesOnly(unittest.TestCase):
    """Files that hold notes and no paragraph: an acknowledged false alarm in a fix file, notes in notes.txt.

    Both agents of the trials on 2026-11-30 wrote such files. The fix file was then recorded as
    "rewrote the translation of" with an empty list, and the agents read the scripts to find out
    where a note may go.
    """

    @classmethod
    def setUpClass(cls):
        cls.input_dir, cls.work_dir, cls.output_dir = make_case("assemble-notes")

        def step(*args):
            return run_lt(list(args), cls.input_dir, cls.work_dir, cls.output_dir)

        step("prepare")
        segments = read_json(os.path.join(cls.work_dir, "segments.json"))["segments"]
        translations = translate_sample(segments)
        ids = list(translations)
        cls.acked, cls.noted = ids[1], ids[2]
        write(os.path.join(cls.work_dir, "tr", "batch_01.txt"), translation_file(translations))
        step("check")
        write(os.path.join(cls.work_dir, "tr", "fix_01.txt"), "@@ack %s: 该提示是误报，原译无误\n" % cls.acked)
        write(os.path.join(cls.work_dir, "tr", "notes.txt"), "@@uncertain %s: 此处有两种读法，按上下文取其一\n" % cls.noted)
        write(os.path.join(cls.work_dir, "extra_fields.json"),
              json.dumps({"answer_summary": "氧化石墨烯膜具有高水通量与高截留率。"}, ensure_ascii=False))
        cls.finalize = step("finalize")
        cls.result = read_json(os.path.join(cls.output_dir, "result.json"))

    def test_a_fix_file_with_only_a_note_is_recorded_as_a_note(self):
        revisions = [r for r in self.result["change_records"] if r["action"] == "revision"]
        self.assertEqual(len(revisions), 1)
        self.assertIn("fix_01.txt", revisions[0]["detail"])
        self.assertIn(self.acked, revisions[0]["detail"])
        self.assertNotIn("重写了", revisions[0]["detail"])
        self.assertIsInstance(revisions[0]["elapsed_s"], int)

    def test_a_notes_file_reaches_the_uncertainty_list(self):
        self.assertEqual(self.finalize[0], 0, self.finalize[1])
        self.assertTrue(any(u["type"] == "translator" and u["id"] == self.noted and "两种读法" in u["text"]
                            for u in self.result["uncertainty"]))
        self.assertEqual(self.result["status"], "success")

    def test_finalize_says_where_notes_go_and_that_the_result_needs_no_second_look(self):
        text = self.finalize[1]
        self.assertIn("不必再读取", text)
        self.assertIn("notes.txt", text)
        self.assertIn("@@uncertain", text)


class FullRun(unittest.TestCase):
    """prepare, next, translate, check and finalize on a Markdown case, driven the way an agent drives it."""

    @classmethod
    def setUpClass(cls):
        cls.input_dir, cls.work_dir, cls.output_dir = make_case("assemble-run")
        cls.log = []

        def step(*args):
            code, text = run_lt(list(args), cls.input_dir, cls.work_dir, cls.output_dir)
            cls.log.append((args, code, text))
            return code, text

        cls.step = staticmethod(step)
        cls.prepare = step("prepare")
        cls.after_prepare = read_json(os.path.join(cls.output_dir, "result.json"))
        segments = read_json(os.path.join(cls.work_dir, "segments.json"))["segments"]
        cls.segments = segments
        # The agent decides the glossary: it keeps the case entries and adds one term of its own.
        write(os.path.join(cls.work_dir, "glossary.txt"),
              "graphene oxide => 氧化石墨烯 | avoid: 石墨烯氧化物\nreverse osmosis => 反渗透\nwater flux => 水通量\n")
        cls.first_next = step("next")
        translations = translate_sample(segments)
        ids = list(translations)
        half = dict((sid, translations[sid]) for sid in ids[:4])
        write(os.path.join(cls.work_dir, "tr", "batch_01.txt"), translation_file(half))
        cls.second_next = step("next")
        cls.after_half = read_json(os.path.join(cls.output_dir, "result.json"))
        rest = dict((sid, translations[sid]) for sid in ids[4:])
        # One defect on purpose: a number is changed. The check must find it.
        target = next(sid for sid in rest if "3.5 kWh" in rest[sid])
        rest[target] = rest[target].replace("3.5 kWh", "5.3 kWh")
        cls.bad_id = target
        write(os.path.join(cls.work_dir, "tr", "batch_02.txt"), translation_file(rest))
        cls.check_one = step("check")
        write(os.path.join(cls.work_dir, "tr", "fix_01.txt"),
              translation_file({target: translations[target]}) + "@@uncertain %s: “kWh per cubic metre”按原文单位直译\n"
              % target)
        write(os.path.join(cls.work_dir, "extra_fields.json"),
              json.dumps({"answer_summary": "氧化石墨烯膜在 5 bar 下截留 97.3% 的 NaCl（依据 P003）。"},
                         ensure_ascii=False))
        cls.check_two = step("check")
        cls.finalize = step("finalize")
        cls.result = read_json(os.path.join(cls.output_dir, "result.json"))
        with open(os.path.join(cls.output_dir, "result.json"), encoding="utf-8") as handle:
            cls.raw = handle.read()

    def test_every_command_succeeds(self):
        for args, code, text in self.log:
            self.assertEqual(code, 0, "%s failed:\n%s" % (args, text))

    def test_partial_result_exists_right_after_prepare(self):
        result = self.after_prepare
        self.assertEqual(result["case_id"], "unit-case-01")
        for field in helpers.SAMPLE_CASE["output_contract"]:
            self.assertIn(field, result)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["verification"]["metrics"]["segments_translated"], 0)

    def test_briefing_tells_which_contract_fields_need_the_agent(self):
        text = self.prepare[1]
        self.assertIn("answer_summary", text)
        self.assertIn("extra_fields.json", text)
        self.assertIn("案例术语表 2 条", text)

    def test_next_locks_the_glossary_and_prints_a_batch(self):
        text = self.first_next[1]
        self.assertIn("术语表已锁定 3 条（案例 2", text)
        self.assertIn("@@ P001", text)
        self.assertIn("graphene oxide → 氧化石墨烯", text)
        self.assertIn("batch_01.txt", text)

    def test_result_is_valid_and_partial_in_the_middle_of_the_run(self):
        result = self.after_half
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["verification"]["metrics"]["segments_translated"], 4)
        self.assertIn("未译段落", result["status_detail"]["handover"])
        states = [p["state"] for p in result["bilingual_alignment"]]
        self.assertIn("untranslated", states)
        self.assertIn("【未译", result["translation"])

    def test_remaining_paragraphs_go_to_a_new_file(self):
        self.assertIn("batch_01_part2.txt", self.second_next[1])

    def test_check_finds_the_changed_number(self):
        text = self.check_one[1]
        self.assertIn(self.bad_id + ":", text)
        self.assertIn("3.5", text)
        self.assertIn("fix_01.txt", text)

    def test_second_check_is_clean_and_points_to_finalize(self):
        text = self.check_two[1]
        self.assertIn("未解决错误 0", text)
        self.assertIn("finalize", text)

    def test_final_result_has_case_id_every_contract_field_and_honesty_fields(self):
        result = self.result
        self.assertEqual(list(result)[0], "case_id")
        for field in helpers.SAMPLE_CASE["output_contract"]:
            self.assertIn(field, result)
            self.assertNotEqual(result[field], {"status": "not_provided"})
        for field in HONESTY_FIELDS:
            self.assertIn(field, result)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["status_detail"]["state"], "success")
        self.assertEqual(result["answer_summary"][:6], "氧化石墨烯膜")

    def test_pairs_point_back_to_the_source(self):
        pairs = {p["id"]: p for p in self.result["bilingual_alignment"]}
        abstract = next(p for p in pairs.values() if p["source"].startswith("Graphene oxide (GO)"))
        self.assertEqual(abstract["state"], "translated")
        self.assertIn("§", abstract["location"])
        # Sentences are named by their numbers within the paragraph: three of the source, three of the target.
        self.assertEqual(abstract["sentences"], {"source": 3, "target": 3, "map": "1=1 2=2 3=3",
                                                 "confidence": abstract["sentences"]["confidence"]})
        self.assertIn(abstract["sentences"]["confidence"], ("high", "medium"))
        self.assertEqual(abstract["basis"]["terms"][0], "graphene oxide → 氧化石墨烯")
        kept, total = abstract["basis"]["protected"].split(":")[0].split("/")
        self.assertEqual(kept, total)
        self.assertGreaterEqual(int(total), 4)
        self.assertIn("97.3%", abstract["basis"]["protected"])
        formula = next(p for p in pairs.values() if p["kind"] == "formula")
        self.assertEqual(formula["state"], "kept_as_source")
        self.assertEqual(formula["translation"], formula["source"])

    def test_result_file_has_no_indentation_and_one_line_per_paragraph(self):
        lines = self.raw.splitlines()
        self.assertFalse([line for line in lines if line[:1] in (" ", "\t")])
        # The record of a paragraph: it starts with the ID and holds the source text.
        self.assertEqual(len([line for line in lines if line.startswith('{"id":"P') and '"source":"' in line]),
                         len(self.result["bilingual_alignment"]))
        self.assertTrue(any(line.startswith('"case_id":"unit-case-01"') for line in lines))

    def test_no_sentence_of_the_source_is_written_twice(self):
        # Before D14 every source sentence stood in the paragraph and again in its sentence list.
        for sentence in ("Graphene oxide (GO) membranes reject 97.3% of NaCl at 5 bar [1, 2].",
                         "Water scarcity affects more than 2 billion people [3]."):
            self.assertEqual(self.raw.count(sentence), 1, sentence)

    def test_glossary_reports_origin_and_consistency(self):
        glossary = {g["source"]: g for g in self.result["glossary"]}
        self.assertEqual(glossary["graphene oxide"]["origin"], "case")
        self.assertEqual(glossary["water flux"]["origin"], "agent")
        self.assertEqual(glossary["graphene oxide"]["paragraphs"], glossary["graphene oxide"]["paragraphs_consistent"])
        self.assertGreaterEqual(glossary["graphene oxide"]["paragraphs"], 3)

    def test_metrics_uncertainty_and_change_records(self):
        metrics = self.result["verification"]["metrics"]
        self.assertEqual(metrics["coverage_rate"], 1.0)
        self.assertEqual(metrics["term_consistency_rate"], 1.0)
        self.assertEqual(metrics["protected_rate"], 1.0)
        self.assertEqual(metrics["errors"], 0)
        self.assertTrue(any(u["type"] == "translator" and u["id"] == self.bad_id
                            for u in self.result["uncertainty"]))
        actions = [c["action"] for c in self.result["change_records"]]
        for action in ("prepare", "glossary_lock", "check", "revision", "finalize"):
            self.assertIn(action, actions)
        self.assertEqual(self.result["sources"][0]["file"], "paper.md")
        self.assertEqual(len(self.result["sources"][0]["sha256"]), 64)

    def test_output_folder_holds_the_result_alone(self):
        self.assertEqual(os.listdir(self.output_dir), ["result.json"])
        self.assertEqual(self.result["skill_output"]["files"], [self.output_dir.replace("\\", "/") + "/result.json"])

    def test_reports_for_a_reader_are_written_to_the_work_folder(self):
        folder = os.path.join(self.work_dir, "reports")
        self.assertEqual(sorted(os.listdir(folder)),
                         ["bilingual.md", "glossary.tsv", "sentence_alignment.tsv", "verification_report.md"])
        for name in os.listdir(folder):
            self.assertGreater(os.path.getsize(os.path.join(folder, name)), 50, name)
        with open(os.path.join(folder, "bilingual.md"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("**原文** Graphene oxide (GO)", text)
        self.assertIn("**译文** 氧化石墨烯", text)
        self.assertIn("术语：graphene oxide → 氧化石墨烯", text)
        self.assertIn("保留项 ", text)
        # The table of sentences is where the sentence texts are: one row for each aligned unit.
        with open(os.path.join(folder, "sentence_alignment.tsv"), encoding="utf-8") as handle:
            rows = [line.split("\t") for line in handle.read().splitlines()]
        self.assertEqual(rows[0], ["id", "source_sentences", "target_sentences", "confidence", "source_text",
                                   "target_text"])
        first = next(row for row in rows if row[4].startswith("Graphene oxide (GO) membranes reject"))
        self.assertEqual((first[1], first[2]), ("1", "1"))
        self.assertTrue(first[5].startswith("氧化石墨烯"))
        reports = self.result["skill_output"]["reports"]
        self.assertEqual(sorted(os.path.basename(path) for path in reports), sorted(os.listdir(folder)))
        self.assertIn("reports", self.finalize[1])
        self.assertIn("bilingual.md", self.finalize[1])


class GenericContract(unittest.TestCase):
    """A contract that names only what the guide lists: the main result, evidence, status and uncertainty."""

    CONTRACT = ["case_id", "result", "evidence", "status", "sources", "uncertainty", "change_records",
                "reviewer_note"]

    @classmethod
    def setUpClass(cls):
        case = {"case_id": "generic-01", "materials": {"paper": "paper.md"}, "output_contract": cls.CONTRACT}
        cls.input_dir, cls.work_dir, cls.output_dir = make_case("assemble-generic", case=case)
        dirs = (cls.input_dir, cls.work_dir, cls.output_dir)
        cls.prepare = run_lt(["prepare"], *dirs)
        cls.after_prepare = read_json(os.path.join(cls.output_dir, "result.json"))
        segments = read_json(os.path.join(cls.work_dir, "segments.json"))["segments"]
        write(os.path.join(cls.work_dir, "glossary.txt"), "graphene oxide => 氧化石墨烯\nreverse osmosis => 反渗透\n")
        run_lt(["next"], *dirs)
        write(os.path.join(cls.work_dir, "tr", "batch_01.txt"), translation_file(translate_sample(segments)))
        run_lt(["check"], *dirs)
        write(os.path.join(cls.work_dir, "extra_fields.json"), json.dumps(
            {"reviewer_note": "术语与数字已逐段核对。", "task_answer": "膜的截留率为 97.3%（依据 P003）。",
             "case_id": "someone-else", "skill_output": "overwritten"}, ensure_ascii=False))
        cls.finalize = run_lt(["finalize"], *dirs)
        cls.result = read_json(os.path.join(cls.output_dir, "result.json"))
        with open(os.path.join(cls.output_dir, "result.json"), encoding="utf-8") as handle:
            cls.raw = handle.read()

    def test_every_contract_field_is_there_from_the_first_command_on(self):
        self.assertEqual(self.prepare[0], 0, self.prepare[1])
        for field in self.CONTRACT:
            self.assertIn(field, self.after_prepare)
            self.assertIn(field, self.result)
        self.assertIn("result → 脚本自动填充（main_result）", self.prepare[1].replace("  ", " "))
        self.assertIn("\"reviewer_note\"", self.prepare[1])

    def test_main_result_holds_the_pairs_and_the_glossary(self):
        main = self.result["result"]
        states = {pair["state"] for pair in main["bilingual_paragraphs"]}
        self.assertEqual(states, {"translated", "kept_as_source"})
        self.assertEqual(main["glossary"][0]["target"], "氧化石墨烯")
        self.assertIn("段落覆盖", main["verification_summary"])
        self.assertIsInstance(self.result["skill_output"]["paragraphs"], str)

    def test_each_text_is_written_once(self):
        # The main result is the list of paragraphs. The translation is not repeated as one text beside it,
        # and neither the evidence nor a sentence list quotes the source a second time.
        self.assertNotIn("translation", self.result["result"])
        abstract = next(pair for pair in self.result["result"]["bilingual_paragraphs"]
                        if pair["source"].startswith("Graphene oxide (GO)"))
        for text in (abstract["translation"], "Graphene oxide (GO) membranes reject 97.3% of NaCl at 5 bar [1, 2].",
                     "Graphene oxide (GO) membranes reject"):
            self.assertEqual(self.raw.count(json.dumps(text, ensure_ascii=False)[1:-1]), 1, text)

    def test_evidence_points_each_paragraph_back_to_the_source(self):
        evidence = self.result["evidence"]
        pairs = self.result["result"]["bilingual_paragraphs"]
        self.assertEqual([item["id"] for item in evidence], [pair["id"] for pair in pairs])
        abstract_id = next(pair["id"] for pair in pairs if pair["source"].startswith("Graphene oxide (GO)"))
        abstract = next(item for item in evidence if item["id"] == abstract_id)
        self.assertEqual((abstract["file"], abstract["kind"], abstract["state"]), ("paper.md", "paragraph", "translated"))
        self.assertIn("§", abstract["location"])
        self.assertEqual(sorted(abstract), ["file", "id", "kind", "location", "page", "state"])

    def test_status_sources_uncertainty_and_change_records(self):
        self.assertEqual(self.result["status"]["state"], "success")
        self.assertEqual(self.result["sources"][0]["file"], "paper.md")
        self.assertIsInstance(self.result["uncertainty"], list)
        self.assertIn("finalize", [record["action"] for record in self.result["change_records"]])

    def test_agent_fields_inside_and_outside_the_contract(self):
        self.assertEqual(self.finalize[0], 0, self.finalize[1])
        self.assertEqual(self.result["reviewer_note"], "术语与数字已逐段核对。")
        self.assertEqual(self.result["task_answer"], "膜的截留率为 97.3%（依据 P003）。")
        added = self.result["skill_output"]["contract"]["added_by_agent"]
        self.assertEqual(added, ["task_answer"])

    def test_agent_fields_cannot_replace_the_case_id_or_the_skill_record(self):
        self.assertEqual(self.result["case_id"], "generic-01")
        self.assertIsInstance(self.result["skill_output"], dict)
        self.assertIn("case_id", self.finalize[1])


class WarningsInCheck(unittest.TestCase):
    """The first check lists the warnings so that the translator can act on them. Later rounds do not repeat them."""

    @classmethod
    def setUpClass(cls):
        cls.input_dir, cls.work_dir, cls.output_dir = make_case("assemble-warn")
        dirs = (cls.input_dir, cls.work_dir, cls.output_dir)
        run_lt(["prepare"], *dirs)
        segments = read_json(os.path.join(cls.work_dir, "segments.json"))["segments"]
        write(os.path.join(cls.work_dir, "glossary.txt"), "graphene oxide => 氧化石墨烯\nreverse osmosis => 反渗透\n")
        run_lt(["next"], *dirs)
        translations = translate_sample(segments)
        cls.bad_id = next(sid for sid, text in translations.items() if "不稳定，除非经过交联" in text)
        good = translations[cls.bad_id]
        # The polarity is reversed and the condition is lost. No number or term changes, so no error is raised.
        translations[cls.bad_id] = good.replace("不稳定，除非经过交联", "稳定，并经过交联")
        write(os.path.join(cls.work_dir, "tr", "batch_01.txt"), translation_file(translations))
        write(os.path.join(cls.work_dir, "extra_fields.json"),
              json.dumps({"answer_summary": "氧化石墨烯膜具有高水通量与高截留率。"}, ensure_ascii=False))
        cls.first = run_lt(["check"], *dirs)
        cls.first_result = read_json(os.path.join(cls.output_dir, "result.json"))
        write(os.path.join(cls.work_dir, "tr", "fix_01.txt"), translation_file({cls.bad_id: good}))
        cls.second = run_lt(["check"], *dirs)

    def test_first_round_names_the_paragraph_and_the_lost_cues(self):
        code, text = self.first
        self.assertEqual(code, 0, text)
        self.assertIn("未解决错误 0", text)
        self.assertIn("待人工确认的提示（1 段）", text)
        self.assertIn(self.bad_id + ": 原文的否定表达在译文中没有找到常见的对应说法 [not]", text)
        self.assertIn("[unless]", text)
        self.assertIn("fix_01.txt", text)
        self.assertIn("finalize", text)

    def test_warnings_do_not_block_success_and_stay_in_the_review_list(self):
        self.assertEqual(self.first_result["status"], "success")
        review = self.first_result["verification"]["needs_human_review"]
        self.assertEqual(sorted((item["id"], item["kind"]) for item in review),
                         [(self.bad_id, "logic"), (self.bad_id, "logic")])
        self.assertNotIn("cue", review[0])

    def test_corrected_paragraph_clears_the_warning_and_the_list_is_not_repeated(self):
        code, text = self.second
        self.assertEqual(code, 0, text)
        self.assertIn("待人工确认 0", text)
        self.assertNotIn("待人工确认的提示", text)
        self.assertIn("finalize", text)


class ScopeAndRecovery(unittest.TestCase):
    def test_scope_by_section_limits_the_result_to_that_range(self):
        input_dir, work_dir, output_dir = make_case("assemble-scope")
        self.assertEqual(run_lt(["prepare"], input_dir, work_dir, output_dir)[0], 0)
        code, text = run_lt(["scope", "--sections", "Abstract"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        self.assertIn("共 2 段", text)
        result = read_json(os.path.join(output_dir, "result.json"))
        ids = [p["id"] for p in result["bilingual_alignment"]]
        self.assertEqual(ids, ["P002", "P003"])
        task = result["skill_output"]["task"]
        self.assertEqual((task["paragraphs_before_scope"], task["paragraphs_in_result"]), (1, 2))

    def test_scope_by_section_takes_the_title_by_name(self):
        # A task that asks for "the title and the abstract". The agent of the trial on 2026-11-30 needed
        # a second scope call with --include to add the title.
        for word in ("Title", "标题"):
            input_dir, work_dir, output_dir = make_case("assemble-scope-title")
            run_lt(["prepare"], input_dir, work_dir, output_dir)
            code, text = run_lt(["scope", "--sections", word + ";Abstract"], input_dir, work_dir, output_dir)
            self.assertEqual(code, 0, text)
            self.assertIn("共 3 段", text)
            self.assertIn("首段 P001", text)
            ids = read_json(os.path.join(work_dir, "state.json"))["scope"]["ids"]
            self.assertEqual(ids, ["P001", "P002", "P003"], word)

    def test_scope_by_ids_and_kinds(self):
        input_dir, work_dir, output_dir = make_case("assemble-scope-ids")
        run_lt(["prepare"], input_dir, work_dir, output_dir)
        code, text = run_lt(["scope", "--ids", "P001-P003", "--add-kinds", "reference"], input_dir, work_dir,
                            output_dir)
        self.assertEqual(code, 0, text)
        self.assertIn("共 3 段", text)
        segments = read_json(os.path.join(work_dir, "segments.json"))["segments"]
        self.assertTrue(all(s["translate"] for s in segments if s["kind"] == "reference"))

    def test_scope_numeric_section_does_not_match_lettered_appendix(self):
        md = ("# Title\n\n## Abstract\n\nAbstract body text.\n\n"
              "## 1. Introduction\n\nIntro paragraph.\n\n"
              "## 2. Method\n\nMethod paragraph.\n\n"
              "## References\n\n[1] A. Author, J. Test 1, 2 (2020).\n\n"
              "## A. Appendix\n\nAppendix intro.\n\n"
              "### A.1 Prompts\n\nPrompt text.\n")
        input_dir, work_dir, output_dir = make_case("assemble-scope-appendix", markdown=md)
        self.assertEqual(run_lt(["prepare"], input_dir, work_dir, output_dir)[0], 0)
        code, text = run_lt(["scope", "--sections", "Abstract;1"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        ids = read_json(os.path.join(work_dir, "state.json"))["scope"]["ids"]
        segs = {s["id"]: s for s in read_json(os.path.join(work_dir, "segments.json"))["segments"]}
        texts = [segs[sid]["text"] for sid in ids]
        self.assertIn("Intro paragraph.", texts)
        self.assertNotIn("Prompt text.", texts)
        self.assertNotIn("A.1 Prompts", texts)
        code2, text2 = run_lt(["scope", "--sections", "A"], input_dir, work_dir, output_dir)
        self.assertEqual(code2, 0, text2)
        ids2 = read_json(os.path.join(work_dir, "state.json"))["scope"]["ids"]
        texts2 = [segs[sid]["text"] for sid in ids2]
        self.assertIn("Appendix intro.", texts2)
        self.assertIn("Prompt text.", texts2)
        code3, text3 = run_lt(["scope", "--sections", "A.1"], input_dir, work_dir, output_dir)
        self.assertEqual(code3, 0, text3)
        ids3 = read_json(os.path.join(work_dir, "state.json"))["scope"]["ids"]
        texts3 = [segs[sid]["text"] for sid in ids3]
        self.assertEqual(texts3, ["A.1 Prompts", "Prompt text."])

    def test_finalize_without_any_translation_is_an_honest_partial(self):
        input_dir, work_dir, output_dir = make_case("assemble-nothing")
        run_lt(["prepare"], input_dir, work_dir, output_dir)
        # Early partial result.json after prepare already carries the loaded case glossary.
        early = read_json(os.path.join(output_dir, "result.json"))
        self.assertTrue(any(g["source"] == "graphene oxide" for g in early["glossary"]))
        code, text = run_lt(["finalize"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        result = read_json(os.path.join(output_dir, "result.json"))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["verification"]["metrics"]["coverage_rate"], 0.0)
        self.assertIn("lt.py", result["status_detail"]["handover"])
        # Verification report shows (glossary) instead of (?) for the glossary source.
        with open(os.path.join(work_dir, "reports", "verification_report.md"), encoding="utf-8") as handle:
            vrep = handle.read()
        self.assertNotIn("(?)", vrep)

    def test_finalize_refuse_clears_coverage_errors_and_handover(self):
        input_dir, work_dir, output_dir = make_case("assemble-refuse")
        run_lt(["prepare"], input_dir, work_dir, output_dir)
        code, text = run_lt(["finalize", "--refuse", "超出授权范围"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        result = read_json(os.path.join(output_dir, "result.json"))
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["status_detail"]["handover"], "")
        self.assertEqual(result["verification"]["errors"], [])
        self.assertFalse(any(u.get("type") == "unresolved_check" for u in result["uncertainty"]))

    def test_commands_before_prepare_say_what_to_do(self):
        base = helpers.scratch("assemble-noprep")
        code, text = run_lt(["next"], base, os.path.join(base, "work"), os.path.join(base, "output"))
        self.assertEqual(code, 2)
        self.assertIn("prepare", text)

    def test_broken_extra_fields_file_is_reported_not_fatal(self):
        input_dir, work_dir, output_dir = make_case("assemble-extra")
        run_lt(["prepare"], input_dir, work_dir, output_dir)
        write(os.path.join(work_dir, "extra_fields.json"), "{not json")
        code, text = run_lt(["finalize"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        self.assertIn("extra_fields.json", text)
        self.assertIn("answer_summary", read_json(os.path.join(output_dir, "result.json")))


class UnrecognisedContract(unittest.TestCase):
    def test_the_field_list_is_found_under_contract_or_schema(self):
        fields = [{"name": "translation"}]
        self.assertEqual(caselib.find_contract({"case_id": "x", "contract": fields})[0], fields)
        self.assertEqual(caselib.find_contract({"schema": {"properties": {"translation": {"type": "string"}}}})[0]
                         ["properties"]["translation"]["type"], "string")
        self.assertIsNone(caselib.find_contract({"case_id": "x", "notes": "no fields"})[0])

    def test_without_a_field_list_the_result_still_carries_the_translation(self):
        segment = {"id": "P001", "kind": "paragraph", "text": "The gap is 0.13 eV.", "page": 1,
                   "translate": True, "sentences": ["The gap is 0.13 eV."]}
        context = {
            "segments": [segment], "translations": {"P001": "能隙为 0.13 eV。"}, "notes": {},
            "scope": None, "target_lang": "zh", "source_lang": "en", "glossary": [],
            "report": {"results": [{"id": "P001", "state": "ok", "translation": "能隙为 0.13 eV。",
                                    "issues": [], "terms": [],
                                    "protected": {"by_kind": {}, "kept": 1, "total": 1}}],
                       "metrics": {"segments_translated": 1, "segments_in_scope": 1, "coverage_rate": 1.0},
                       "unknown_ids": []},
            "sources": [{"file": "paper.md"}], "case_id": "no-contract", "contract_fields": [],
            "change_records": [],
        }
        result, _, _ = assemble.build_result(context)
        self.assertIn("能隙为 0.13 eV。", result["translation"])
        self.assertEqual(result["paragraph_pairs"][0]["translation"], "能隙为 0.13 eV。")
        self.assertIn("glossary", result)
        self.assertIn("verification", result)
        self.assertEqual(result["source_locations"][0]["id"], "P001")
        self.assertEqual(result["skill_output"]["paragraphs"], "see paragraph_pairs")

    def test_prepare_says_the_default_names_when_no_field_list_is_recognised(self):
        input_dir, work_dir, output_dir = make_case("assemble-nocontract")
        case_path = os.path.join(input_dir, "case.json")
        case = read_json(case_path)
        case.pop("output_contract", None)
        write(case_path, json.dumps(case, ensure_ascii=False))
        code, text = run_lt(["prepare"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        self.assertIn("paragraph_pairs", text)
        self.assertIn("章节目录", text)
        result = read_json(os.path.join(output_dir, "result.json"))
        self.assertIn("translation", result)
        self.assertIn("paragraph_pairs", result)
        self.assertIn("source_locations", result)
        code2, text2 = run_lt(["finalize"], input_dir, work_dir, output_dir)
        self.assertEqual(code2, 0, text2)
        self.assertIn("result.json 顶层键", text2)
        self.assertNotIn("不要再翻译新批次", text2)

    def test_check_inlines_error_snippets_and_finalize_suppresses_stop_alarm(self):
        input_dir, work_dir, output_dir = make_case("assemble-t31-inline")
        code, text = run_lt(["prepare"], input_dir, work_dir, output_dir)
        self.assertEqual(code, 0, text)
        segs = read_json(os.path.join(work_dir, "segments.json"))["segments"]
        trs = helpers.translate_sample(segs)
        # Corrupt one number in one paragraph so check has exactly 1 error paragraph.
        target_id = next(s["id"] for s in segs if "97.3%" in s["text"])
        trs[target_id] = trs[target_id].replace("97.3%", "88.8%")
        write(os.path.join(work_dir, "tr", "batch_01.txt"), translation_file(trs))
        code_c, text_c = run_lt(["check"], input_dir, work_dir, output_dir)
        self.assertEqual(code_c, 0, text_c)
        self.assertIn("[%s 原文]" % target_id, text_c)
        self.assertIn("[%s 现译]" % target_id, text_c)
        # Simulate over-hard-budget state and ensure finalize does NOT print stop-alarm.
        state_path = os.path.join(work_dir, "state.json")
        state = read_json(state_path)
        state["calls"] = 30
        write(state_path, json.dumps(state, ensure_ascii=False))
        code_f, text_f = run_lt(["finalize"], input_dir, work_dir, output_dir)
        self.assertEqual(code_f, 0, text_f)
        self.assertNotIn("⛔", text_f)
        self.assertNotIn("不要再翻译新批次", text_f)
        code_n, text_n = run_lt(["next"], input_dir, work_dir, output_dir)
        # Re-running next on a completed run still exits 0; test batch_block hint on fresh run.
        self.assertEqual(code_n, 0, text_n)
        i2, w2, o2 = make_case("assemble-t32-hint")
        self.assertEqual(run_lt(["prepare"], i2, w2, o2)[0], 0)
        cn2, tn2 = run_lt(["next"], i2, w2, o2)
        self.assertEqual(cn2, 0, tn2)
        self.assertIn("剩余段会自动排入新文件", tn2)

    def test_v130_unfilled_required_contract_downgrades_status_and_extra_fields_recovers(self):
        i, w, o = make_case("assemble-v130-unfilled")
        self.assertEqual(run_lt(["prepare"], i, w, o)[0], 0)
        segs = read_json(os.path.join(w, "segments.json"))["segments"]
        trs = helpers.translate_sample(segs)
        write(os.path.join(w, "tr", "batch_01.txt"), translation_file(trs))
        # Finalize without extra_fields.json (answer_summary is unfilled): MUST stay partial!
        code, text = run_lt(["finalize"], i, w, o)
        self.assertEqual(code, 0, text)
        res = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["status_detail"]["state"], "partial")
        self.assertIn("answer_summary", res["status_detail"]["reason"])
        self.assertTrue(any(u["type"] == "unfilled_contract" for u in res["uncertainty"]))
        # Every translated paragraph carries a non-empty basis (even plain headings with no terms/numbers).
        for pair in res["bilingual_alignment"]:
            if pair["state"] == "translated":
                self.assertTrue(pair.get("basis"), pair["id"])
        # Once extra_fields.json supplies answer_summary, finalize recovers to success!
        write(os.path.join(w, "extra_fields.json"), json.dumps({"answer_summary": "主结论。"}, ensure_ascii=False))
        code2, text2 = run_lt(["finalize"], i, w, o)
        self.assertEqual(code2, 0, text2)
        res2 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res2["status"], "success")
        self.assertFalse(any(u["type"] == "unfilled_contract" for u in res2["uncertainty"]))

    def test_v130_scope_refreshes_unedited_glossary_and_preserves_edited(self):
        md = ("# Title\n\n## 1. Methods\n\nQuantum tunneling and quantum tunneling drive spin coherence.\n\n"
              "## 2. Results\n\nSolar flux and solar flux vary with photonic crystal and photonic crystal.\n")
        i, w, o = make_case("assemble-v130-scope-gloss", markdown=md, glossary="")
        self.assertEqual(run_lt(["prepare"], i, w, o)[0], 0)
        with open(os.path.join(w, "glossary.txt"), encoding="utf-8") as handle:
            g_before = handle.read()
        self.assertIn("photonic crystal", g_before.lower())
        code, text = run_lt(["scope", "--sections", "1"], i, w, o)
        self.assertEqual(code, 0, text)
        self.assertIn("重新筛选术语候选", text)
        with open(os.path.join(w, "glossary.txt"), encoding="utf-8") as handle:
            g_after = handle.read()
        self.assertIn("quantum tunneling", g_after.lower())
        self.assertNotIn("photonic crystal", g_after.lower())
        # Once agent edits glossary.txt, subsequent scope must NOT overwrite it.
        write(os.path.join(w, "glossary.txt"), "quantum tunneling => 量子隧穿\n")
        code2, text2 = run_lt(["scope", "--sections", "2"], i, w, o)
        self.assertEqual(code2, 0, text2)
        self.assertNotIn("重新筛选术语候选", text2)
        with open(os.path.join(w, "glossary.txt"), encoding="utf-8") as handle:
            self.assertIn("量子隧穿", handle.read())

    def test_v130_draft_detection_label_conflict_and_page_hint(self):
        case = dict(helpers.SAMPLE_CASE)
        case["source_language"] = "zh"
        case["page_range"] = [2, 4]
        case["materials"] = {}
        i, w, o = make_case("assemble-v130-conflict", case=case)
        # Add a larger existing draft translation file; prepare must still select paper.md as primary!
        write(os.path.join(i, "draft_zh.md"), "这是一份很长的已有中文译稿。\n" * 60)
        code, text = run_lt(["prepare"], i, w, o)
        self.assertEqual(code, 0, text)
        self.assertIn("原文：paper.md", text)
        self.assertIn("疑似已有译稿：draft_zh.md", text)
        self.assertIn("材料冲突", text)
        self.assertIn("scope --pages 2-4", text)
        res = read_json(os.path.join(o, "result.json"))
        self.assertTrue(any(u["type"] == "material_conflict" for u in res["uncertainty"]))

    def test_v140_note_no_hijack_uncertainty_merge_inline_list_and_quote_hint(self):
        # C8: custom *_note whose hint mentions 'translated' MUST NOT be hijacked by translation provider
        self.assertIsNone(assemble.provider_for(
            "conflict_and_scope_note",
            "string: summarize metadata mismatch and confirm the physical page range translated"))
        # C2: inline paragraph array + CJK inline string in case.json
        case_arr = {
            "case_id": "v140-inline-arr",
            "paragraphs": [
                "Catalytic Membrane Review",
                "First paragraph studies 12 samples at 300 K under nitrogen.",
                "Second paragraph measures 95.4% selectivity across 5 cycles.",
            ],
        }
        empty_dir = os.path.join(os.path.dirname(helpers.__file__), "_nonexistent_v140_dir")
        mat_arr = caselib.discover_materials(empty_dir, case_arr)
        self.assertTrue(mat_arr["primary"] and mat_arr["primary"]["inline"])
        for para in case_arr["paragraphs"]:
            self.assertIn(para, mat_arr["primary"]["text"])

        zh_body = "本研究提出一种基于互信息最大化的免训练间接提示注入防御方法，无需额外大语言模型调用，在多项基准上保持高任务效用。" * 3
        mat_zh = caselib.discover_materials(empty_dir, {"case_id": "v140-zh", "excerpt": zh_body})
        self.assertTrue(mat_zh["primary"] and mat_zh["primary"]["inline"])

        # C8 + C9 + C11 end-to-end: conflict_and_scope_note stays partial with copy-ready template;
        # extra_fields['uncertainty'] merges instead of wiping pipeline material_conflict; quote hint keeps excerpt.
        case = dict(helpers.SAMPLE_CASE)
        case["source_language"] = "zh"
        case["output_contract"] = {
            "bilingual_alignment": "array",
            "evidence": "array of verbatim source quotes with page numbers",
            "uncertainty": "array",
            "status": "string",
            "conflict_and_scope_note": "string: confirm physical pages translated and any metadata conflict",
        }
        i, w, o = make_case("assemble-v140-c8c9c11", case=case)
        self.assertEqual(run_lt(["prepare"], i, w, o)[0], 0)
        segs = read_json(os.path.join(w, "segments.json"))["segments"]
        write(os.path.join(w, "tr", "batch_01.txt"), translation_file(helpers.translate_sample(segs)))
        rc1, txt1 = run_lt(["finalize"], i, w, o)
        self.assertEqual(rc1, 0, txt1)
        self.assertIn("extra_fields.json", txt1)
        self.assertIn('{"conflict_and_scope_note":', txt1)
        res1 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res1["status"], "partial")
        self.assertTrue(res1["evidence"] and res1["evidence"][0].get("excerpt"))
        write(os.path.join(w, "extra_fields.json"), json.dumps({
            "conflict_and_scope_note": "case.json 标为 zh，实为英文论文。",
            "uncertainty": ["agent added note on domain mismatch"],
        }, ensure_ascii=False))
        rc2, txt2 = run_lt(["finalize"], i, w, o)
        self.assertEqual(rc2, 0, txt2)
        res2 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res2["status"], "success")
        self.assertTrue(any(isinstance(u, dict) and u.get("type") == "material_conflict" for u in res2["uncertainty"]))
        self.assertTrue(any(isinstance(u, dict) and "agent added note" in u.get("text", "") for u in res2["uncertainty"]))

    def test_v150_qa_contract_anti_hijack_tables_provider_and_external_glossary_avoid(self):
        # E2: QA 'issues' with error/fix hint and 'revision_items' stay None; 'tables' maps to real tables.
        self.assertIsNone(assemble.provider_for("issues", "array of translation errors with severity and suggested_fix"))
        self.assertEqual(assemble.provider_for("issues", "array of open uncertainties"), "uncertainty")
        self.assertIsNone(assemble.provider_for("revision_items", "array of revised paragraphs with before/after diff"))
        self.assertEqual(assemble.provider_for("revision_history", ""), "change_records")
        self.assertEqual(assemble.provider_for("tables", "array of translated tables"), "tables")
        self.assertEqual(assemble.provider_for("captions", "array of figure and table captions"), "captions")

        # E3: external glossary.csv avoid column and terms.txt discovery.
        base = helpers.scratch("v150-ext-glossary")
        helpers.write(os.path.join(base, "paper.md"), "# Title\n\nIndirect prompt injection threatens retrieval.\n")
        helpers.write(os.path.join(base, "glossary.csv"),
                      "source,target,avoid,note\nindirect prompt injection,间接提示注入,间接提示词注入; 隐式注入,case\n")
        helpers.write(os.path.join(base, "terms.txt"), "retrieval => 检索\n")
        mat = assemble.discover_materials(base, {"case_id": "g-v150"})
        names = sorted(os.path.basename(g["path"]) for g in mat["glossaries"])
        self.assertEqual(names, ["glossary.csv", "terms.txt"])
        entries, _ = assemble.case_glossary_entries(mat)
        by_src = {e["source"].lower(): e for e in entries}
        self.assertEqual(by_src["indirect prompt injection"]["avoid"], ["间接提示词注入", "隐式注入"])
        self.assertEqual(by_src["indirect prompt injection"]["note"], "case")
        self.assertEqual(by_src["retrieval"]["target"], "检索")

    def test_v150_r12_compliance_placeholder_reject_status_guard_and_nan_sanitize(self):
        # R12/D32: placeholder extra_fields must NOT mark required fields filled or produce status=success;
        # extra_fields cannot spoof status=success when partial; NaN/Inf floats sanitize to valid RFC-8259 JSON;
        # typed extra_fields coerce single object -> array when contract declares type=array.
        case = {
            "case_id": "r12-compliance-01",
            "target_language": "zh",
            "output_contract": {
                "case_id": {"type": "string"},
                "bilingual_alignment": {"type": "array"},
                "answer_summary": {"type": "string", "description": "main finding summary"},
                "issues": {"type": "array", "description": "translation error list with severity and suggested_fix"},
                "status": {"type": "string", "enum": ["completed", "partial", "failed"]},
            },
        }
        i, w, o = make_case("v150-r12-compliance", case=case)
        run_lt(["prepare"], i, w, o)
        segs = read_json(os.path.join(w, "segments.json"))["segments"]
        write(os.path.join(w, "glossary.txt"), "graphene oxide => 氧化石墨烯\nreverse osmosis => 反渗透\n")
        run_lt(["next"], i, w, o)
        write(os.path.join(w, "tr", "batch_01.txt"), translation_file(helpers.translate_sample(segs)))
        # Supply literal template placeholder + attempt to spoof status="completed" -> MUST stay partial!
        write(os.path.join(w, "extra_fields.json"), json.dumps({
            "answer_summary": "<请按任务说明如实填写>",
            "issues": None,
            "status": "completed",
        }, ensure_ascii=False))
        rc1, txt1 = run_lt(["finalize"], i, w, o)
        self.assertEqual(rc1, 0, txt1)
        res1 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res1["status"], "partial")
        self.assertEqual(res1["status_detail"]["state"], "partial")
        self.assertEqual(os.listdir(o), ["result.json"])
        # Now provide real answer_summary and a single dict for typed array field `issues` -> coerced to [dict] and completed!
        write(os.path.join(w, "extra_fields.json"), json.dumps({
            "answer_summary": "氧化石墨烯膜具有高通量与高截留率。",
            "issues": {"id": "P003", "severity": "minor", "suggested_fix": "ok"},
        }, ensure_ascii=False))
        rc2, txt2 = run_lt(["finalize"], i, w, o)
        self.assertEqual(rc2, 0, txt2)
        res2 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res2["status"], "completed")
        self.assertIsInstance(res2["issues"], list)
        self.assertEqual(len(res2["issues"]), 1)
        # Verify write_result sanitizes NaN/Infinity into strict RFC-8259 JSON.
        nan_out = os.path.join(o, "nan_check.json")
        assemble.write_result(nan_out, {"case_id": "nan", "score": float("nan"), "inf": float("inf")})
        def _reject(tok):
            raise ValueError("bad token " + tok)
        with open(nan_out, encoding="utf-8") as fh:
            parsed = json.loads(fh.read(), parse_constant=_reject)
        self.assertIsNone(parsed["score"])
        self.assertIsNone(parsed["inf"])
        os.remove(nan_out)
        # Verify status_word maps cannot_judge/refused -> 'failed' when contract enum is ['completed','partial','failed'],
        # and _as_type converts numeric string '0.95' / '21' for number/integer contract fields.
        enum_field = {"name": "status", "type": "string", "enum": ["completed", "partial", "failed"]}
        self.assertEqual(assemble.status_word("success", enum_field), "completed")
        self.assertEqual(assemble.status_word("partial", enum_field), "partial")
        self.assertEqual(assemble.status_word("cannot_judge", enum_field), "failed")
        self.assertEqual(assemble.status_word("refused", enum_field), "failed")
        self.assertEqual(assemble._as_type("0.95", "number"), 0.95)
        self.assertEqual(assemble._as_type("21", "integer"), 21)

    def test_v160_qa_answer_anti_hijack_uncertainty_categories_and_ocr_partial(self):
        # Package 3: QA 'answer' with question prompt or string 'answer' paired with primary 'result'
        # must NEVER be hijacked by main_result, while standalone untyped 'answer' still maps to main_result.
        self.assertIsNone(assemble.provider_for("answer", "回答：文中报道的剩磁极化强度是多少？", has_primary=False, field_type="string"))
        self.assertIsNone(assemble.provider_for("answer", "string", has_primary=True, field_type="string"))
        self.assertEqual(assemble.provider_for("answer", "", has_primary=False, field_type="string"), "main_result")
        self.assertEqual(assemble.provider_for("answer", "", has_primary=True, field_type="array"), "main_result")

        # End-to-end contract with both result and QA answer + 5 canonical uncertainty categories.
        case = {
            "case_id": "v160-qa-01",
            "target_language": "zh",
            "output_contract": {
                "case_id": "string",
                "result": "string: 全文双语翻译",
                "answer": "string: 回答：氧化石墨烯膜在 5 bar 下的 NaCl 截留率是多少？请附页码与段号依据。",
                "status": "string",
                "uncertainty": "array",
            },
        }
        i, w, o = make_case("assemble-v160-qa", case=case)
        rc_p, txt_p = run_lt(["prepare"], i, w, o)
        self.assertEqual(rc_p, 0, txt_p)
        self.assertIn("★ 需要你填写", txt_p)
        self.assertIn("answer", txt_p)
        # Last-batch shortcut hint on single-batch case
        rc_n, txt_n = run_lt(["next"], i, w, o)
        self.assertEqual(rc_n, 0, txt_n)
        self.assertIn("这是最后一批", txt_n)
        segs = read_json(os.path.join(w, "segments.json"))["segments"]
        write(os.path.join(w, "tr", "batch_01.txt"), translation_file(helpers.translate_sample(segs)))
        # Proactive check reminder for unfilled extra_fields.json + Top-3 high-risk picker
        rc_c, txt_c = run_lt(["check"], i, w, o)
        self.assertEqual(rc_c, 0, txt_c)
        self.assertIn("提前提醒", txt_c)
        self.assertIn("answer", txt_c)
        # Without extra_fields.json, answer stays not_provided and status stays partial!
        rc_f1, _ = run_lt(["finalize"], i, w, o)
        self.assertEqual(rc_f1, 0)
        res1 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res1["status"], "partial")
        self.assertEqual(res1["answer"]["status"], "not_provided")
        allowed_cats = {"missing_material", "conflict_needs_confirmation", "cannot_judge", "run_failure", "ocr_uncertain"}
        self.assertTrue(res1["uncertainty"])
        for u in res1["uncertainty"]:
            self.assertIn(u.get("category"), allowed_cats, u)
        # Fill answer in extra_fields.json -> recovers to success!
        write(os.path.join(w, "extra_fields.json"), json.dumps(
            {"answer": "5 bar 下对 NaCl 的截留率为 97.3%（见 P003，原文：reject 97.3% of NaCl at 5 bar）。"},
            ensure_ascii=False))
        rc_f2, _ = run_lt(["finalize"], i, w, o)
        self.assertEqual(rc_f2, 0)
        res2 = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res2["status"], "success")
        self.assertIn("97.3%", res2["answer"])

    def test_v160_scope_out_of_range_and_finalize_salvage(self):
        # Out-of-range --pages records blocking scope_limits -> status=partial with missing_material
        i, w, o = make_case("assemble-v160-bounds")
        self.assertEqual(run_lt(["prepare"], i, w, o)[0], 0)
        rc_s, txt_s = run_lt(["scope", "--sections", "NonExistentSection99"], i, w, o)
        self.assertEqual(rc_s, 0, txt_s)
        self.assertIn("未找到匹配项", txt_s)
        res_s = read_json(os.path.join(o, "result.json"))
        self.assertEqual(res_s["status"], "partial")
        self.assertTrue(any(u.get("category") == "missing_material" for u in res_s["uncertainty"]))

        # Package 1: finalize --salvage succeeds even when work_dir has NO state.json!
        base = helpers.scratch("assemble-v160-salvage")
        in_dir = os.path.join(base, "in")
        w_dir = os.path.join(base, "work")
        o_dir = os.path.join(base, "out")
        write(os.path.join(in_dir, "case.json"), json.dumps({
            "case_id": "salvage-01",
            "output_contract": {"result": "string", "status": "string"},
        }, ensure_ascii=False))
        rc_sv, txt_sv = run_lt(["finalize", "--salvage"], in_dir, w_dir, o_dir)
        self.assertEqual(rc_sv, 0, txt_sv)
        self.assertIn("finalize --salvage 完成", txt_sv)
        res_sv = read_json(os.path.join(o_dir, "result.json"))
        self.assertEqual(res_sv["case_id"], "salvage-01")
        self.assertEqual(res_sv["status"], "partial")
        self.assertTrue(res_sv["skill_output"].get("salvage"))
        self.assertEqual(res_sv["uncertainty"][0]["category"], "run_failure")


if __name__ == "__main__":
    unittest.main()
