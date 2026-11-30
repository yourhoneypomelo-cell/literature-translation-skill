---
name: weekly-skill
description: "科研文献翻译与译文核验（英↔中）。凡任务要求翻译论文、文献或 PDF 的全文、章节、指定段落，或要求双语对照、术语表、译文核验、把结果写入 result.json 时，先加载本 Skill 再动手。配套脚本自动抽取原文并分段编号（跨页跨栏接续）、锁定术语并全篇回填、分批续译、核验数字/单位/公式/图表编号/文献引用、生成句级对齐，并按 case.json 的 output_contract 组装 /app/output/result.json。Use for any scientific paper or literature translation task: translate, bilingual alignment, glossary, translation QA."
metadata:
  version: "1.1.0"
  language: zh-CN
  license: MIT
---

# 科研文献翻译：术语锁定 · 段落对齐 · 译文核验

脚本负责“读原文、分段编号、锁术语、核验、组装结果”，你只做两件事：**定术语**和**逐段翻译**。
不要自己解析 PDF，不要手写 `result.json`，不要凭印象概括原文。

脚本入口（下文简称 `LT`）：

```bash
python3 /skills/weekly-skill/scripts/lt.py <命令>
```

若该路径不存在，把 `/skills/weekly-skill` 换成 skill 工具给出的 Base directory；若没有 `python3`，改用 `python`。
默认目录：输入 `/input`，工作 `/app/work`，输出 `/app/output`（可用 `--input --work --output` 覆盖）。

## 流程

每条命令的输出末尾都会写明“下一步”，照做即可。全程通常 10～25 次工具调用。
不需要先浏览 skill 目录、阅读 `references/` 或查看脚本源码：流程和文件格式以本文件与命令输出为准。

1. **读任务**：先读 `/input/task.md` 和 `/input/case.json`（尤其是 `output_contract` 与翻译范围）。实际文件是依据，标签和文件名不是。
2. **准备**：运行 `LT prepare`。脚本读原文、分段编号（P001…）、列出候选术语、报告输出契约各字段由谁填写，并立即保存一份“部分完成”的 `result.json`。
3. **限定范围**（任务只要求一部分时才需要）：
   `LT scope --pages 2-3`、`LT scope --ids P010-P040`、`LT scope --sections "Title;Abstract;2"`、`LT scope --first 20`。
   任务要求翻译表格正文、参考文献等默认保留原文的内容时：`LT scope --add-kinds table,reference`。
4. **定术语**：用 write 工具重写 `/app/work/glossary.txt`，每行一条：
   `原文术语 => 译名 | avoid: 禁用译法 | note: 依据`。
   案例自带的术语（标 `[case]`）译名不得改动；候选里不是术语的行删掉即可；不确定的术语宁可少列。
5. **分批翻译**：运行 `LT next`，它锁定术语表并打印一批原文。把这一批译文用 write 工具写入它指定的文件，然后再运行 `LT next` 取下一批（“写文件 + 运行 next”可放在同一轮回复里）。译文文件写法：

   ```text
   @@ P012
   这一段的完整译文……
   @@ P013
   下一段的完整译文……
   @@uncertain P013: “aging” 可指老化或时效，按材料语境译为“时效”
   ```
6. **核验与修正**：全部批次写完后运行 `LT check`。它列出两类段落：**需要修正的段落**（错误）和**待人工确认的提示**（不算错误，如否定、限定、单位、术语次数，却常对应真实的误译）。两类都对照原文核对，把确有问题的段落改正后的**整段**译文写入它指定的 `fix_NN.txt`（格式同上），再运行一次 `LT check`。错误确属误报的写一行 `@@ack 段号: 理由`；提示没有问题的不必处理。最多两轮。
7. **出结果**：运行 `LT finalize`。若它用 ★ 提示有契约字段需要你填写，把内容写进 `/app/work/extra_fields.json`（一个 JSON 对象，键为字段名；对象字段的成员写成 `字段.成员`）后再运行一次 `LT finalize`。任务说明要求、而契约没有列出的内容（如对某个问题的回答）也写进这个文件，它会进入结果顶层。`finalize` 生成的 `result.json` 已由脚本校验，不必再读取或逐项复核；想补充译注或存疑说明，把 `@@uncertain 段号: 说明` 逐行写入 `/app/work/tr/notes.txt` 后再运行一次 `LT finalize`。最后用两三句话向用户说明状态、产物路径和需要人工确认的要点。

任务是**核验或修改一份已有译文**时：`LT prepare` 后先定术语，再运行 `LT import --file <译文路径>` 把它对齐到原文段号，然后从第 6 步继续；`check` 列出的问题就是修改建议的依据。

## 翻译规则

1. **逐段全译**：一段原文对应一段译文。不合并、不拆段、不跳过、不概括、不添加原文没有的内容。
2. **术语**：术语表里的术语必须用表中译名，全篇一致；批次里标〔首现〕的术语在译名后括注原文一次，例如“氧化石墨烯（graphene oxide，GO）”。
3. **保留项原样**：每段标题行“保留项”列出的内容必须原样出现在译文中，包括数字、小数位、正负号、单位、变量与行内公式、化学式、缩写，以及文献引用标记（`[12]`、上标数字、`Smith et al., 2020`，作者姓名不译）。
4. **编号写法**：Fig. 2a → 图 2a；Table 1 → 表 1；Eq. (3) → 式 (3)；Section 3.2 → 第 3.2 节；Ref. 41 → 文献 41；标题编号照抄（“2.1 Methods” → “2.1 方法”）。
5. **逻辑关系**：否定、限定（only、at least、up to、unless）、因果、让步、respectively 的对应关系必须和原文一致，宁可句子长一点也不要丢。
6. **拿不准就标出来**：写 `@@uncertain 段号: 说明`，不要含混带过，不要编造。原文残缺或乱码的地方照实说明。
7. **不用管的部分**：行间公式、参考文献列表、作者与单位、图内文字由脚本原样保留并在结果中注明。

## 时间与预算

每条命令第一行都有用时提示，整场预算 900 秒、64 次模型请求、单次回复 16384 token。

- 一批一批地写，不要把多批译文塞进同一次回复。
- 看到 `⚠`：译完手头这一批就运行 `LT finalize`。
- 看到 `⛔`：立刻运行 `LT finalize`，不要再翻译。
- 任何时候中断，`/app/output/result.json` 都是一份如实标注“部分完成”的合法结果；未译段落和接手方法已写在其中。

## 异常处理

| 现象 | 处理 |
| --- | --- |
| prepare 报“原文未能读取”或选错了文件 | `LT prepare --source <原文路径>` |
| PDF 没有文字层（扫描件） | 脚本自动 OCR；提示“OCR 未完成”就再运行一次 `LT prepare`。没有 OCR 工具时结果为“无法判断”或“部分完成”，如实说明，不得补造内容 |
| 公式、表格是图片或抽取后错乱 | 保留原样，在 `@@uncertain` 中说明，以原件对应页为准 |
| 原文中英混排或已含译文 | 已是目标语言的段落脚本自动保留；其余照常翻译 |
| 任务没说目标语言 | 脚本按原文语言推断；不对时 `LT prepare --target zh` 或 `--target en` |
| 输出契约里有脚本不认识的字段 | 写入 `/app/work/extra_fields.json` 后再 `LT finalize` |
| 忘了进行到哪一步 | `LT status` |
| 脚本报内部错误 | 重试一次；仍失败则保留已有产物，在结果中如实写明失败环节 |
| `python3` 和 `python` 都不存在 | 按下面“脚本无法运行时”手工完成 |

细节见 `references/failure-handling.md`。

### 脚本无法运行时

不要放弃任务，按同一套约定手工完成，并如实说明：

1. 用环境里能用的工具读出原文，按原文顺序给每段编号 P001、P002……，逐段全译，翻译规则不变。
2. 先定术语表再翻译；译完逐段核对保留项（数字、单位、引用标记、图表公式编号）和否定、限定。
3. 手写 `/app/output/result.json`：`case_id`、`output_contract` 的每一个字段、`status`（成功、部分完成或无法判断，附原因）、`sources`（文件名与页码）、`uncertainty`、`change_records`；每段译文带段号和原文位置。
4. 在 `status` 的原因里写明“脚本未能运行，核验由人工完成”。

## 产物

`LT finalize` 在 `/app/output` 只写一个文件：

- `result.json`：`case_id`、`output_contract` 的全部字段、`status`、`sources`、`uncertainty`、`change_records`，以及 `skill_output`（指标、契约填充说明）。每个段落对带段号、位置、原文、译文、术语与保留项依据；句级对齐只写句号。文件不缩进，每段文字只写一次。

供人阅读的报告写在工作目录 `/app/work/reports/`：`bilingual.md`（段落级双语对照）、`glossary.tsv`（术语表与一致性统计）、`sentence_alignment.tsv`（句级对齐）、`verification_report.md`（核验报告与人工确认清单）。它们的内容都已在 `result.json` 里，除非任务说明点名要某个文件，不要再往 `/app/output` 复制或新建别的文件。

## 参考资料（按需阅读）

- `references/workflow.md`：各命令的参数与输出说明。
- `references/glossary-format.md`：术语表格式、锁定与回填规则。
- `references/alignment-conventions.md`：段号、句号、对齐与未译标注约定。
- `references/verification-rules.md`：核验项目、判定口径与指标定义。
- `references/failure-handling.md`：各类异常的处置。
- `references/output-schema.md`：`result.json` 字段与契约映射。
- `references/limits-and-maintenance.md`：限制、依赖与维护。
- `examples/minimal-example.md`：最小调用示例。
