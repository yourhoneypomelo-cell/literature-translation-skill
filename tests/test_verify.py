"""Glossary lock and the checks of a translation against its source.

Covers AC5 and AC6 of docs/specs/translation-skill/requirements.md. Every check is shown twice: a
correct translation passes, and a translation with one defect is reported for that defect.
"""
import unittest

from tests import helpers  # noqa: F401 - sets the import path

import lt_check as invariants  # noqa: E402
import lt_check as terms  # noqa: E402
import lt_check as verify  # noqa: E402
import lt_intake as extract  # noqa: E402
import lt_intake as segment  # noqa: E402
import lt_output as st  # noqa: E402
import lt_text as align  # noqa: E402
from lt_text import split_sentences  # noqa: E402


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

    def test_a_longer_unit_does_not_stand_in_for_the_unit(self):
        self.assertTrue(any(f["kind"] == "unit" for f in warnings("The gap is 0.13 eV.", "能隙为 0.13 meV。")))
        self.assertFalse(any(f["kind"] == "unit" for f in warnings("The gap is 0.13 eV.", "能隙为 0.13 eV。")))
        self.assertFalse(any(f["kind"] == "unit" for f in warnings("The gap is 0.13 eV.", "能隙为 0.13 电子伏。")))
        self.assertTrue(any(f["kind"] == "unit" for f in warnings("The length is 3 m.", "长度为 3 mm。")))

    def test_unit_beside_number_handles_commas_and_scientific_notation(self):
        self.assertFalse(any(f["kind"] == "unit" for f in warnings("The wavelength is 1,000 nm.", "波长为 1000 nm。")))
        self.assertFalse(any(f["kind"] == "unit" for f in warnings("The gap is 1.5 × 10^-3 eV.", "能隙为 1.5 × 10^-3 eV。")))
        self.assertTrue(any(f["kind"] == "unit" for f in warnings("The gap is 1.5 × 10^-3 eV.", "能隙为 1.5 × 10^-3 meV。")))

    def test_math_superscript_and_algebraic_2m_are_not_citations_or_meters(self):
        toks = invariants.extract("The dimension is d = 1 + 1/2 m(m - 1) and ms = \u00b3 2.")
        self.assertFalse(any(t["kind"] == "citation" for t in toks), toks)
        self.assertFalse(any(t.get("unit") == "m" for t in toks), toks)
        # Real superscript citation after text and real meter unit still fire.
        real = invariants.extract("Films grow on wafers\u00b3\u207b\u2075 with length 2 m.")
        self.assertTrue(any(t["kind"] == "citation" and t["key"] == "3-5" for t in real))
        self.assertTrue(any(t["kind"] == "number" and t.get("unit") == "m" for t in real))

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

    def test_fig_and_table_uppercase_labels_are_not_acronym_warnings(self):
        self.assertEqual(warnings("See FIG. 2 and TABLE I for details.", "详见图 2 和表 1。"), [])

    def test_added_number_warning_catches_hallucinated_numbers_without_false_alarms(self):
        # Fabricated number triggers number_added warn.
        src = "The gap is 0.13 eV."
        toks = invariants.extract(src)
        added = [f for f in invariants.compare(toks, "能隙为 0.13 eV，温度达到 350 K。", source_text=src)
                 if f["kind"] == "number_added"]
        self.assertEqual(len(added), 1)
        self.assertIn("350", added[0]["message"])
        # Chinese scale conversion (1.5 million -> 150万), months (November -> 11月), English words (twenty-four -> 24),
        # and Chinese-punctuated superscript citations (。³⁰,³⁴) do not false-alarm.
        src2 = "In November 2024, we tested 1.5 million samples over twenty-four hours.\u00b3\u2070,\u00b3\u2074"
        tgt2 = "2024年11月，我们在24小时内测试了150万个样品。\u00b3\u2070,\u00b3\u2074"
        added2 = [f for f in invariants.compare(invariants.extract(src2), tgt2, source_text=src2)
                  if f["kind"] == "number_added"]
        self.assertEqual(added2, [])

    def test_bracket_balance_and_tighter_masked_residue(self):
        seg = {"id": "P010", "kind": "paragraph", "translate": True,
               "text": "Restricted open-shell Kohn-Sham (ROKS) works well in practice.",
               "sentences": ["Restricted open-shell Kohn-Sham (ROKS) works well in practice."]}
        entries, _ = terms.parse_glossary_text("restricted open-shell Kohn-Sham => 限制性开壳层 Kohn-Sham\n")
        matcher = terms.Matcher(entries)
        # Locked glossary term in brackets is masked and does not trigger residue; balanced brackets pass.
        ok = verify.check_segment(seg, "限制性开壳层 Kohn-Sham（restricted open-shell Kohn-Sham，ROKS）在实践中效果良好。",
                                  matcher, "zh")
        self.assertFalse(any(i["kind"] in ("residue", "bracket_balance") for i in ok["issues"]), ok["issues"])
        # 5-word untranslated English phrase warns; unbalanced CJK/ASCII brackets warn.
        bad = verify.check_segment(seg, "限制性开壳层 Kohn-Sham（ROKS) works very well in practice。", matcher, "zh")
        kinds = {i["kind"] for i in bad["issues"]}
        self.assertIn("residue", kinds)
        self.assertIn("bracket_balance", kinds)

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

    def test_a_negation_in_another_sentence_does_not_cover_a_dropped_one(self):
        source = "The cell did not fail. The voltage stayed at 3 V."
        self.assertEqual(invariants.negation_findings(source, "电池没有失效。电压保持在 3 V。"), [])
        found = invariants.negation_findings(source, "电池发生了失效。电压没有变化，保持在 3 V。")
        self.assertTrue(any(f["cue"] == "negation" for f in found))

    def test_a_limit_in_another_sentence_does_not_cover_a_dropped_one(self):
        source = "The gap is less than 0.05 eV. The range is discussed below."
        self.assertEqual([f for f in invariants.negation_findings(source, "能隙低于 0.05 eV。范围在下文讨论。")
                          if f["cue"] == "less than"], [])
        found = invariants.negation_findings(source, "能隙为 0.05 eV。结果在以下范围内讨论。")
        self.assertTrue(any(f["cue"] == "less than" for f in found))

    def test_dropped_negation_is_caught_when_sentence_counts_differ(self):
        source = "The cell did not fail under load. The voltage stayed steady at 3 V throughout the test."
        target = "电池在负载下发生了失效。电压保持稳定。整个测试期间没有偏离 3 V。"
        found = invariants.negation_findings(source, target)
        self.assertTrue(any(f["cue"] == "negation" for f in found))

    def test_zh_to_en_refs_scale_and_negation_parity(self):
        src = "如图 2a 和表 1 所示，式 (3) 在第 3.2 节中仅适用于不超过 150万 个样品，未出现退化。"
        good = "As shown in Fig. 2a and Table 1, Eq. (3) in Section 3.2 applies only to up to 1.5 million samples without degradation."
        toks = invariants.extract(src)
        self.assertEqual([f for f in invariants.compare(toks, good, source_text=src) if f["level"] == "error"], [])
        self.assertEqual(invariants.negation_findings(src, good, target_lang="en"), [])
        # Dropping Table 1 or dropping negation/restriction is caught in ZH->EN.
        bad_ref = good.replace(" and Table 1", "")
        self.assertTrue(any(f["kind"] == "ref" for f in invariants.compare(toks, bad_ref, source_text=src)))
        bad_neg = "As shown in Fig. 2a and Table 1, Eq. (3) in Section 3.2 applies to 1.5 million samples with degradation."
        cues = {f["cue"] for f in invariants.negation_findings(src, bad_neg, target_lang="en")}
        self.assertIn("negation", cues)
        self.assertIn("restriction", cues)
        # Non-negating compounds ("非常", "无论", "不超过" -> "up to") must not false-alarm.
        self.assertEqual(
            invariants.negation_findings("无论条件如何，该结果都非常显著，误差不超过 5%。",
                                         "Regardless of conditions, the result is very significant with error up to 5%.",
                                         target_lang="en"),
            [],
        )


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

    def test_a_source_the_miner_did_not_propose_is_named(self):
        blocks = extract.logical_from_text(
            "# Density functional theory\n\nDensity functional theory predicts the band gap.\n", True)
        segments, _, _ = segment.build_segments({"layout": False, "blocks": blocks}, "zh")
        entries, _ = terms.parse_glossary_text(
            "density functional theory => 密度泛函理论\nseniority => 年序\n")
        self.assertEqual(terms.sources_not_proposed(entries, segments, []), ["seniority"])
        case = [dict(source="seniority", target="年序", origin="case")]
        self.assertEqual(terms.sources_not_proposed(entries, segments, case), [])
        # A seed term that appears in the paper once is proposed by prepare and must not be flagged.
        with_seed_term, _ = terms.parse_glossary_text("density functional theory => 密度泛函理论\nband gap => 带隙\n")
        self.assertEqual(terms.sources_not_proposed(with_seed_term, segments, []), ["band gap"])
        seed = [dict(source="band gap", target="带隙", origin="seed")]
        self.assertEqual(terms.sources_not_proposed(with_seed_term, segments, [], seed), [])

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

    def test_repeated_brackets_keep_first_strip_later_and_ignore_non_glossary(self):
        entries, _ = terms.parse_glossary_text(
            "graphene oxide => 氧化石墨烯\nreverse osmosis => 反渗透\nRAG => RAG\n")
        segments = [
            {"id": "P001", "kind": "paragraph", "translate": True, "sentences": ["Graphene oxide (GO) works."],
             "text": "Graphene oxide (GO) works at Qualcomm Technologies, Inc. on LC-Inj-SQuAD."},
            {"id": "P002", "kind": "paragraph", "translate": True, "sentences": ["Graphene oxide (GO) repeats."],
             "text": "Graphene oxide (GO) repeats with RAG (Smith et al., 2024)."},
            {"id": "P003", "kind": "paragraph", "translate": True, "sentences": ["Graphene oxide again."],
             "text": "Graphene oxide again with reverse osmosis."},
        ]
        translations = {
            "P001": "氧化石墨烯（graphene oxide，GO）在（Qualcomm Technologies, Inc.）的（LC-Inj-SQuAD）上有效。",
            "P002": "氧化石墨烯（graphene oxide，GO）与（RAG）再次出现（Smith et al., 2024）。",
            "P003": "氧化石墨烯（graphene oxide）再次与反渗透（reverse osmosis）配合。",
        }
        report = verify.check_all(segments, translations, entries, "zh")
        by_id = {r["id"]: r for r in report["results"]}
        # First occurrence kept verbatim (D19), and non-glossary brackets untouched.
        self.assertIn("（graphene oxide，GO）", by_id["P001"]["translation"])
        self.assertIn("（Qualcomm Technologies, Inc.）", by_id["P001"]["translation"])
        self.assertIn("（LC-Inj-SQuAD）", by_id["P001"]["translation"])
        self.assertEqual(by_id["P001"]["changes"], [])
        # Second occurrence with GO in source keeps （GO） while dropping repeated English phrase; RAG and citation untouched.
        self.assertIn("氧化石墨烯（GO）", by_id["P002"]["translation"])
        self.assertNotIn("graphene oxide", by_id["P002"]["translation"])
        self.assertIn("（RAG）", by_id["P002"]["translation"])
        self.assertIn("（Smith et al., 2024）", by_id["P002"]["translation"])
        # Third occurrence strips repeated （graphene oxide） completely while keeping first （reverse osmosis）.
        self.assertEqual(by_id["P003"]["translation"], "氧化石墨烯再次与反渗透（reverse osmosis）配合。")
        self.assertEqual(report["metrics"]["errors"], 0)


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

    def test_v130_referent_and_contrast_cues_both_directions(self):
        src_en = "The former method runs fast; in contrast, the latter requires pretraining."
        ok_zh = "前者运行很快；相比之下，后者需要预训练。"
        bad_zh = "方法运行很快，需要预训练。"
        self.assertEqual(invariants.negation_findings(src_en, ok_zh, "zh"), [])
        bad_cues = {f["cue"] for f in invariants.negation_findings(src_en, bad_zh, "zh")}
        self.assertTrue({"former_referent", "latter_referent", "contrast"}.issubset(bad_cues))
        src_zh = "前者适用于稀疏图，相比之下，后者更适合稠密图而非树结构。"
        ok_en = "The former suits sparse graphs; in contrast, the latter fits dense graphs rather than trees."
        bad_en = "It suits sparse graphs and fits dense graphs and trees."
        self.assertEqual(invariants.negation_findings(src_zh, ok_en, "en"), [])
        bad_zh_cues = {f["cue"] for f in invariants.negation_findings(src_zh, bad_en, "en")}
        self.assertTrue({"former_referent", "latter_referent", "contrast", "contrast_choice"}.issubset(bad_zh_cues))

    def test_v140_scale_binding_author_year_swap_and_polarity(self):
        # C1: bidirectional scale-word magnitude binding (never let bare 150 satisfy 150万 or 1.5 satisfy 1.5 million)
        s_zh = "该模型包含 150万 个参数。"
        self.assertEqual(invariants.compare(invariants.extract(s_zh), "The model has 1.5 million parameters.", (), s_zh, ()), [])
        self.assertEqual(invariants.compare(invariants.extract(s_zh), "The model has 1.5M parameters.", (), s_zh, ()), [])
        f_zh_drop = invariants.compare(invariants.extract(s_zh), "The model has 150 parameters.", (), s_zh, ())
        self.assertTrue(any(f["kind"] == "number" and "量级" in f["message"] for f in f_zh_drop), f_zh_drop)

        s_en = "The corpus has 1.5 million tokens."
        self.assertEqual(invariants.compare(invariants.extract(s_en), "语料库包含 150万 个词元。", (), s_en, ()), [])
        f_en_drop = invariants.compare(invariants.extract(s_en), "语料库包含 1.5 个词元。", (), s_en, ())
        self.assertTrue(any(f["kind"] == "number" and "量级" in f["message"] for f in f_en_drop), f_en_drop)

        # C7: zero false alarm on Chinese author-year with letter suffixes ('Chen 等, 2025c / 2025a,b')
        s_ay = "Attacks evolved rapidly (Chen et al., 2025c; Chen et al., 2025a,b)."
        t_ay = "攻击迅速演变（Chen 等, 2025c；Chen 等, 2025a,b）。"
        self.assertEqual(invariants.compare(invariants.extract(s_ay), t_ay, (), s_ay, ()), [])

        # C3: equal-inventory cross-sentence arm swap caught
        s_sw = "Group A achieved 5 mm depth. Group B achieved 8 mm depth."
        t_ok = "组 A 达到 5 mm 深度。组 B 达到 8 mm 深度。"
        t_sw = "组 A 达到 8 mm 深度。组 B 达到 5 mm 深度。"
        self.assertEqual(invariants.compare(invariants.extract(s_sw), t_ok, (), s_sw, ()), [])
        f_sw = invariants.compare(invariants.extract(s_sw), t_sw, (), s_sw, ())
        self.assertTrue(any(f["kind"] == "number_swap" for f in f_sw), f_sw)

        # C4 + C10: table cell negation drop, hedge inflation, and double-negation flip
        tbl_s = "No extra LLM\nFormal obj.\nTrain-free\nNo labels\nPre-LLM"
        tbl_ok = "无额外 LLM\n形式化目标\n无需训练\n无需标签\nLLM 前置"
        tbl_bad = "额外 LLM\n形式化目标\n无需训练\n无需标签\nLLM 前置"
        tbl_pipe_bad = "项目 | 额外 LLM | 形式化目标 | 无需训练 | 无需标签 | LLM 前置\nMINE | ✓ | ✓ | ✓ | ✓ | ✓"
        self.assertEqual(invariants.negation_findings(tbl_s, tbl_ok, "zh"), [])
        self.assertTrue(any(f["cue"] == "negation" for f in invariants.negation_findings(tbl_s, tbl_bad, "zh")))
        self.assertTrue(any(f["cue"] == "negation" for f in invariants.negation_findings(tbl_s, tbl_pipe_bad, "zh")))

        self.assertTrue(any(f["cue"] == "hedge_inflation" for f in invariants.negation_findings(
            "These results may suggest a mild correlation.", "这些结果提示并确凿证明了必然存在相关性。", "zh")))
        self.assertEqual(invariants.negation_findings(
            "These results prove a direct correlation.", "这些结果证明了直接相关性。", "zh"), [])

        self.assertTrue(any(f["cue"] == "double_negation" for f in invariants.negation_findings(
            "We cannot rule out confounding bias.", "我们已彻底排除混杂偏倚，不存在该问题。", "zh")))
        self.assertEqual(invariants.negation_findings(
            "We cannot rule out confounding bias.", "我们无法排除混杂偏倚。", "zh"), [])

        # C13: single-line pipe-delimited header table still flags dropped 'No extra LLM' negation
        one_s = "Method | Train-free | No labels | No extra LLM"
        one_bad = "方法 | 免训练 | 无需标注 | 额外 LLM"
        one_ok = "方法 | 免训练 | 无需标注 | 无需额外 LLM"
        self.assertTrue(any(f["cue"] == "negation" for f in invariants.negation_findings(one_s, one_bad, "zh")))
        self.assertEqual(invariants.negation_findings(one_s, one_ok, "zh"), [])

        # C15: unit tokens ('mm', 'eV') never anchor edges of mined English glossary candidates
        segs = [
            {"id": "P001", "kind": "paragraph", "translate": True, "text": "Group A achieved 5 mm penetration depth in porous layers.", "sentences": ["Group A achieved 5 mm penetration depth in porous layers."]},
            {"id": "P002", "kind": "paragraph", "translate": True, "text": "Group B achieved 8 mm penetration depth in porous layers.", "sentences": ["Group B achieved 8 mm penetration depth in porous layers."]},
        ]
        cands = [c["term"].lower() for c in terms.mine_candidates(segs, limit=20, target_lang="zh")]
        self.assertNotIn("mm penetration depth", cands)
        self.assertIn("penetration depth", cands)

    def test_v150_e7_personal_audit_fixes(self):
        # E7a: adjacent duplicate-sentence catcher catches LLM fix_NN append glitches
        seg = {
            "id": "P020", "kind": "paragraph", "translate": True,
            "text": "Prompt-Engineering Defenses. These in-LLM approaches rely on instruction-following ability to override the injection, the capability that attackers exploit.",
            "sentences": [
                "Prompt-Engineering Defenses.",
                "These in-LLM approaches rely on instruction-following ability to override the injection, the capability that attackers exploit.",
            ],
        }
        dup_tr = ("提示工程防御。这些模型内方法依赖模型遵循指令的能力来压制注入，而攻击者恰恰利用了这种能力。"
                  "这里的模型内方法依赖 LLM 遵循指令的能力以压制注入，而攻击者正是利用了该能力。")
        ok_tr = "提示工程防御。这些 LLM 内部方法依赖模型遵循指令的能力来压制注入，而攻击者恰恰利用了这种能力。"
        r_dup = verify.check_segment(seg, dup_tr, None, "zh")
        r_ok = verify.check_segment(seg, ok_tr, None, "zh")
        self.assertTrue(any(i["kind"] == "duplicate_sentence" for i in r_dup["issues"]), r_dup["issues"])
        self.assertFalse(any(i["kind"] == "duplicate_sentence" for i in r_ok["issues"]), r_ok["issues"])

        # E7b: straight ASCII apostrophe in glossary matches typographic curly apostrophe in PDF text
        entries = [{"source": "user's query", "target": "用户查询", "avoid": [], "note": "", "origin": "agent"}]
        matcher = terms.Matcher(entries)
        hits = matcher.find("We maximize relevance to the user\u2019s query in retrieval.")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][1], 1)
        self.assertEqual(terms.norm_key("user\u2019s query"), terms.norm_key("user's query"))

        # E7c: 'minimum' translated as '最小'/'下限' must NOT emit bogus lower-bound warning
        self.assertEqual(invariants.negation_findings(
            "Each span reaches a minimum length of 50 characters.",
            "每个片段达到最小长度 50 字符。", "zh"), [])

        # E7d: ends_sentence does NOT treat trailing comma after abbreviation ('Hu et al.,') as sentence end
        import lt_text
        self.assertFalse(lt_text.ends_sentence("More recent detectors exploit signals (Hung et al., 2025; Hu et al.,"))
        self.assertFalse(lt_text.ends_sentence("For example, e.g.,"))
        self.assertTrue(lt_text.ends_sentence("Previous work studied this.\u00b2,\u00b3"))

    def test_v160_zh_to_en_units_polarity_and_en_to_zh_fold_respectively_and_top3(self):
        # Package 11: ZH->EN Chinese prose unit extraction and symbol mismatch detection
        s_nm = "该薄膜厚度约为 15 纳米，带隙为 0.13 电子伏，在 300 开尔文下测试。"
        t_nm_ok = "The film thickness is about 15 nm with a band gap of 0.13 eV tested at 300 K."
        t_nm_bad = "The film thickness is about 15 μm with a band gap of 0.13 meV tested at 300 °C."
        self.assertEqual(invariants.compare(invariants.extract(s_nm), t_nm_ok, (), s_nm, ()), [])
        f_bad = invariants.compare(invariants.extract(s_nm), t_nm_bad, (), s_nm, ())
        unit_msgs = [x["message"] for x in f_bad if x["kind"] == "unit"]
        self.assertGreaterEqual(len(unit_msgs), 3, f_bad)

        # Package 11: ZH->EN double-negation flip and hedge inflation
        f_dn = invariants.negation_findings(
            "我们无法排除界面电荷转移效应。", "We completely rule out interfacial charge transfer.", "en")
        self.assertTrue(any(x.get("cue") == "double_negation" for x in f_dn), f_dn)
        self.assertEqual(invariants.negation_findings(
            "我们无法排除界面电荷转移效应。", "We cannot rule out interfacial charge transfer.", "en"), [])

        f_hi = invariants.negation_findings(
            "这些结果可能提示存在弱耦合。", "These results conclusively prove strong coupling.", "en")
        self.assertTrue(any(x.get("cue") == "hedge_inflation" for x in f_hi), f_hi)
        self.assertEqual(invariants.negation_findings(
            "这些结果可能提示存在弱耦合。", "These results may suggest weak coupling.", "en"), [])

        # Package 4: EN->ZH fold-change ambiguity ('increased by 1.8-fold' -> '提高了 1.8 倍')
        f_fold_bad = invariants.negation_findings(
            "The sensitivity increased by 1.8-fold after coating.",
            "涂覆后灵敏度提高了 1.8 倍。", "zh")
        self.assertTrue(any(x.get("cue") == "fold_change" for x in f_fold_bad), f_fold_bad)
        self.assertEqual(invariants.negation_findings(
            "The sensitivity increased by 1.8-fold after coating.",
            "涂覆后灵敏度提高至 1.8 倍。", "zh"), [])

        # Package 4: EN->ZH 'respectively' reversed numeric order
        f_resp_bad = invariants.negation_findings(
            "Methanol and acetone achieved sensitivities of 12.5% and 84.3%, respectively.",
            "甲醇和丙酮的灵敏度分别为 84.3% 和 12.5%。", "zh")
        self.assertTrue(any(x.get("cue") == "respectively" and "顺序" in x.get("message", "") for x in f_resp_bad), f_resp_bad)
        self.assertEqual(invariants.negation_findings(
            "Methanol and acetone achieved sensitivities of 12.5% and 84.3%, respectively.",
            "甲醇和丙酮的灵敏度分别为 12.5% 和 84.3%。", "zh"), [])

        # Top-3 high-risk paragraph picker for blind back-translation
        segs = [
            {"id": "P001", "kind": "title", "section": "", "text": "Short Title", "protected": [], "flags": []},
            {"id": "P002", "kind": "paragraph", "section": "Abstract", "text": "We cannot rule out 1.8-fold gains of 12.5% and 84.3%, respectively.",
             "protected": ["1.8", "12.5%", "84.3%"], "flags": ["ocr_damaged"]},
            {"id": "P003", "kind": "paragraph", "section": "1 Intro", "text": "Simple background sentence.", "protected": [], "flags": []},
        ]
        rep = {"results": [
            {"id": "P001", "state": "ok", "issues": []},
            {"id": "P002", "state": "ok", "issues": [{"level": "warn", "kind": "logic", "message": "w"}]},
            {"id": "P003", "state": "ok", "issues": []},
        ]}
        top = verify.high_risk_paragraphs(segs, rep, 3)
        self.assertTrue(top and top[0]["id"] == "P002", top)


if __name__ == "__main__":
    unittest.main()
