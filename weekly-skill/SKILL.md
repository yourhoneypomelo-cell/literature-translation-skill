---
name: weekly-skill
description: "科研文献翻译与译文核验（英↔中）。凡任务要求翻译论文、文献（PDF/Markdown/case.json 段落）全文或节选，或要求双语对照、术语锁定、已有译稿核验修订、写入 result.json 时，务必先加载本 Skill。4 个扁平脚本自动完成抽取分段、术语回填、保留项/逻辑核验与契约组装。Use for scientific paper translation, bilingual alignment, glossary enforcement, and translation QA."
metadata:
  version: "1.6.1-lean4"
  language: zh-CN
  license: MIT
---

# 科研文献翻译（精简极速四脚本版）

脚本做确定性工作（抽取、分段、锁术语、核验、组装 `result.json`），你只做**定术语**与**逐段精译**。切勿手 parse PDF 或手写 `result.json`。

入口（简称 `LT`，若 `/skills/weekly-skill` 不存在请替换为 Base directory）：
```bash
python3 -B /skills/weekly-skill/scripts/lt.py <命令>
```

## 五步极速流程（目标 10～24 次工具调用）

1. **读任务并准备**：读 `/input/task.md` 与 `/input/case.json`（核对范围与 `output_contract`；材料与标签冲突时以真实文件为准并记存疑），直接跑 `LT prepare`（无需先浏览 skill 目录、读 `references/` 或看源码）。
2. **限定范围（如需）**：对照 `prepare` 打印的目录执行 `LT scope --pages ...` / `--sections "Title;Abstract;1;2"` / `--ids ...`。紧凑表格与文字表头默认翻译；全表翻译加 `--add-kinds table`。
3. **定术语并分批翻译**：重写 `/app/work/glossary.txt`（`原文 => 译名 | avoid: 禁用`，案例 `[case]` 译名不改，通用大写缩写如 LLM/RAG/SAW/MOF 保持缩写，生僻词勿强锁）。执行 `LT next` 取批（约 8000 字符/批），写译文至指定 `tr/batch_NN.txt`（格式 `@@ P001\n译文\n@@uncertain P001: 说明`），**写文件与跑下一条命令可合并在同一轮**；最后一批写完直通 `LT check`。
4. **核验与精校**：运行 `LT check`，先修所有错误与真实逻辑/倍比/单位警告，顺手复核 Top-3 高风险段，写入 `fix_01.txt`（用改好句替换原句，勿重复粘贴），再跑一次 `LT check`（至多两轮）。
5. **填问答并交付**：若 `check` 标出 `★ extra_fields.json`（如 `answer`/`key_findings`/`answer_summary`），**先填好直接结论 + 页码 + 段号 + 短引句**再运行 `LT finalize`（省一轮调用）。遇 `⛔` 或异常直接跑 `LT finalize --salvage` 保底。

## 核心翻译硬规则

1. **逐段全译**：严格 1 对 1，不合并、不拆段、不跳段、不概括、不臆造。
2. **术语与括注**：锁定术语全篇一致；英译中仅在正文 `〔首现〕` 括注一次原文/缩写，标题与后续位置不重复括注；中译英不加中文括注。
3. **保留项与变量原样**：数字、有效数字、量级（万/million）、正负号（`−`）、单位（中译英如 `15 纳米 → 15 nm`）、公式、引文（`[12]`、`Smith et al., 2020` 姓氏不译）与变量符号（`Pr`/`heff`/`S21` 严禁改下标）100% 守恒；Fig. 2a → 图 2a，Table 1 → 表 1，Eq. (3) → 式 (3)。
4. **逻辑、极性与学术文体**：否定、双重否定（`cannot rule out` → 无法排除，`无法排除` → `cannot rule out`）、限定（only/unless/at least/at most）、推测（may/suggest 不拔高为证明）、`respectively` 数值顺序、倍数（`increased by N-fold` 译为“提高至 N 倍 / 为原来的 N 倍”，避开歧义“提高了 N 倍”）、表头 `No/-free` 极性零反转；`(ours)` 译为“本文”，算法语境 `legitimate` 译“正常/可信”，减少生硬“被”字句。
5. **OCR 残缺诚实边界**：OCR 损坏上标引用标 `[引用无法辨认]`，损坏指数标 `10^[无法辨认]`，其余残缺标 `[无法辨认]` 并写 `@@uncertain`，页尾截断绝不补写，如实保持 `partial`。

已有译稿修订：`LT prepare` → 定术语 → `LT import --file <路径>` → `LT check`（仅报告真实写入 `fix_NN.txt` 的修改）。无 Python 时手工逐段编号翻译并输出合法 `result.json`。

产物：`/app/output/result.json`（单文件紧凑 RFC-8259 JSON）；供人阅读报告位于 `/app/work/reports/`。参考：`references/workflow.md`、`references/verification-rules.md`、`references/output-schema.md`、`examples/minimal-example.md`。
