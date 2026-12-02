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
| `weekly-skill/` | 提交给平台的 Skill 本体（`v1.6.1`）：`SKILL.md`、`README.md`、5 个扁平脚本（`scripts/lt.py`, `lt_text.py`, `lt_intake.py`, `lt_check.py`, `lt_output.py`）、`references/`、`resources/`、`examples/`、`eval/` |
| `tests/` | 单元测试和端到端测试（`unittest`，291 项用例） |
| `samples/` | 测试用的两篇开放获取论文及出处 |
| `ops/check_submission.py`、`ops/pre_submit_gate.py` | 按平台提交规则检查 Skill 目录、Python 3.8 运行时兼容性、密钥零泄露与 Linux Harbor 无 PyMuPDF 冒烟自检 |
| `ops/run_trial.py`、`ops/trial_report.py`、`ops/trial_cases/` | 本地跨模型对比试验的工具和案例 |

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

## 本地跨模型对比试验

[`weekly-skill/eval/EVALUATION.md`](weekly-skill/eval/EVALUATION.md) 记录了 7 个模型（覆盖高/中/低三档及多家对照模型：`deepseek-v4.1-flash`、`hy4-flash`、`qwen3.8-27b`、`z-ai/glm-5.3-flash`、`gpt-6-luna`、`inclusionai/ling-3.1-flash` 与 `deepseek-flash`）、共 26 轮的本地对比试验，所有运行均在 DeepSeek Harness 下采用统一预算（900 秒、64 次模型请求、单轮 16,384 输出 token）。

- 在 21 段的章节案例（`mine-sections`）上，所有单轮输出不超过 16,384 token 的模型加载 `v1.2.0` 后均达到 **100% 段落覆盖、100% 严格数字与引用保护、96.8% 缩略词保留、100% 术语一致、0 工具报错**；升级至 `v1.3.0` 后，高档（`deepseek-v4.1-flash`，190 s / 18 请求）与低档（`qwen3.8-27b`，451 s / 17 请求）均进一步达成 **100% 段落覆盖、100% 严格项、100% 缩略词与标识（31/31）、100% 术语、100% 非空译法依据与 0 错/0 警**；未装 Skill 的基线在各档模型均出现超时、耗尽 64 请求或漏段/缺 `case_id`。
- 在 18 页全文案例（`roks-full`，158 段，54 个行间公式）上，未装 Skill 的基线在 64 次请求耗尽时无 `result.json`；加载 `v1.2.0` 后，高档模型 43 请求内 100% 完成全部 158 段且严格项与术语均 100%，中/低档模型亦在预算内交付合法 `partial` 结果且已译段内部精度 100%。
- 升级至 `v1.4.0` 后，进一步补齐双向万/million 量级绑定、`case.json` 内联段落数组、跨句数值对调、推测拔高与双重否定、旋转 PDF 表头与无外框 Markdown 管道表、表头单元否定极性、`*_note` 契约防劫持、`uncertainty` 合并、中文作者年份正则与单位词术语去噪；在 4 陷阱 PDF 对抗回归（6 模型，含 `deepseek-v4.1-flash`、`hy4flash`、`qwen3.8-27b`、`z-ai/glm-5.3-flash`、`gpt-6-luna`、`inclusionai/ling-3.1-flash`）与已有 8 陷阱译稿修订、中译英内联数组原句摘录等实机场景中均达到 100% 覆盖与 0 工具报错。
- 升级至 `v1.5.0` 后，打通无 PyMuPDF（纯 `pdftotext-bbox`）Linux 容器下的 45° 旋转表头投影重构、图内文字防炸裂与 `et al.,` 跨页引文接续；补齐 QA 契约字段（`issues`/`revision_items`）防劫持与真实 `tables` 提供器、外部 `.csv`/`.tsv` 禁用列与 `terms.*` 自动加载、相邻重复句检测（`duplicate_sentence`）、弯/直撇号术语匹配归一化、顶刊多义词消歧，以及严格 RFC-8259 JSON（`allow_nan=False` + 占位符拦截 + Linux Harbor 冒烟校验门）。
- 升级至 `v1.6.1` 后，全面打通中文 PDF 第 1 页防误判前置信息与 `ZH→EN` 中文单位（`ZH_UNITS_MAP`）/双向双重否定/推测拔高核验、IEEE 罗马数字/字母标题与紧凑行结构表格默认翻译、OCR 残损与页尾截断阻塞 `partial` 诚实降级与 `[引用无法辨认]`/变量原样准则、QA `answer` 防劫持、五类规范 `uncertainty[].category`、Top-3 高风险段盲回译精校、`N-fold` 倍数歧义与 `respectively` 数值顺序核验、末批直通 `check` 与 `finalize --salvage` 紧急兜底；在未见 IEEE 全文金标（G1）取得 **38.23/40**（24 请求）、MINE 节选金标（G2）取得 **38.28/40**（14 请求）、未见扫描件 OCR 金标（G3）取得 **36.81/40**（`qwen3.8-27b` 取得 **34.75/40** 对基线 **0/40**）。

这是作者在自己机器上做的试验，不是平台的评测分数。度量方法和局限写在该文件里。

## 许可

代码和文档采用 MIT 许可，见 [`LICENSE`](LICENSE)。

`samples/` 中的两篇论文不在 MIT 许可范围内：它们按 CC BY 4.0 发布，文件未作修改，作者与出处见
[`samples/README.md`](samples/README.md)。
