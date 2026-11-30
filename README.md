# 科研文献翻译 Skill（weekly-skill）

波尔挑战赛「阅读03｜文献翻译」的参赛 Skill。它让 Agent 把一篇科研论文（或其中指定的章节、页、段落）译成
**术语一致、段落不漏、数字与引用不变、每段都能回查原文**的双语对照结果。
面向 DeepSeek Harness，也可以单独在命令行里使用。

A Skill that lets an agent translate research papers with a locked glossary, numbered paragraphs,
checked numbers and citations, and a result that points back to the source. The documents are in Chinese.

## 它做什么

Agent 只做两件事：**定术语**和**逐段翻译**。其余可以确定性完成的事都交给脚本 `weekly-skill/scripts/lt.py`：

- 读原文（PDF、DOCX、LaTeX、HTML、Markdown、纯文本），按阅读顺序分段编号，跨栏跨页的段落自动接续；
- 锁定术语表，逐段检查译名，禁用译法自动回填；
- 翻译前列出每段的“保留项”（数字、单位、引用标记、图表公式编号、行内公式、链接），翻译后逐项比对；
- 生成句级对齐，区分“错误”和“待人工确认”；
- 读取 `case.json` 的 `output_contract`，按字段含义组装 `result.json`；
- 从第一步起每一步都保存一份合法的结果，任何时候中断都有据可查，未译和未解决的内容如实写入状态。

方法、输入输出和限制见 [`weekly-skill/README.md`](weekly-skill/README.md)，Agent 的操作步骤见
[`weekly-skill/SKILL.md`](weekly-skill/SKILL.md)。

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| `weekly-skill/` | 提交给平台的 Skill 本体：`SKILL.md`、`README.md`、`scripts/`、`references/`、`resources/`、`examples/`、`eval/` |
| `tests/` | 单元测试和端到端测试（`unittest`） |
| `samples/` | 测试用的两篇开放获取论文及出处 |
| `ops/check_submission.py` | 按平台的提交规则检查 Skill 目录 |
| `ops/run_trial.py`、`ops/trial_report.py`、`ops/trial_cases/` | 本地对比试验的工具和案例 |

## 快速开始

在 Agent 中使用：把 `weekly-skill/` 放进 Agent 的 skill 目录，然后把翻译任务交给 Agent。

直接在命令行使用：

```bash
# 1. 读原文、分段编号、列候选术语
python3 weekly-skill/scripts/lt.py prepare --source samples/arxiv-2611.34188v1.pdf --work .tmp/work --output .tmp/out --target zh

# 2. 编辑 .tmp/work/glossary.txt，每行：原文术语 => 译名

# 3. 取一批原文，把译文写入它指定的文件；重复直到全部译完
python3 weekly-skill/scripts/lt.py next --work .tmp/work

# 4. 核验，按提示修正
python3 weekly-skill/scripts/lt.py check --work .tmp/work

# 5. 生成结果：.tmp/out/result.json；双语对照、术语表、句级对齐和核验报告在 .tmp/work/reports/
python3 weekly-skill/scripts/lt.py finalize --work .tmp/work
```

完整可运行的例子见 [`weekly-skill/examples/minimal-example.md`](weekly-skill/examples/minimal-example.md)。

脚本只用 Python 标准库（3.8 及以上），不需要安装，不需要联网。
读 PDF 时会使用机器上已有的 PyMuPDF 或 poppler（`pdftotext`），扫描件会使用 tesseract，有哪个用哪个。

## 运行测试

```bash
python -B -m unittest discover -s tests -t .
python -B ops/check_submission.py
```

构造 PDF 测试夹具需要 PyMuPDF；机器上没有它、也没有 `pdftotext` 时，相关测试会被跳过。

## 本地对比试验

[`weekly-skill/eval/EVALUATION.md`](weekly-skill/eval/EVALUATION.md) 记录了一组对比试验：
同一个 Agent（DeepSeek Harness）装与不装本 Skill，各自完成两篇论文的翻译任务，预算为 900 秒和 64 次模型请求。

在 160 段的全文案例上，装 Skill 的三次运行都在预算内完成，160 段全部有译文；
不装 Skill 的一次在第 64 次请求时被终止，输出目录里没有 `result.json`。
在 21 段的章节案例上，两种条件都交出了结果，不装 Skill 的那次用了 61 次请求并且缺 `case_id`。

这是作者在自己机器上做的试验，每种条件只有 1 到 3 次运行，不是平台的评测结果。度量方法和局限写在该文件里。

## 许可

代码和文档采用 MIT 许可，见 [`LICENSE`](LICENSE)。

`samples/` 中的两篇论文不在 MIT 许可范围内：它们按 CC BY 4.0 发布，文件未作修改，作者与出处见
[`samples/README.md`](samples/README.md)。
