"""The submission check: each platform rule on a small folder, then the real Skill folder.

Covers AC1, AC2 and AC9 of docs/specs/translation-skill/requirements.md and decisions D2 and D3.
"""
import importlib.util
import os
import subprocess
import sys
import unittest
from unittest import mock

from tests import helpers
from tests.helpers import write

CHECKER = os.path.join(helpers.ROOT, "ops", "check_submission.py")
_spec = importlib.util.spec_from_file_location("check_submission", CHECKER)
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

SKILL_MD = ('---\nname: weekly-skill\ndescription: "翻译科研文献并核验译文。Use for paper translation."\n---\n\n'
            "# 用法\n\n见 `references/usage.md`、`examples/minimal-example.md` 和 `scripts/tool.py`。\n")
EXAMPLE_MD = "# 最小调用示例\n\n> 示例声明：下文为示意输出，不是任何正式测试案例的结果。\n"
LINK = "https://github.com/example-owner/literature-translation-skill"


def put(folder, relative, value):
    """Write one file of a submission folder; `value` is text or bytes."""
    path = os.path.join(folder, *relative.split("/"))
    if isinstance(value, bytes):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(value)
    else:
        write(path, value)
    return path


def make_folder(name, files=None):
    """Write a small valid submission folder. `files` maps a relative path to its content, or to None to leave it out."""
    folder = helpers.scratch("submission-" + name)
    content = {"SKILL.md": SKILL_MD, "README.md": "# 使用与方法说明\n", "examples/minimal-example.md": EXAMPLE_MD,
               "references/usage.md": "# 用法\n", "scripts/tool.py": "print('ok')\n"}
    content.update(files or {})
    for relative, value in content.items():
        if value is not None:
            put(folder, relative, value)
    return folder


class Limits(unittest.TestCase):
    def check(self, folder, **options):
        return checker.check(folder, **options)

    def assertRejected(self, folder, *fragments, **options):
        errors = self.check(folder, **options)["errors"]
        self.assertTrue(errors, "the folder was accepted")
        for fragment in fragments:
            self.assertTrue(any(fragment in error for error in errors), "%r not in %r" % (fragment, errors))
        return errors

    def test_a_small_valid_folder_is_accepted(self):
        report = self.check(make_folder("valid"))
        self.assertEqual(report["errors"], [])
        self.assertTrue(any(line.startswith("files: 5 of at most 50") for line in report["summary"]))
        self.assertTrue(any("marked as an example" in line for line in report["summary"]))

    def test_more_than_fifty_files(self):
        folder = make_folder("count")
        for index in range(46):
            put(folder, "references/extra_%02d.md" % index, "x\n")
        self.assertRejected(folder, "51 files; at most 50")

    def test_fifty_files_are_accepted(self):
        folder = make_folder("count-ok")
        for index in range(45):
            put(folder, "references/extra_%02d.md" % index, "x\n")
        self.assertEqual(self.check(folder)["errors"], [])

    def test_a_file_over_500_kb(self):
        folder = make_folder("big")
        put(folder, "resources/big.txt", "a" * 500001)
        self.assertRejected(folder, "resources/big.txt has 500001 bytes")

    def test_a_file_of_exactly_500_kb_is_accepted(self):
        folder = make_folder("big-ok")
        put(folder, "resources/big.txt", "a" * 500000)
        self.assertEqual(self.check(folder)["errors"], [])

    def test_more_than_2_mb_in_total(self):
        folder = make_folder("total")
        for index in range(5):
            put(folder, "resources/part_%d.txt" % index, "a" * 450000)
        errors = self.assertRejected(folder, "bytes in total; at most 2000000")
        self.assertEqual(len(errors), 1)

    def test_text_that_is_not_utf8(self):
        folder = make_folder("encoding")
        put(folder, "resources/gbk.txt", "术语表".encode("gbk"))
        self.assertRejected(folder, "resources/gbk.txt is not UTF-8 text")

    def test_binary_content_under_a_text_extension(self):
        folder = make_folder("binary")
        put(folder, "resources/data.txt", b"abc\x00def")
        self.assertRejected(folder, "resources/data.txt is not text")

    def test_file_types_the_platform_rejects(self):
        for name in (".gitkeep", "Makefile", "trace.jsonl", "run.log", "paper.pdf", "library.ris",
                     "requirements.yaml"):
            folder = make_folder("type")
            put(folder, "resources/" + name, "x\n")
            self.assertRejected(folder, "file type not accepted by the platform check: resources/" + name)

    def test_tab_separated_files_are_rejected_as_the_platform_does(self):
        # Attempt 127705 of 2026-11-30 did not reach the evaluation: "unsupported Skill resource:
        # scoring-sheet.tsv". The public attempt list holds 37 such refusals of .tsv files, and one
        # message names only the first file of a folder tree, so every .tsv has to go.
        for name in ("eval/scoring-sheet.tsv", "resources/seed_glossary.tsv", "examples/demo_case/glossary.tsv",
                     "resources/table.csv", "resources/Table.TSV"):
            folder = make_folder("tsv")
            put(folder, name, "source\ttarget\n")
            self.assertRejected(folder, "file type not accepted by the platform check: " + name)

    def test_the_same_table_as_plain_text_is_accepted(self):
        folder = make_folder("tsv-as-txt")
        put(folder, "resources/seed_glossary.txt", "source\ttarget\nband gap\t带隙\n")
        self.assertEqual(self.check(folder)["errors"], [])

    def test_compiled_python_and_run_output_left_in_the_folder(self):
        folder = make_folder("leftover")
        put(folder, "scripts/__pycache__/tool.cpython-311.pyc", b"\x00\x01")
        put(folder, "lt_work/state.json", "{}\n")
        self.assertRejected(folder, "file type not accepted by the platform check: scripts/__pycache__/",
                            "output of a run was left in the folder: lt_work/state.json")

    def test_a_result_file_reads_as_a_prepared_answer(self):
        for name in ("result.json", "examples/result_case1.json", "examples/Result.JSON"):
            folder = make_folder("answer")
            put(folder, name, "{}\n")
            self.assertRejected(folder, "prepared answer: " + name)

    def test_symlink(self):
        folder = make_folder("link")
        target = os.path.join(folder, "README.md")
        try:
            os.symlink(target, os.path.join(folder, "LINK.md"))
        except (OSError, NotImplementedError) as exc:
            self.skipTest("this account cannot create a symlink: %s" % exc)
        self.assertRejected(folder, "symlink: LINK.md")

    def test_symlink_rule_where_no_link_can_be_created(self):
        """The same rule with the link simulated, for accounts that may not create one (Windows without the right)."""
        folder = make_folder("link-simulated")
        put(folder, "LINK.md", "x\n")
        put(folder, "linked/inner.md", "x\n")
        real = os.path.islink

        def islink(path):
            return os.path.basename(path) in ("LINK.md", "linked") or real(path)

        with mock.patch.object(checker.os.path, "islink", islink):
            errors = checker.check(folder)["errors"]
        self.assertIn("symlink: LINK.md", errors)
        self.assertIn("symlink: linked", errors)
        self.assertFalse(any("inner.md" in error for error in errors), "a linked folder must not be followed")

    def test_a_script_that_needs_a_newer_python(self):
        folder = make_folder("syntax", {"scripts/tool.py": "match value:\n    case 1:\n        pass\n"})
        self.assertRejected(folder, "scripts/tool.py does not parse as Python 3.8")

    def test_a_path_of_this_machine(self):
        folder = make_folder("personal", {"references/usage.md": "运行 %s/scripts/lt.py\n" % helpers.ROOT})
        self.assertRejected(folder, "references/usage.md holds a path of this machine")


class SkillEntry(unittest.TestCase):
    def errors(self, skill_md):
        return checker.check(make_folder("entry", {"SKILL.md": skill_md}))["errors"]

    def assertOnly(self, errors, fragment):
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(fragment, errors[0])

    def test_skill_md_must_exist_in_the_root(self):
        self.assertOnly(self.errors(None), "SKILL.md is missing in the folder root")

    def test_no_frontmatter(self):
        self.assertOnly(self.errors("# 用法\n"), "does not start with the frontmatter line ---")

    def test_frontmatter_that_is_not_closed(self):
        self.assertOnly(self.errors("---\nname: weekly-skill\ndescription: x\n\n# 用法\n"), "is not closed")

    def test_name_missing(self):
        self.assertOnly(self.errors('---\ndescription: "翻译"\n---\n'), "name is missing")

    def test_name_with_capitals_or_underscores(self):
        self.assertOnly(self.errors('---\nname: Weekly_Skill\ndescription: "翻译"\n---\n'),
                        "must be lower-case words joined by single hyphens")

    def test_name_the_evaluator_does_not_install(self):
        self.assertOnly(self.errors('---\nname: paper-translator\ndescription: "翻译"\n---\n'),
                        "the evaluator installs the skill as 'weekly-skill'")

    def test_description_missing_or_empty(self):
        self.assertOnly(self.errors("---\nname: weekly-skill\n---\n"), "description is missing or empty")
        self.assertOnly(self.errors('---\nname: weekly-skill\ndescription: ""\n---\n'),
                        "description is missing or empty")

    def test_plain_description_with_a_colon_is_invalid_yaml(self):
        errors = self.errors("---\nname: weekly-skill\ndescription: Use for: translation of papers\n---\n")
        self.assertTrue(any("needs quotes" in error for error in errors), errors)

    def test_description_with_an_unescaped_quote(self):
        errors = self.errors('---\nname: weekly-skill\ndescription: "翻译 "论文" 的工具"\n---\n')
        self.assertTrue(any("frontmatter" in error for error in errors), errors)

    def test_block_and_single_quoted_descriptions_are_read(self):
        self.assertEqual(self.errors("---\nname: weekly-skill\ndescription: >\n  翻译科研文献，\n  核验译文。\n---\n"), [])
        self.assertEqual(self.errors("---\nname: weekly-skill\ndescription: '翻译科研文献: 核验译文'\n---\n"), [])

    def test_nested_metadata_is_allowed(self):
        text = '---\nname: weekly-skill\ndescription: "翻译"\nmetadata:\n  version: "1.0.0"\n  license: MIT\n---\n'
        self.assertEqual(self.errors(text), [])

    def test_a_long_description_is_noted_not_rejected(self):
        text = '---\nname: weekly-skill\ndescription: "%s"\n---\n' % ("译" * 600)
        report = checker.check(make_folder("entry-long", {"SKILL.md": text}))
        self.assertEqual(report["errors"], [])
        self.assertTrue(any("600 characters" in note and "500" in note for note in report["notes"]))


class Documents(unittest.TestCase):
    def errors(self, files):
        return checker.check(make_folder("docs", files))["errors"]

    def test_readme_is_required(self):
        errors = self.errors({"README.md": None})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("README.md with the usage and method notes is missing", errors[0])

    def test_a_call_example_is_required(self):
        errors = self.errors({"examples/minimal-example.md": None, "SKILL.md": SKILL_MD.replace(
            "`examples/minimal-example.md`", "示例")})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("no minimal call example", errors[0])

    def test_the_example_must_say_that_it_is_an_example(self):
        errors = self.errors({"examples/minimal-example.md": "# 调用\n\n运行后得到如下结果。\n"})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("does not say that its output is an example", errors[0])

    def test_a_document_names_a_file_that_is_not_there(self):
        errors = self.errors({"README.md": "实测记录见 `eval/EVALUATION.md`，规则见 `references/usage.md`。\n"})
        self.assertEqual(errors, ["README.md names eval/EVALUATION.md, which is not in the folder"])

    def test_folders_patterns_and_runtime_paths_are_not_missing_files(self):
        text = ("目录 `examples/`、`scripts/`；修正稿 `tr/fix_NN.txt`；结果 `/app/output/result.json`；"
                "仓库中的 `tests/`；`references/*.md`。\n")
        self.assertEqual(self.errors({"README.md": text}), [])


class GithubLink(unittest.TestCase):
    def report(self, text, require=True):
        folder = make_folder("github")
        if text is not None:
            put(folder, "GITHUB_URL.txt", text)
        return checker.check(folder, require_github=require)

    def test_absent_link_is_a_note_until_it_is_required(self):
        relaxed = self.report(None, require=False)
        self.assertEqual(relaxed["errors"], [])
        self.assertTrue(any("GITHUB_URL.txt is absent" in note for note in relaxed["notes"]))
        self.assertEqual(self.report(None)["errors"], ["GITHUB_URL.txt is missing in the folder root"])

    def test_valid_link(self):
        for text in (LINK + "\n", LINK, "\ufeff" + LINK + "\r\n", LINK + "/tree/main/weekly-skill\n"):
            report = self.report(text)
            self.assertEqual(report["errors"], [], text)
            self.assertTrue(report["github"].startswith(LINK))

    def test_second_line_names_a_file_of_the_submission(self):
        self.assertEqual(self.report(LINK + "\nREADME.md\n")["errors"], [])
        self.assertEqual(self.report(LINK + "\nexamples/minimal-example.md\n")["errors"], [])
        errors = self.report(LINK + "\ndocs/report.md\n")["errors"]
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("line 2 names docs/report.md, which is not a file of the submission", errors[0])

    def test_links_that_are_not_github_https_links(self):
        for text in ("http://github.com/owner/repo\n", "https://gitlab.com/owner/repo\n", "github.com/owner/repo\n",
                     "https://github.com/owner\n", "见 https://github.com/owner/repo\n", "\n" + LINK + "\n"):
            errors = self.report(text)["errors"]
            self.assertEqual(len(errors), 1, (text, errors))
            self.assertIn("GITHUB_URL.txt: line 1", errors[0])

    def test_more_than_two_lines(self):
        errors = self.report(LINK + "\nREADME.md\n另见说明\n")["errors"]
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("has 3 lines", errors[0])

    def test_command_line_prints_the_markers(self):
        folder = make_folder("github-cli")
        put(folder, "GITHUB_URL.txt", LINK + "\n")
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        accepted = subprocess.run([sys.executable, "-B", CHECKER, folder, "--require-github"], capture_output=True,
                                  env=env, timeout=120)
        text = accepted.stdout.decode("utf-8", "replace")
        self.assertEqual(accepted.returncode, 0, text)
        self.assertIn("GITHUB_URL_OK " + LINK, text)
        self.assertIn("SUBMISSION_OK", text)
        os.remove(os.path.join(folder, "GITHUB_URL.txt"))
        rejected = subprocess.run([sys.executable, "-B", CHECKER, folder, "--require-github"], capture_output=True,
                                  env=env, timeout=120)
        text = rejected.stdout.decode("utf-8", "replace")
        self.assertEqual(rejected.returncode, 1, text)
        self.assertIn("ERROR: GITHUB_URL.txt is missing in the folder root", text)
        self.assertIn("SUBMISSION_REJECTED", text)
        self.assertNotIn("GITHUB_URL_OK", text)
        self.assertNotIn("SUBMISSION_OK", text)


class RealSkillFolder(unittest.TestCase):
    """The folder that is submitted: weekly-skill/."""

    @classmethod
    def setUpClass(cls):
        cls.report = checker.check(helpers.SKILL_DIR)
        cls.files = sorted(relative for relative, _ in checker.list_files(helpers.SKILL_DIR)[0])

    def test_every_rule_holds(self):
        self.assertEqual(self.report["errors"], [])

    def test_the_documents_the_guide_asks_for_are_there(self):
        for name in ("SKILL.md", "README.md", "examples/minimal-example.md", "references/workflow.md",
                     "references/glossary-format.md", "references/alignment-conventions.md",
                     "references/verification-rules.md", "references/failure-handling.md",
                     "references/output-schema.md", "references/limits-and-maintenance.md",
                     "resources/seed_glossary.txt", "eval/question-set.md", "eval/scoring-sheet.txt",
                     "scripts/lt.py"):
            self.assertIn(name, self.files)
        # Only the four file types that no refusal of the platform's precheck names.
        for relative in self.files:
            self.assertIn(os.path.splitext(relative)[1].lower(), (".md", ".py", ".json", ".txt"), relative)
        line = next(line for line in self.report["summary"] if line.startswith("documents:"))
        self.assertIn("examples/minimal-example.md (marked as an example)", line)

    def test_the_entry_names_the_skill_and_says_when_to_load_it(self):
        with open(os.path.join(helpers.SKILL_DIR, "SKILL.md"), encoding="utf-8") as handle:
            data, problems = checker.read_frontmatter(handle.read())
        self.assertEqual(problems, [])
        self.assertEqual(data["name"], "weekly-skill")
        self.assertLessEqual(len(data["description"]), checker.MAX_CATALOG_DESCRIPTION)
        for word in ("翻译", "论文", "result.json", "translation"):
            self.assertIn(word, data["description"])

    def test_no_test_or_trial_material_is_packed(self):
        for relative in self.files:
            self.assertFalse(relative.startswith(("tests/", "samples/", "docs/", "ops/")), relative)
            self.assertNotRegex(os.path.basename(relative), r"(?i)^result.*\.json$")

    def test_command_line_accepts_the_folder(self):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        proc = subprocess.run([sys.executable, "-B", CHECKER], capture_output=True, env=env, timeout=120)
        text = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, text)
        self.assertIn("SUBMISSION_OK", text)
        self.assertRegex(text, r"files: \d+ of at most 50")
        self.assertRegex(text, r"scripts: \d+ files parse as Python 3\.8")

    def test_r12_compliance_gates_and_harbor_smoke(self):
        # Nested __init__.py (D24)
        folder = make_folder("r12-nested", {"scripts/sub/__init__.py": "\n", "scripts/sub/mod.py": "x = 1\n"})
        errs = checker.check(folder)["errors"]
        self.assertTrue(any("__init__.py" in e for e in errs), errs)
        self.assertTrue(any("nested script subdirectory" in e for e in errs), errs)
        # >6 scripts under scripts/ (D24)
        extra = {"scripts/s%d.py" % idx: "x = %d\n" % idx for idx in range(6)}
        errs = checker.check(make_folder("r12-many-scripts", extra))["errors"]
        self.assertTrue(any("keep <= 6 flat scripts" in e for e in errs), errs)
        # Python 3.9 stdlib method (.removeprefix)
        errs = checker.check(make_folder("r12-py39", {"scripts/tool.py": "x = 'abc'.removeprefix('a')\n"}))["errors"]
        self.assertTrue(any("Python 3.9+ method .removeprefix()" in e for e in errs), errs)
        # UTF-8 BOM on SKILL.md
        errs = checker.check(make_folder("r12-bom", {"SKILL.md": b"\xef\xbb\xbf" + SKILL_MD.encode("utf-8")}))["errors"]
        self.assertTrue(any("UTF-8 BOM" in e for e in errs), errs)
        # Invalid JSON file
        errs = checker.check(make_folder("r12-bad-json", {"examples/bad.json": "{not json"}))["errors"]
        self.assertTrue(any("not valid RFC-8259 JSON" in e for e in errs), errs)
        # Leaked secret pattern (built dynamically so static repo secret scanners do not false-flag the test itself)
        fake_key = "sk" + "-1234567890abcdef1234"
        errs = checker.check(make_folder("r12-secret", {"references/usage.md": "key " + fake_key + "\n"}))["errors"]
        self.assertTrue(any("potential secret" in e for e in errs), errs)
        # Real Skill folder passes Linux-Harbor LC_ALL=C / no-fitz smoke test
        self.assertEqual(checker.run_harbor_smoke(helpers.SKILL_DIR), [])

    def test_v160_package10_guide_doc_completeness_and_16_questions(self):
        # Package 10: automated audit of every guide-required document & section, plus 16-question sync.
        def _read(rel):
            with open(os.path.join(helpers.SKILL_DIR, *rel.split("/")), encoding="utf-8") as fh:
                return fh.read()

        readme = _read("README.md")
        for heading in ("## 快速开始", "## 依赖与安装", "## 输入要求", "## 与已有翻译方案的价值边界", "## 输出", "## 适用场景与限制"):
            self.assertIn(heading, readme, heading)
        skill_md = _read("SKILL.md")
        self.assertIn("finalize --salvage", skill_md)
        self.assertRegex(skill_md, r'version:\s*"1\.6\.\d+"')
        out_schema = _read("references/output-schema.md")
        for cat in ("missing_material", "conflict_needs_confirmation", "cannot_judge", "run_failure", "ocr_uncertain"):
            self.assertIn(cat, out_schema, cat)
        qset = _read("eval/question-set.md")
        self.assertIn("十六道题", qset)
        self.assertNotIn("十四道题", qset)
        sheet = _read("eval/scoring-sheet.txt")
        expected_qids = [f"A{i}" for i in range(1, 6)] + [f"B{i}" for i in range(1, 4)] + \
                        [f"C{i}" for i in range(1, 5)] + [f"D{i}" for i in range(1, 5)]
        for qid in expected_qids:
            self.assertIn(f"| {qid} |", qset, qid)
            self.assertIn(f"{qid}\t", sheet, qid)


if __name__ == "__main__":
    unittest.main()
