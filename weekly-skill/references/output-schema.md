# 输出结构与契约映射

`/app/output/result.json` 里有什么，以及 `case.json` 的 `output_contract` 是怎样被填满的。

## 顶层结构

```text
result.json
├── case_id                 取自 case.json
├── <契约字段 1…N>          按 output_contract 的顺序，逐个填写
├── status                  运行状态（契约已有同名字段时以契约为准）
├── status_detail           契约要求 status 为字符串时，完整的状态对象放在这里
├── sources                 来源与抽取方式
├── uncertainty             不确定项
├── change_records          修改记录
└── skill_output            本 Skill 的全部产出与说明
```

`case_id`、`status`、`sources`、`uncertainty`、`change_records` 无论契约是否列出都会写入。
Agent 在 `extra_fields.json` 中给出的契约之外的字段也写在顶层。

## 写法：紧凑，每段文字只写一次

输出目录 `/app/output` 里只有 `result.json` 这一个文件。供人阅读的报告写在工作目录的 `reports/` 下
（见“供人阅读的报告”），不占输出目录。

- **不缩进**。顶层每个字段占一行，较长的列表每个条目占一行，所以一个段落的记录就是一行，仍可用按行的工具查找。
- **原文和译文各写一次**。段落对里有原文和译文；句级对齐只写句号，不重抄句子；定位只写位置，不摘抄原文。
- **同一份内容不给两个名字**。契约没有点名要“全文译文”时，译文只出现在段落对里；
  契约字段已经装了段落对、术语表或核验结果时，`skill_output` 里只写一句指向。
- 只有契约同时点名两种形式时才会重复，例如既要字符串的全文译文、又要段落对列表。

实测（同一批译文，1.0.0 与 1.1.0 各组装一次）：整篇论文 160 段的 `result.json` 由 566 KB 降到 362 KB，
输出目录由 5 个文件 882 KB 降到 1 个文件 362 KB；21 段的节选由 85 KB 降到 51 KB。

## 契约是怎么读的

脚本在 `case.json` 中查找名为 `output_contract`、`output_schema`、`contract`、`schema`、
`required_fields`、`expected_output` 等的字段（可在嵌套对象里），并接受下列形状：

没有找到这样的字段时，`result.json` 仍写入 `translation`（全文译文）、`paragraph_pairs`（段落对）、
`glossary`、`verification` 和 `source_locations`。`prepare` 会说明这一点。

| 形状 | 例子 |
| --- | --- |
| 字段名列表 | `["translation", "glossary"]` |
| 字段名到说明或类型的映射 | `{"translation": "string: 全文译文", "glossary": "array"}` |
| 对象列表 | `[{"name": "translation", "type": "string", "description": "…"}]` |
| JSON Schema | `{"type": "object", "properties": {…}, "required": […]}` |
| 字段名到示例值的映射 | `{"glossary": [{"term": "", "translation": ""}]}` |
| 在说明里写出条目的键 | `{"pairs": "list of {para_id, source, target}"}` |
| 对象字段及其成员 | `{"result": {"translated_text": "string", "term_table": "array"}}` |
| 列出取值的字段 | `{"status": {"type": "string", "enum": ["completed", "partial"]}}` |

找到的位置记在 `skill_output.contract.found_at`。没有找到可识别的契约字段列表时，仍输出上文列出的五个默认字段及通用字段。

## 契约字段是怎么填的

每个字段先按**字段名**匹配下表，名字匹配不上时再看**说明文字**。表中靠前的行优先。匹配结果在 `prepare`
的输出中逐个列出，也记在 `skill_output.contract.fields`。

| 字段名 | 填入的内容 |
| --- | --- |
| `case_id`、`input_id`、`id` | 案例标识 |
| 以 `status`、`state`、状态结尾 | 运行状态 |
| 以 `reason`、原因结尾 | 状态的原因与限制 |
| 以 `rate`、`ratio` 结尾 | 指标中的同名数值，如 `coverage_rate`；没有同名项时给全部指标 |
| `translator_notes`、`translation_notes`、译注 | Agent 写下的 `@@note`、`@@uncertain` 等标注 |
| `verification_summary`、`check_summary` | 一句话核验摘要 |
| 含 `untranslat`、`skipped`、未译、漏译 | 未译段落和按约定保留原文的段落，各带原因 |
| 含 `glossar`、`terminolog`、`term_table`、`term_pairs`、术语、词表，或就是 `terms` | 术语表 |
| 含 `uncertain`、`unresolved`、`needs_review`、`open_issues`、不确定、存疑、待确认，或就是 `issues`（非质检缺陷列表）、`warnings` | 不确定项（若 `issues` 说明文字明确要求译文错误/缺陷/修改建议，则留给 Agent 在 `extra_fields.json` 填写） |
| 含 `verif`、`check`、`qa`、`quality`、`validation`、核验、校验、自检 | 核验结果 |
| 含 `bilingual`、`align`、`parallel`、对照、双语、段落，或以 `pairs`、`segments`、`paragraphs` 结尾 | 段落对列表 |
| 含 `translat`、译文、翻译、`target_text` | 全文译文；类型为数组时给段落对列表，为对象时给 `{"paragraphs": 段落对列表}` |
| 含 `evidence`、`locat`、`anchor`、证据、定位、依据 | 逐段的原文定位：段号、文件、页码、所属小标题、类型、状态（若契约条目含摘录/引文字段或说明文字明确要求原文摘录，则附逐字 `excerpt`） |
| 以 `source(s)` 结尾，或含 `provenance`、来源、出处 | 来源文件与抽取方式 |
| `change_records`、`changelog`、`revision_history`、`edit_history`、`history`、修改记录、变更记录、修订记录 | 修改记录（自定义修订清单如 `revision_items` 留给 Agent 填写） |
| 含 `limit`、`caveat`、`boundar`、`known_issues`、限制、边界、局限 | 限制清单 |
| 含 `metric`、`statistic`、`coverage`、指标、统计 | 指标 |
| 含 `formula`、`equation`、公式 | 行间公式清单 |
| 含 `citation`、引用 | 各段引用标记的数量与保留数 |
| `references`、`bibliography`、参考文献 | 参考文献条目 |
| `tables`、`translated_tables`、表格列表、译表 | 已译/保留的表格段落列表（原文、译文、位置、状态） |
| 含 `caption`、`figure`、题注、图注、表注、图表 | 图表题注的原文和译文 |
| 含 `lang`、语言 | 源语言与目标语言；名字里有 `target` 或 `source` 时只给那一个 |
| `title`、标题 | 标题的原文和译文 |
| 含 `artifact`、`attachment`、`output_files`、产物、文件，或以 `files` 结尾 | `result.json` 与各报告的路径 |
| 含 `elapsed`、`duration`、`runtime`、耗时 | 用时（秒） |
| 含 `method`、`workflow`、`approach`、方法、流程 | 方法说明 |
| `notes`、`run_summary`、含 `remark`、`comment`、备注、说明 | 一句话运行摘要 |
| `result`、`answer`、`output`、`deliverable`、`main_result`、`final_answer`、结果、答案、输出、主要结果 | 主结果：段落对列表（原文与译文）、术语表和核验摘要 |

三点约定：

- **只说“结果”的名字最后才匹配，且问答型 `answer` 不被译文劫持**。`result`、`output` 等通用名字先看说明文字：说明里写了“双语对照”就给段落对列表，写了“译文”就给全文译文，都没写才给上表最后一行的主结果。主结果的类型为字符串时给双语对照文本，为数组时给段落对列表。**当 `answer`（或 `final_answer`/`回答`）的说明文字包含问答线索（如“回答”“问题”“question”“explain”），或同一契约中已经存在独立的主译文/双语字段（如 `result`/`translation`/`bilingual`）时，脚本不把 `main_result` 填入 `answer`，而是将其留给 Agent 在 `extra_fields.json` 中结合原文页码与段号作答**。
- **需要读懂论文才能写的字段留给 Agent**。名字以 `summary`、`abstract`、`conclusion`、`findings`、
  `recommendation`、`score`、`rating`、`count`、摘要、总结、结论、评分结尾的字段，脚本不填
  （上表列出的 `verification_summary`、`check_summary`、`run_summary` 除外）。
- **运行状态用契约的说法**。契约列出取值时（`enum`，或说明里用 `/`、`|` 分隔的几个词），状态写成其中
  对应的那个词，例如 `completed`、`部分完成`、`unable_to_judge`。契约里没有对应的词时仍写
  `success`、`partial`、`cannot_judge`、`refused`。

契约写明类型时，值被整理成该类型：要字符串就给文本，要数组就给列表，要对象就给映射。

### 条目的键

契约给出了列表条目的键时，每个条目按契约的键来写，契约的键排在前面：

```json
"output_contract": {"paragraphs": [{"para_id": "", "source_text": "", "target_text": "", "page": 0}]}
```

```json
"paragraphs": [{"para_id": "P003", "source_text": "原文……", "target_text": "译文……", "page": 2,
                "kind": "paragraph", "location": "p.2, § Abstract", "state": "translated", "basis": {…}}]
```

已经写进契约键的内容不再用脚本自己的键重复一遍（上例没有 `id`、`source`、`translation`），其余的键照常保留。
键名是语言代码时按语言取值：英译中时 `en` 是原文、`zh` 是译文。契约的键里脚本认不出的写成 `null`。

| 条目类型 | 认得的键名（举例） |
| --- | --- |
| 段落对 | `id`、`para_id`、`index`、段号；`source`、`src`、`original`、原文；`target`、`tgt`、`translation`、译文；`page`；`location`；`note`、`basis`、依据；`sentences`；`terms`；`checks`；`confidence`；`kind`；`state` |
| 术语 | `term`、`source`、原文；`target`、`translation`、译名；`note`；`avoid`；`count`；`origin` |
| 定位 | `id`、`para_id`；`file`；`page`；`location`、`section`；`quote`、`excerpt`、`text`（契约点名这类键时才摘抄原文开头，至多 120 字符） |
| 不确定项 | `id`、`paragraph`；`type`；`text`、`message`、`description` |
| 修改记录 | `time`；`action`、`type`；`detail`、`description`、`change` |

### 对象字段的成员

契约给出了对象字段的成员时，每个成员按自己的名字匹配上表：

```json
"output_contract": {"package": {"translated_text": "string", "term_table": "array", "reviewer_summary": "string"}}
```

`translated_text` 填全文译文，`term_table` 填术语表，`reviewer_summary` 脚本不填。对象字段本身的名字
认得出时（例如 `result`），脚本原有的内容里没有被成员带走的部分也一并保留。

### 留给 Agent 的字段

匹配不上的字段不会被省略。它先以 `{"status": "not_provided", "reason": …}` 占位（对象字段里认不出的成员写成
`null`），并在 `prepare` 和 `finalize` 的输出中用 ★ 标出。Agent 把内容写进 `/app/work/extra_fields.json`
后重新 `finalize`：

```json
{
  "answer_summary": "本文提出……（依据 P005、P017）",
  "package.reviewer_summary": "术语一致，数字已逐段核对。",
  "reviewer_note": "……"
}
```

- 键是契约字段名时，它的值优先于脚本的自动填写，所以 Agent 也可以用它覆盖任何一个契约字段。
- 键写成 `字段.成员` 时，只填对象字段里的那一个成员。
- 键不在契约里时，作为新字段写在结果顶层，并记在 `skill_output.contract.added_by_agent`。任务说明要求了
  契约没有列出的内容，或案例根本没有契约时，用这种方式补充。
- `case_id`、`skill_output`、`status_detail` 不接受覆盖；契约没有列出 `status`、`sources`、`uncertainty`、
  `change_records` 时，这四项也只由脚本如实生成。被拒绝的键记在 `skill_output.contract.ignored_agent_keys`，
  并在 `finalize` 的输出中说明。

## 段落对

```json
{
  "id": "P007",
  "kind": "paragraph",
  "location": "p.1, § 1 Introduction",
  "page": 1,
  "state": "translated",
  "source": "原文……",
  "translation": "译文……",
  "basis": {
    "terms": ["retrieved context → 检索上下文"],
    "protected": "11/11: Lewis et al., 2020 · …",
    "translator_notes": ["…"],
    "source_joined": ["原文此段跨第 2 页至第 3 页，已接续为一段"]
  },
  "sentences": {"source": 4, "target": 3, "map": "1=1 2-3=2 4=3", "confidence": "high"},
  "checks": [{"level": "warn", "kind": "logic", "message": "…"}],
  "flags": ["joined_across_pages"]
}
```

在文件里一个段落对占一行。`state`、`kind`、`flags` 的取值和 `basis`、`sentences` 的读法见
`alignment-conventions.md`。保留原文的段带 `reason`。

## 术语表条目

```json
{"source": "graphene oxide", "target": "氧化石墨烯", "origin": "case", "note": "", "avoid": ["石墨烯氧化物"],
 "source_occurrences": 12, "paragraphs": 9, "paragraphs_consistent": 9, "backfilled": 1, "first_paragraph": "P003"}
```

## 核验

```json
{
  "method": "核验方法的一句话说明",
  "metrics": {"coverage_rate": 1.0, "term_consistency_rate": 1.0, "protected_rate": 1.0, "errors": 0, "warnings": 3},
  "errors": [{"id": "P012", "kind": "number", "message": "数字 37.8 缺失或被改动", "token": "37.8%"}],
  "needs_human_review": [{"id": "P009", "kind": "logic", "message": "…", "token": "unless"}],
  "unknown_ids_in_translation": [],
  "dropped_from_source": [{"page": 2, "text": "…", "reason": "页码"}]
}
```

指标的定义见 `verification-rules.md`。

## 状态、来源、不确定项、修改记录

```json
"status": {"state": "partial", "label": "部分完成", "reason": "翻译范围内 40 段中已译 31 段，其余未译",
           "limits": ["…"], "handover": "未译段落：P032、…。接手方式：运行 …"},
"sources": [{"file": "paper.pdf", "type": "pdf", "pages": 14, "bytes": 463997, "sha256": "…",
             "extraction": {"method": "pymupdf", "attempts": [{"method": "pymupdf", "ok": true}],
                            "text_layer": {"chars": 59463, "chars_per_page": 4247.4, "scanned_pages": []},
                            "warnings": []},
             "paragraphs": 218, "location_scheme": "段号、页码与句号的编排说明"}],
"uncertainty": [{"id": "P017", "type": "translator", "text": "…"},
                {"id": null, "type": "extraction", "text": "6 处行间公式按版面抽取的文字原样保留……"},
                {"id": "P012", "type": "unresolved_check", "text": "数字 37.8 缺失或被改动 [37.8%]"}],
"change_records": [{"time": "04:42:09", "elapsed_s": 144, "action": "glossary_lock", "detail": "锁定术语 10 条"},
                   {"time": "04:45:39", "elapsed_s": null, "action": "revision", "detail": "fix_01.txt 重写了 P005 的译文"}]
```

| `uncertainty[].type` | `category`（五类规范分类） | 来源 |
| --- | --- | --- |
| `translator` | `conflict_needs_confirmation`（OCR 语境为 `ocr_uncertain`） | Agent 写的 `@@uncertain` |
| `skipped` | `missing_material` | Agent 写的 `@@skip` |
| `extraction` | `ocr_uncertain`（OCR/乱码/截断）或 `missing_material`（图片表格/越界范围）或 `run_failure`（工具缺失） | 抽取阶段的限制：OCR 残损、页尾截断、无文字层、公式与密集数值表保留原文、疑似纯图片表格、页码/章节越界 |
| `convention` | `missing_material` | 按惯例保留原文的内容，如参考文献 |
| `unresolved_check` | `conflict_needs_confirmation` | 未解决的核验错误 |
| `unfilled_contract` | `missing_material` | 输出契约中有必填字段尚未由 Agent 在 `extra_fields.json` 补齐（此时 `status` 自动保持 `partial`） |
| `material_conflict` | `conflict_needs_confirmation` | `case.json` 中的语种等元数据标签与实际原文内容存在直接冲突 |
| `cannot_judge` / `run_failure` | `cannot_judge` / `run_failure` | 无法读取有效正文或执行阶段异常兜底（如 `finalize --salvage`） |

> 注：每条 `uncertainty` 均同时保留原有 `type` 与新增的五类规范 `category`（`missing_material`、`conflict_needs_confirmation`、`cannot_judge`、`run_failure`、`ocr_uncertain`）。当扫描件存在 `ocr_damaged` / `ends_mid_sentence` 或指定 `scope` 页码/章节越界时，`status` 自动保持 `partial` 并在 `limits` 中列出具体原因。

| `change_records[].action` | 含义 |
| --- | --- |
| `prepare`、`scope` | 读取原文、设定范围 |
| `glossary_lock`、`glossary_change` | 锁定术语表、锁定后改译名并回填 |
| `glossary_backfill` | 脚本把禁用译法替换为锁定译名 |
| `check` | 一轮核验的错误数和待确认数 |
| `revision` | 某个修正文件重写了哪些段 |
| `finalize` | 组装最终结果 |

## skill_output

| 键 | 内容 |
| --- | --- |
| `skill` | 名称与版本 |
| `task` | 源语言、目标语言及判定依据、翻译范围、原文总段数、结果中的段数、范围前后的段数 |
| `contract` | 契约位置；每个字段的填写方式（脚本、Agent、未填）和仍缺的成员；Agent 在契约之外添加的字段；未被采用的键 |
| `paragraphs`、`glossary`、`verification` | 契约没有对应字段时，完整内容放在这里；已有对应字段时这里只写指向 |
| `metrics` | 指标 |
| `timing` | 用时和脚本调用次数 |
| `files` | 输出目录中的文件，即 `result.json` 的路径 |
| `reports` | 工作目录 `reports/` 下各报告的路径 |

## 供人阅读的报告

`finalize` 把它们写在工作目录的 `reports/` 下（默认 `/app/work/reports/`），不写进输出目录。
内容与 `result.json` 一致，只是换成便于人读的形式；需要随结果一起交付时自行复制。

| 文件 | 内容 |
| --- | --- |
| `bilingual.md` | 逐段的原文、译文、术语、保留项、译注和核验提示 |
| `glossary.tsv` | 术语表与一致性统计 |
| `sentence_alignment.tsv` | 段号、原文句号、译文句号、置信度、原文句、译文句（句子原文只在这里列出） |
| `verification_report.md` | 指标表、未解决错误、人工确认清单、不确定项、剔除内容、修改记录 |
