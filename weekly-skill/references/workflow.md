# 命令参考

`scripts/lt.py` 的每条命令做什么、写哪些文件、接受哪些参数。所有命令都可重复运行，重复运行不会丢失已写的译文。

## 目录与状态

| 目录 | 默认 | 覆盖方式 | 内容 |
| --- | --- | --- | --- |
| 输入 | `/input` | `--input`、`LT_INPUT_DIR` | `case.json`、`task.md`、原文与术语表等材料 |
| 工作 | `/app/work` | `--work`、`LT_WORK_DIR` | 分段、术语表、译文批次、状态，以及供人阅读的报告 |
| 输出 | `/app/output` | `--output`、`LT_OUTPUT_DIR` | 只有 `result.json` |

`/input` 不存在时，脚本依次尝试当前目录（含 `case.json` 时）、`./input`。`/app` 不存在时，工作与输出目录
退到当前目录下的 `lt_work`、`lt_output`。目录不可写时脚本换到可写位置并在结果的限制中说明。

工作目录中的文件：

| 文件 | 由谁写 | 用途 |
| --- | --- | --- |
| `state.json` | 脚本 | 运行状态：起始时间、范围、批次、修改记录 |
| `segments.json` | 脚本 | 全部段落：段号、类型、页码、所属小标题、句子、保留项、是否翻译 |
| `source.md` | 脚本 | 供人和 Agent 查阅的原文分段清单 |
| `term_candidates.tsv` | 脚本 | 候选术语及出现次数、位置、建议译名 |
| `glossary.txt` | 脚本写模板，Agent 重写 | 术语表工作文件 |
| `glossary.lock.json` | 脚本 | 已锁定的术语表 |
| `tr/batch_NN.txt` | Agent | 各批译文 |
| `tr/fix_NN.txt` | Agent | 修正稿，后写的覆盖先写的；也可以只写 `@@ack` 等标注而不重写译文 |
| `tr/notes.txt` | Agent（可选） | 只含 `@@uncertain`、`@@note` 等标注的文件，`finalize` 之后补充说明时使用 |
| `extra_fields.json` | Agent（可选） | 脚本无法自动填写的契约字段 |
| `verification.json` | 脚本 | 最近一次核验的指标与问题清单 |
| `reports/` | 脚本（`finalize`） | 供人阅读的报告：`bilingual.md`、`glossary.tsv`、`sentence_alignment.tsv`、`verification_report.md` |

## prepare

读案例与材料，分段编号，列候选术语，保存第一份部分结果。

| 参数 | 含义 |
| --- | --- |
| `--source 路径` | 指定要翻译的文件。自动选择不对时使用 |
| `--target zh\|en` | 指定目标语言。任务未写明且推断不对时使用 |
| `--read-pages 1-12` | 只读取 PDF 的这些页。超长文档只需其中一部分时使用 |
| `--ocr`、`--no-ocr` | 强制 OCR、禁止 OCR |
| `--batch-chars N` | 每批原文字符数，默认 6000 |
| `--candidates N` | 候选术语条数，默认 40 |
| `--reset` | 重新生成术语表模板，覆盖 `glossary.txt` |

原文选择顺序：`case.json` 中键名含 paper、source、material 等且指向存在文件的字段；其次是输入目录中的
文档（PDF 优先，同类取最大者）；再次是 `case.json` 里的长文本字段。选择结果和其他候选都会打印出来。

目标语言判定顺序：`case.json` 的 `target_language` 等字段；任务说明中的措辞（“译为中文”“into English”）；
最后按原文语言取默认（非中文原文译为中文，中文原文译为英文）。判定依据写入结果。

## scope

限定翻译范围。不运行时范围是全部可译段落。多个条件同时给出时取交集。

| 参数 | 含义 |
| --- | --- |
| `--all` | 恢复为全部可译段落 |
| `--pages 2-4,7` | 按原文物理页 |
| `--ids P010-P040,P052` | 按段号 |
| `--sections "Title;Abstract;2;Conclusion"` | 按小标题文字、编号或角色（abstract、introduction、methods、results、discussion、conclusion）；`Title` 或“标题”只取论文标题本身 |
| `--first N` | 只取所选范围的前 N 段 |
| `--include P012`、`--exclude P044` | 追加或剔除个别段落 |
| `--add-kinds table,reference` | 把默认保留原文的类型纳入翻译：`table`、`reference`、`front_matter`、`figure_text`、`formula`、`code` |
| `--drop-kinds caption,footnote` | 把某类内容排除在翻译之外 |

按小标题选择时，编号小标题覆盖其下属小节，直到同级或更高级的小标题出现。

## next

1. 读取并锁定 `glossary.txt`（见 `glossary-format.md`）。
2. 核验已写入的译文，只提示新出现的错误。
3. 重写 `result.json`（状态为部分完成）。
4. 打印下一批待译原文：术语及其锁定译名、上文衔接句、每段的类型、页码、所属小标题和保留项。

某一批只写了一部分时，剩余段落会被再次打印，并指定一个新的文件名，已写内容不会被覆盖。

## import

核验一份已有的译文，而不是重新翻译：`lt.py import --file 译文路径`。

- 译文文件带 `@@ 段号` 标记时按段号导入。
- 不带标记时，译文按空行分段，再按顺序和长度与范围内的原文段落对齐。一段译文覆盖多段原文时，
  它被挂在第一段上，其余原文段报告为缺失，需要人工核对。
- 导入结果写在 `tr/batch_00_imported.txt`，可以直接编辑其中的段号来纠正对齐。
- 之后运行 `check` 和 `finalize`，得到与翻译流程相同的核验报告。

## check

对范围内全部译文做完整核验，打印指标和需要修正的段落。修正稿写入 `tr/fix_NN.txt`。
`--limit N` 控制列出的段落数，默认 30。两轮之后不再要求修正，剩余问题如实写入结果。

第一轮还会列出“待人工确认的提示”，至多 12 段，否定、限定、例外、上下限、比较和 respectively
这几类最容易对应误译的排在前面，其次是单位和术语次数。它们不算错误：确有问题的同样写入修正稿，
没有问题的不必处理。之后的轮次不再重复列出，全部提示始终保留在结果的 `verification.needs_human_review` 中。
已用时超过 560 秒时不列提示，直接指向 `finalize`。

## finalize

组装最终结果。任何阶段都可以运行；未译段落和未解决的错误会使状态成为“部分完成”。

- 输出目录里只写 `result.json`。它不缩进，每段文字只写一次（写法见 `output-schema.md`），输出里会报告它的大小。
- 供人阅读的四份报告写到工作目录的 `reports/`：`bilingual.md`（段落级双语对照）、`glossary.tsv`（术语表与
  一致性统计）、`sentence_alignment.tsv`（句级对齐，含每句原文与译文）、`verification_report.md`（核验报告）。
  它们的内容都能从 `result.json` 得到，所以不放进输出目录；需要一并交付时自行复制。

## status

打印当前状态、指标和下一步该运行的命令。

## 脱离评测环境使用

```bash
python3 scripts/lt.py prepare --source paper.pdf --work ./work --output ./out --target zh
python3 scripts/lt.py next --work ./work
# 把译文写入 ./work/tr/batch_01.txt 后重复 next，最后：
python3 scripts/lt.py check --work ./work
python3 scripts/lt.py finalize --work ./work
```

没有 `case.json` 时，`case_id` 取文件名，结果只含通用字段和 `skill_output`。
结果在 `./out/result.json`，便于阅读的双语对照在 `./work/reports/bilingual.md`。
