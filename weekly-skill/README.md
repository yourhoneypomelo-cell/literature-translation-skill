# 科研文献翻译 Skill：术语锁定 · 段落对齐 · 译文核验

把一篇科研论文（或其中指定的章节、页、段落）译成可以逐段回查原文的双语对照结果。
Agent 负责定术语和翻译，脚本负责其余一切可以确定性完成的事：读原文、分段编号、锁术语、核验、组装结果。

本文是使用与方法说明。Agent 的操作步骤见 `SKILL.md`。

## 它解决什么问题

| 关注点 | 常见问题 | 本 Skill 的做法 |
| --- | --- | --- |
| 术语稳 | 同一术语在摘要、正文、题注里译名不一 | 术语表锁定后由脚本逐段检查；禁用译法自动回填为锁定译名；改译名时全篇已译段落同步替换 |
| 段落全 | 长文漏段、重复、错位；跨栏跨页的段落被截断 | 原文先被切成连续编号的段，跨栏跨页自动接续；每段必须有译文，缺一段都会被点名 |
| 关系准 | 数字、单位、公式、图表编号、文献引用在翻译中丢失或改动 | 每段的“保留项”在翻译前列给译者，翻译后逐项比对；否定、限定、因果等提示词缺失时提醒 |
| 可核验 | 译文无法指回原文，拿不准的地方被含混带过 | 每段带页码、所属小标题、句级对齐和译法依据；不确定项、未译段落、抽取限制全部如实列出 |

## 快速开始

### 在 Agent 中使用

把本目录放到 Agent 的 skill 目录下（目录名与 `SKILL.md` 中的 `name` 一致，即 `weekly-skill`），
然后把翻译任务交给 Agent。Agent 加载 Skill 后按 `SKILL.md` 的七步流程执行。

### 直接在命令行使用

```bash
# 1. 读原文、分段编号、列候选术语
python3 scripts/lt.py prepare --source paper.pdf --work ./work --output ./out --target zh

# 2. 编辑 ./work/glossary.txt，每行：原文术语 => 译名

# 3. 取一批原文；把译文写入它指定的文件；重复直到全部译完
python3 scripts/lt.py next --work ./work

# 4. 核验，按提示修正
python3 scripts/lt.py check --work ./work

# 5. 生成结果
python3 scripts/lt.py finalize --work ./work
```

完整可运行的例子见 `examples/minimal-example.md`。

## 依赖与安装

- Python 3.8 及以上，只用标准库。不需要安装步骤，不需要联网。
- 可选：PyMuPDF 或 poppler（`pdftotext`）用于 PDF，tesseract 用于扫描件。有哪个用哪个，
  实际采用的抽取方式写在结果的 `sources[].extraction` 中。
- 详见 `references/limits-and-maintenance.md`。

## 输入要求

| 输入 | 说明 |
| --- | --- |
| 原文 | PDF、DOCX、LaTeX、HTML、XML、Markdown、纯文本、JSON 段落列表，或 `case.json` 中的长文本字段 |
| `case.json`（可选） | 提供 `case_id` 和 `output_contract`。字段名不做假设，运行时读取 |
| `task.md`（可选） | 任务说明：翻译范围、目标语言等 |
| 术语表（可选） | TSV、CSV、JSON、Markdown 表格均可，文件名含 glossary 或“术语”即被识别，并作为不可更改的约束 |

评测环境中这些文件位于 `/input`；独立使用时用 `--input` 或 `--source` 指定。

## 方法

```text
原文 ──prepare──► 分段编号 P001…  ──► 候选术语 ──► Agent 定术语表 ──next──► 锁定
                      │                                                      │
                      │                              ┌────── 分批打印原文 ◄───┘
                      ▼                              ▼
                 保留项清单 ─────────────────► Agent 逐段翻译 ──► tr/batch_NN.txt
                                                     │
                 check：覆盖 · 术语 · 保留项 · 逻辑提示 · 残留 · 长度 · 句对齐
                                                     │ 修正 tr/fix_NN.txt（最多两轮）
                                                     ▼
                 finalize：按 output_contract 组装 result.json + 双语对照 + 核验报告
```

1. **抽取与分段**（`extract.py`、`segment.py`）。PDF 按坐标重建阅读顺序：先识别跨栏的整宽块，
   再左栏后右栏；按行距、缩进、字号和句末标点把行组成段；栏尾页尾被截断的段与续文接上；
   剔除页眉页脚页码并逐条记录；把标题、题注、公式、表格、图内文字、参考文献区分开。
2. **保留项**（`invariants.py`）。从每段原文抽出数字及单位、引用标记、图表公式章节编号、行内公式、
   链接、化学式与代号。翻译前列给译者，翻译后逐项比对。
3. **术语**（`terms.py`）。从缩写定义和高频短语中给出候选；案例术语表、种子术语表、Agent 的决定
   合并锁定；按“最长匹配”在每段原文中找术语，在译文中找锁定译名；禁用译法自动回填。
4. **分批翻译**（`lt.py next`）。按约 6000 字符一批，不拆段；每批带本批术语、上文衔接句和各段保留项。
   每次调用都重写一份合法的部分结果，任何时候中断都有据可查。
5. **核验**（`verify.py`、`align.py`）。逐段检查覆盖、术语、保留项、逻辑提示词、残留原文和长度比；
   用带锚点的长度动态规划做句级对齐。规则与阈值见 `references/verification-rules.md`。
6. **组装**（`assemble.py`）。读取 `output_contract`，按字段名和说明把内容填进每个字段；
   认不出的字段点名交给 Agent；状态、来源、不确定项、修改记录始终写入。

## 相对基础 Agent 新增的能力

| 能力 | 基础 Agent 通常的做法 | 本 Skill |
| --- | --- | --- |
| 段落编号与接续 | 整篇读入后凭上下文翻译，长文容易漏段 | 段号与原文一一对应，跨栏跨页接续，缺段必报 |
| 术语约束 | 把术语表写进提示，靠自觉 | 脚本逐段执行；禁用译法回填；改译名全篇同步 |
| 保留项保护 | 靠模型注意 | 翻译前列清单，翻译后逐项比对，丢一个报一个 |
| 段落与句子对齐 | 给出译文，或手工拼表 | 段落对、句级对齐、置信度自动生成 |
| 自检清单 | 自述“已检查” | 可复算的指标和逐条问题清单，区分“错误”与“待人工确认” |
| 契约与诚实状态 | 手写 JSON，字段易漏，状态常报“成功” | 契约字段逐个填写并报告；未译、未解决、读不出的都进入状态说明 |
| 预算内的稳定性 | 预算用尽时可能没有结果文件 | 第一步就保存部分结果，此后每步更新 |

## 输出

`result.json`、`bilingual.md`、`glossary.tsv`、`sentence_alignment.tsv`、`verification_report.md`。
字段说明见 `references/output-schema.md`，段号与对齐约定见 `references/alignment-conventions.md`。

## 适用场景与限制

适用：英译中（也支持中译英）的学术论文与技术文档，全文或指定范围；需要术语一致、可逐段回查的场合；
对已有译文做一致性与完整性核验。

不适用或需注意：其他语言对；版式极复杂的页面；公式和表格的内部内容（按原样保留，不翻译）；
文风润色（脚本不判断通顺与否）。完整清单见 `references/limits-and-maintenance.md`。

## 失败处理与自查

各类异常（没有文字层、扫描件模糊、公式表格为图片、参考文献无法解析、原文残缺、语言混杂、时间不够）的
处置见 `references/failure-handling.md`，文末有一份五条的自查清单。

## 题集与评分表

`eval/question-set.md` 是可复用的题集，`eval/scoring-sheet.tsv` 是对应的评分表，可直接用于别的论文和别的翻译方案。

`eval/EVALUATION.md` 记录了作者在本机做的一组对比试验：同一个 Agent 装与不装本 Skill，各自完成两篇论文的翻译任务，
并说明了度量方法、试验条件与平台环境的差别，以及还没有验证的事。它不是平台的评测结果。

## 复用到新学科

1. 把学科术语表存为文件名含 `glossary` 的 TSV 放进输入目录，或追加到 `resources/seed_glossary.tsv`。
2. 学科特有的单位、编号说法、小标题名称按 `references/limits-and-maintenance.md` 的“怎么改”一节追加。
3. 用 `eval/question-set.md` 选两三篇本学科论文跑一遍，按 `eval/scoring-sheet.tsv` 记分。

## 许可

MIT。
