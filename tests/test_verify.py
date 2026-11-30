"""Glossary lock and the checks of a translation against its source.

Covers AC5 and AC6 of docs/specs/translation-skill/requirements.md. Every check is shown twice: a
correct translation passes, and a translation with one defect is reported for that defect.
"""
import unittest

from tests import helpers  # noqa: F401 - sets the import path

from ltlib import align, invariants, terms, verify  # noqa: E402
from ltlib import state as st  # noqa: E402
from ltlib.textutil import split_sentences  # noqa: E402


def errors(source, target, glossary=()):
    tokens = invariants.extract(source)
    return [f for f in invariants.compare(tokens, target, glossary) if f["level"] == "error"]


def warnings(source, target):
    tokens = invariants.extract(source)
    return [f for f in invariants.compare(tokens, target) if f["level"] == "warn"]


class ProtectedTokens(unittest.TestCase):
    SOURCE = ("Films grown on 2-inch wafers show a voltage spread below 5% across 100 devices and an "
              "endurance of 10\u2077 cycles (Figure 5c). The coercive field is 0.9 MV/cm at \u221220 \u00b0C, "
              "as reported by Smith et al. (2020) [12, 13].")
    GOOD = ("在2英寸晶圆上生长的薄膜在100个器件上的电压偏差低于5%，耐久性达10\u2077次循环（图5c）。"
            "在\u221220 \u00b0C下矫顽场为0.9 MV/cm，与 Smith 等人（2020）的报道一致 [12, 13]。")

    def test_a_faithful_translation_has_no_error(self):
        self.assertEqual(errors(self.SOURCE, self.GOOD), [])

    def test_changed_number(self):
        found = errors(self.SOURCE, self.GOOD.replace("0.9 MV/cm", "0.8 MV/cm"))
        self.assertEqual([f["kind"] for f in found], ["number"])
        self.assertIn("0.9", found[0]["message"])

    def test_lost_minus_sign(self):
        found = errors(self.SOURCE, self.GOOD.replace("\u221220", "20"))
        self.assertTrue(any("负号" in f["message"] for f in found))

    def test_lost_bracket_citation(self):
        found = errors(self.SOURCE, self.GOOD.replace(" [12, 13]", ""))
        self.assertEqual([f["kind"] for f in found], ["citation"])

    def test_lost_author_year_citation(self):
        found = errors(self.SOURCE, self.GOOD.replace("Smith 等人（2020）", "已有"))
        self.assertTrue(any(f["kind"] == "citation" and "2020" in f["message"] for f in found))

    def test_author_name_must_stay_with_its_year(self):
        source = "Rates rise (Fan et al., 2024; Zhan et al., 2024)."
        self.assertEqual(errors(source, "速率上升（Fan et al., 2024；Zhan et al., 2024）。"), [])
        found = errors(source, "速率上升（Zhan et al., 2024）。")
        self.assertEqual(len(found), 1)
        self.assertIn("Fan", found[0]["message"])

    def test_lost_figure_label(self):
        found = errors(self.SOURCE, self.GOOD.replace("图5c", "图5"))
        self.assertEqual([f["kind"] for f in found], ["ref"])
        self.assertIn("5c", found[0]["message"])

    def test_superscript_citation_may_become_brackets(self):
        source = "Ferroelectricity is suppressed in thin films\u00b3\u207b\u2075."
        self.assertEqual(errors(source, "薄膜中的铁电性受到抑制\u00b3\u207b\u2075。"), [])
        self.assertEqual(errors(source, "薄膜中的铁电性受到抑制[3-5]。"), [])
        self.assertEqual([f["kind"] for f in errors(source, "薄膜中的铁电性受到抑制。")], ["citation"])

    def test_equations_sections_tables_and_supplementary_figures(self):
        source = "Inserting Eqs. (4)\u2013(6) into Eq. (2) gives Section 3.2; see Table 1 and Supplementary Figure 3."
        self.assertEqual(errors(source, "将式(4)–(6)代入式(2)得到第3.2节的结果；见表1和补充图3。"), [])
        found = errors(source, "将式(4)代入式(2)得到第3.2节的结果；见表1和补充图3。")
        self.assertEqual(len(found), 1)
        self.assertIn("6", found[0]["message"])

    def test_small_integers_scale_words_and_thousands_separators(self):
        self.assertEqual(errors("We tested 3 samples and read 1.5 million reads over 2 days.",
                                "我们测试了三个样品，两天内读取了150万条读段。"), [])
        self.assertEqual(errors("The pressure reached 1,000 kPa (\u00b15%).", "压力达到1000 kPa（\u00b15%）。"), [])

    def test_scientific_notation_and_exponents(self):
        source = "The density is 2.4 \u00d7 10\u00b9\u00b3 cm\u207b\u00b2 and the rate is 3.2 \u00d7 10^-4 s^-1."
        self.assertEqual(errors(source, "密度为2.4 \u00d7 10\u00b9\u00b3 cm\u207b\u00b2，速率为3.2 \u00d7 10^-4 s^-1。"), [])
        self.assertEqual(errors(source, "密度为2.4 \u00d7 10^13 cm^-2，速率为3.2 \u00d7 10^-4 s^-1。"), [])

    def test_inline_formula_latex_command_and_link(self):
        source = "The loss $L = a - b$ is given in \\cite{duchi2008}; code at https://example.org/repo."
        good = "损失 $L = a - b$ 见 \\cite{duchi2008}；代码见 https://example.org/repo。"
        self.assertEqual(errors(source, good), [])
        self.assertEqual([f["kind"] for f in errors(source, good.replace("$L = a - b$", "L"))], ["formula"])
        self.assertEqual([f["kind"] for f in errors(source, good.replace("https://example.org/repo", "网上"))],
                         ["link"])

    def test_identifier_replaced_by_a_word_is_a_warning(self):
        found = warnings("TiO2 nanoparticles absorb CO2.", "二氧化钛纳米颗粒吸收二氧化碳。")
        self.assertEqual(sorted(f["raw"] for f in found), ["CO2", "TiO2"])
        self.assertEqual(warnings("TiO2 nanoparticles absorb CO2 in 2D films.", "TiO2 纳米颗粒在二维薄膜中吸收 CO2。"), [])

    def test_years_in_prose_are_not_citations(self):
        self.assertEqual(errors("Since 2019 the method spread; in November 2026 it was revised.",
                                "自2019年起该方法得到推广；2026年11月作了修订。"), [])

    def test_summary_lists_tokens_for_the_translator(self):
        shown = invariants.summary(invariants.extract(self.SOURCE))
        self.assertIn("[12, 13]", shown)
        self.assertIn("Figure 5c", shown)
        self.assertIn("0.9 MV/cm", shown)


class LogicCues(unittest.TestCase):
    def test_lost_negation_and_condition_are_listed(self):
        source = "The catalyst did not degrade after 100 cycles, unless the temperature exceeded 80 \u00b0C."
        found = invariants.negation_findings(source, "催化剂在100次循环后发生降解，温度超过80 \u00b0C。")
        self.assertEqual(len(found), 2)
        self.assertTrue(all(f["level"] == "warn" for f in found))
        self.assertEqual(invariants.negation_findings(source, "催化剂在100次循环后没有降解，除非温度超过80 \u00b0C。"), [])


class Glossary(unittest.TestCase):
    def test_working_format(self):
        entries, problems = terms.parse_glossary_text(
            "# comment\n"
            "graphene oxide => 氧化石墨烯 | avoid: 石墨烯氧化物; 氧化的石墨烯 | note: 缩写 GO\n"
            "reverse osmosis => 反渗透\n"
            "forward osmosis => \n")
        self.assertEqual([(e["source"], e["target"]) for e in entries],
                         [("graphene oxide", "氧化石墨烯"), ("reverse osmosis", "反渗透")])
        self.assertEqual(entries[0]["avoid"], ["石墨烯氧化物", "氧化的石墨烯"])
        self.assertEqual(entries[0]["note"], "缩写 GO")
        self.assertEqual(problems[0]["source"], "forward osmosis")

    def test_other_formats(self):
        tsv, _ = terms.parse_glossary_text("source\ttarget\nband gap\t带隙\n")
        self.assertEqual(tsv[0]["target"], "带隙")
        table, _ = terms.parse_glossary_text("| term | translation |\n| --- | --- |\n| band gap | 带隙 |\n")
        self.assertEqual(table[0]["source"], "band gap")
        as_dict = terms.parse_glossary_value({"band gap": "带隙"})
        as_list = terms.parse_glossary_value([{"term": "band gap", "translation": "带隙"}])
        self.assertEqual(as_dict[0]["target"], as_list[0]["target"])

    def test_lock_reports_conflicts_and_changes(self):
        first, _ = terms.parse_glossary_text("band gap => 带隙\nband gap => 能隙\nlattice => 晶格\n")
        locked, report = terms.lock(first)
        self.assertEqual(len(locked), 2)
        self.assertEqual(report["conflicts"][0]["kept"], "带隙")
        second, _ = terms.parse_glossary_text("band gap => 禁带\nphonon => 声子\n")
        _, report = terms.lock(second, locked)
        self.assertEqual(report["changed"], [{"source": "band gap", "from": "带隙", "to": "禁带"}])
        self.assertEqual(report["added"], ["phonon"])
        self.assertEqual(report["removed"], ["lattice"])

    def test_case_entry_wins_a_conflict(self):
        entries = [dict(source="band gap", target="能隙", note="", avoid=[], origin="agent"),
                   dict(source="band gap", target="带隙", note="", avoid=[], origin="case")]
        locked, report = terms.lock(entries)
        self.assertEqual(locked[0]["target"], "带隙")

    def test_matching_plural_hyphen_and_case(self):
        entries, _ = terms.parse_glossary_text("retrieval-augmented generation => 检索增强生成\n"
                                               "large language model => 大语言模型\nRAG => RAG\n")
        matcher = terms.Matcher(entries)
        found = dict((e["source"], n) for e, n in matcher.find(
            "Retrieval augmented generation helps large language models. A rag is a cloth; RAG is a method."))
        self.assertEqual(found, {"retrieval-augmented generation": 1, "large language model": 1, "RAG": 1})

    def test_matching_dash_variants_of_typeset_text(self):
        # A PDF typesets compound names with an en dash, a non-breaking hyphen or a minus sign.
        entries, _ = terms.parse_glossary_text("restricted open-shell Kohn-Sham => 限制性开壳层 Kohn-Sham\n"
                                               "Hartree\u2013Fock => Hartree-Fock\n")
        found = dict((e["source"], n) for e, n in terms.Matcher(entries).find(
            "Restricted open-shell Kohn\u2013Sham theory extends restricted open\u2011shell Kohn\u2212Sham. "
            "Hartree-Fock and Hartree\u2012Fock differ."))
        self.assertEqual(found, {"restricted open-shell Kohn-Sham": 2, "Hartree\u2013Fock": 2})
        self.assertEqual(terms.norm_key("Kohn\u2013Sham"), terms.norm_key("Kohn-Sham"))
        # The locked translation counts as present when the paragraph writes it with another dash.
        self.assertTrue(terms.target_present("Hartree-Fock", "采用 Hartree\u2013Fock 方法"))
        self.assertTrue(terms.target_present("限制性开壳层 Kohn-Sham", "限制性开壳层 Kohn\u2013Sham（ROKS）理论"))
        self.assertEqual(terms.count_target("限制性开壳层 Kohn-Sham",
                                            "限制性开壳层Kohn\u2013Sham 与限制性开壳层 Kohn-Sham"), 2)
        # An em dash separates clauses and never joins the words of a term.
        self.assertEqual(terms.Matcher(entries).find("We used Hartree\u2014Fock was not needed."), [])

    def test_longer_term_hides_the_shorter_one_inside_it(self):
        entries, _ = terms.parse_glossary_text("graphene oxide => 氧化石墨烯\ngraphene => 石墨烯\n")
        found = dict((e["source"], n) for e, n in terms.Matcher(entries).find("Graphene oxide and graphene."))
        self.assertEqual(found, {"graphene oxide": 1, "graphene": 1})
        found = dict((e["source"], n) for e, n in terms.Matcher(entries).find("Graphene oxide only."))
        self.assertEqual(found, {"graphene oxide": 1})

    def test_enforce_ok_missing_and_backfill(self):
        entries, _ = terms.parse_glossary_text("graphene oxide => 氧化石墨烯 | avoid: 石墨烯氧化物\n")
        source = "Graphene oxide membranes are stable."
        _, results, changes = terms.enforce(entries, source, "氧化石墨烯膜是稳定的。")
        self.assertEqual((results[0]["state"], changes), ("ok", []))
        _, results, _ = terms.enforce(entries, source, "GO 膜是稳定的。")
        self.assertEqual(results[0]["state"], "missing")
        text, results, changes = terms.enforce(entries, source, "石墨烯氧化物膜是稳定的。")
        self.assertEqual(text, "氧化石墨烯膜是稳定的。")
        self.assertEqual(results[0]["state"], "backfilled")
        self.assertEqual(changes, [{"term": "graphene oxide", "from": "石墨烯氧化物", "to": "氧化石墨烯"}])


class Alignment(unittest.TestCase):
    SOURCE = ["Graphene oxide membranes reject 97.3% of NaCl at 5 bar.",
              "The flux reaches 12.5 L per hour, which is 3 times higher than before.",
              "The membrane is not stable in strong base."]

    def test_one_to_one(self):
        target = ["氧化石墨烯膜在 5 bar 下对 NaCl 的截留率为 97.3%。", "通量达到每小时 12.5 L，是此前的 3 倍。",
                  "该膜在强碱中不稳定。"]
        result = align.align(self.SOURCE, target)
        self.assertEqual([(b["src"], b["tgt"]) for b in result["beads"]], [([1], [1]), ([2], [2]), ([3], [3])])
        self.assertEqual(result["confidence"], "high")

    def test_two_source_sentences_merged_into_one(self):
        target = ["氧化石墨烯膜在 5 bar 下对 NaCl 的截留率为 97.3%，通量达到每小时 12.5 L，是此前的 3 倍。",
                  "该膜在强碱中不稳定。"]
        result = align.align(self.SOURCE, target)
        self.assertEqual([(b["src"], b["tgt"]) for b in result["beads"]], [([1, 2], [1]), ([3], [2])])
        self.assertEqual(result["confidence"], "medium")

    def test_one_source_sentence_split_in_two(self):
        target = ["氧化石墨烯膜在 5 bar 下对 NaCl 的截留率为 97.3%。", "通量达到每小时 12.5 L。", "这是此前的 3 倍。",
                  "该膜在强碱中不稳定。"]
        result = align.align(self.SOURCE, target)
        self.assertEqual([(b["src"], b["tgt"]) for b in result["beads"]], [([1], [1]), ([2], [2, 3]), ([3], [4])])

    def test_every_sentence_is_in_exactly_one_bead(self):
        target = split_sentences("第一句很短。第二句稍微长一些，包含数字 12.5。", "zh")
        result = align.align(self.SOURCE, target)
        self.assertEqual(sorted(i for b in result["beads"] for i in b["src"]), [1, 2, 3])
        self.assertEqual(sorted(j for b in result["beads"] for j in b["tgt"]), [1, 2])


class SegmentChecks(unittest.TestCase):
    def setUp(self):
        self.entries, _ = terms.parse_glossary_text("graphene oxide => 氧化石墨烯 | avoid: 石墨烯氧化物\n")
        self.matcher = terms.Matcher(self.entries)
        text = ("Graphene oxide (GO) membranes reject 97.3% of NaCl at 5 bar [1, 2]. The water flux reaches "
                "12.5 L per hour (Fig. 2a), which is 3 times higher than that of commercial membranes.")
        self.segment = {"id": "P003", "kind": "paragraph", "text": text, "translate": True,
                        "sentences": split_sentences(text, "en")}
        self.good = ("氧化石墨烯（GO）膜在 5 bar 下对 NaCl 的截留率为 97.3% [1, 2]。水通量达到每小时 12.5 L（图 2a），"
                     "是商用膜的 3 倍。")

    def check(self, translation, notes=None):
        return verify.check_segment(self.segment, translation, self.matcher, "zh", notes)

    def kinds(self, result, level="error"):
        return sorted(i["kind"] for i in result["issues"] if i["level"] == level)

    def test_good_translation(self):
        result = self.check(self.good)
        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["terms"][0]["state"], "ok")
        self.assertEqual(result["protected"]["kept"], result["protected"]["total"])
        self.assertEqual(result["alignment"]["confidence"], "high")

    def test_missing_translation(self):
        self.assertEqual(self.check(None)["state"], "missing")
        self.assertEqual(self.check("  ")["state"], "missing")

    def test_wrong_term_is_an_error_and_a_listed_variant_is_backfilled(self):
        self.assertEqual(self.kinds(self.check(self.good.replace("氧化石墨烯", "GO 材料"))), ["term"])
        result = self.check(self.good.replace("氧化石墨烯", "石墨烯氧化物"))
        self.assertEqual(result["state"], "ok")
        self.assertIn("氧化石墨烯", result["translation"])
        self.assertEqual(len(result["changes"]), 1)

    def test_summary_instead_of_translation(self):
        result = self.check("氧化石墨烯膜性能很好。")
        self.assertIn("length", self.kinds(result))
        self.assertIn("number", self.kinds(result))

    def test_untranslated_passage(self):
        result = self.check(self.good + " which is 3 times higher than that of commercial membranes in all cases")
        self.assertIn("residue", self.kinds(result))
        not_translated = self.check(self.segment["text"])
        self.assertIn("residue", self.kinds(not_translated))

    def test_dropped_sentence_is_flagged(self):
        result = self.check("氧化石墨烯（GO）膜在 5 bar 下对 NaCl 的截留率为 97.3% [1, 2]。")
        self.assertEqual(result["state"], "error")
        self.assertIn("number", self.kinds(result))

    def test_acknowledged_errors_become_warnings(self):
        bad = self.good.replace("97.3%", "97%")
        self.assertEqual(self.check(bad)["state"], "error")
        result = self.check(bad, [{"type": "ack", "text": "原文此处印刷有误"}])
        self.assertEqual(result["state"], "warn")
        self.assertTrue(any(i.get("acknowledged") for i in result["issues"]))

    def test_metrics_and_fix_list(self):
        segments = [self.segment,
                    {"id": "P004", "kind": "paragraph", "text": "Graphene oxide is cheap.", "translate": True,
                     "sentences": ["Graphene oxide is cheap."]},
                    {"id": "P005", "kind": "formula", "text": "J = A x", "translate": False, "sentences": []}]
        report = verify.check_all(segments, {"P003": self.good.replace("12.5", "15.2"), "P099": "多余"},
                                  self.entries, "zh")
        metrics = report["metrics"]
        self.assertEqual((metrics["segments_in_scope"], metrics["segments_translated"]), (2, 1))
        self.assertEqual(metrics["coverage_rate"], 0.5)
        self.assertEqual(metrics["term_consistency_rate"], 1.0)
        self.assertLess(metrics["protected_rate"], 1.0)
        self.assertEqual(report["unknown_ids"], ["P099"])
        lines = verify.fix_list(report)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("P003:"))
        self.assertIn("12.5", lines[0])
        self.assertTrue(lines[1].startswith("P004:"))


class ReviewList(unittest.TestCase):
    """The warnings `check` shows to the translator: those that most often mean a changed fact come first."""

    def report(self):
        def result(sid, *issues):
            return {"id": sid, "issues": list(issues)}

        acknowledged = dict(verify._issue("warn", "number", "数字 5 缺失或被改动", "5"), acknowledged=True)
        return {"results": [
            result("P001", verify._issue("warn", "acronym", "缩写 DSC 未保留", "DSC")),
            result("P002", verify._issue("warn", "logic", "原文的推测或不确定表达在译文中没有找到常见的对应说法",
                                         "may", "hedging")),
            result("P003", verify._issue("warn", "unit", "单位 kWh 未在译文中找到", "3.5 kWh")),
            result("P004", verify._issue("warn", "ident", "化学式或代号 TiO2 未原样保留", "TiO2"),
                   verify._issue("warn", "logic", "原文的否定表达在译文中没有找到常见的对应说法", "not", "negation")),
            result("P005", verify._issue("error", "number", "数字 3 缺失或被改动", "3")),
            result("P006", acknowledged),
        ]}

    def test_document_order_by_default(self):
        self.assertEqual([e["id"] for e in verify.review_list(self.report())], ["P001", "P002", "P003", "P004"])

    def test_ranked_list_starts_with_the_lost_negation_and_a_limit_keeps_it(self):
        ranked = verify.review_list(self.report(), ranked=True)
        self.assertEqual([e["id"] for e in ranked], ["P004", "P003", "P002", "P001"])
        self.assertEqual(ranked[0]["items"][0], "原文的否定表达在译文中没有找到常见的对应说法 [not]")
        self.assertEqual([e["id"] for e in verify.review_list(self.report(), 2, ranked=True)], ["P004", "P003"])

    def test_errors_and_acknowledged_items_are_left_out(self):
        ids = [e["id"] for e in verify.review_list(self.report(), ranked=True)]
        self.assertNotIn("P005", ids)
        self.assertNotIn("P006", ids)

    def test_a_logic_warning_names_its_cue(self):
        text = "The film is not stable in strong base, unless it is cross-linked."
        segment = {"id": "P001", "kind": "paragraph", "translate": True, "text": text, "sentences": [text]}
        result = verify.check_segment(segment, "该薄膜在强碱中稳定，并经过交联。", None, "zh")
        self.assertEqual(sorted(i["cue"] for i in result["issues"] if i["kind"] == "logic"),
                         ["exception", "negation"])
        self.assertEqual(result["state"], "warn")


class TranslationFiles(unittest.TestCase):
    def test_tolerant_parsing(self):
        text = ("```\n"
                "@@ P001\n标题译文\n\n"
                "@@ P002 〔正文 p.1 §Abstract〕 保留项: [1] · 5 bar\n第一段译文。\n第二行。\n\n"
                "[P003]\n第三段。\n"
                "## P004\n第四段。\n"
                "@@uncertain P004: “aging”译作“时效”，存疑\n"
                "@@note P002: it 指催化剂\n"
                "@@ack P003: 原文数字有误\n"
                "```\n")
        translations, notes, order = st.parse_translation_text(text)
        self.assertEqual(order, ["P001", "P002", "P003", "P004"])
        self.assertEqual(translations["P002"], "第一段译文。\n第二行。")
        self.assertEqual(translations["P004"], "第四段。")
        self.assertEqual(notes["P004"][0]["type"], "uncertain")
        self.assertEqual(notes["P002"][0]["type"], "note")
        self.assertEqual(notes["P003"][0]["type"], "ack")

    def test_text_on_the_header_line_and_empty_blocks(self):
        translations, _, _ = st.parse_translation_text("@@ P001 同一行的译文\n@@ P002\n\n@@ P003\n有内容\n")
        self.assertEqual(translations, {"P001": "同一行的译文", "P003": "有内容"})


if __name__ == "__main__":
    unittest.main()
