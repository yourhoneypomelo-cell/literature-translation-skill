# 最小调用示例

用随 Skill 附带的演示案例，把从原文到双语对照的整条流程走一遍。

> **示例声明**：`examples/demo_case/` 中的原文、任务和术语表由本 Skill 的作者编写，只用于演示接口。
> 下文的输出均为**示意输出**，不是任何正式测试案例的结果，也不是预先准备的答案。

## 输入

| 文件 | 内容 |
| --- | --- |
| `examples/demo_case/case.json` | `case_id`、材料路径和 `output_contract`（8 个字段） |
| `examples/demo_case/task.md` | 任务：把 `source.md` 全文译成中文，输出段落级双语对照 |
| `examples/demo_case/source.md` | 一篇约 200 词的英文短文：标题、摘要、引言、方法、公式、表格、题注、参考文献 |
| `examples/demo_case/glossary.txt` | 案例给定的两条术语（制表符分隔的文本） |
| `examples/demo_translation.txt` | 一份示例译文，供没有 Agent 时演示核验与组装 |

## 调用

在 Skill 目录下执行。评测环境中不需要 `--input --work --output`，脚本默认使用 `/input`、`/app/work`、`/app/output`。

```bash
D="--input examples/demo_case --work /tmp/lt_demo/work --output /tmp/lt_demo/out"

# 1. 准备：读案例与原文，分段编号，列候选术语，保存部分结果
python3 scripts/lt.py prepare $D

# 2. 定术语：重写术语表（案例术语不可改；候选术语给出译名）
cat > /tmp/lt_demo/work/glossary.txt <<'EOF'
graphene oxide => 氧化石墨烯
reverse osmosis => 反渗透
water flux => 水通量
permeate volume => 渗透液体积
desalination => 海水淡化
EOF

# 3. 取第 1 批原文（同时锁定术语表）
python3 scripts/lt.py next $D

# 4. 写译文。Agent 在这里逐段翻译；演示时直接用示例译文
cp examples/demo_translation.txt /tmp/lt_demo/work/tr/batch_01.txt

# 5. 核验
python3 scripts/lt.py check $D

# 6. 出结果
python3 scripts/lt.py finalize $D
```

## 示意输出

### prepare（节选）

```text
[lt 1.6.1] prepare 完成，用时 0.3 秒。⏱ 已用时约 40 秒 / 预算 900 秒。
案例：case_id = demo-translation-example（来源：case.json 字段 case_id）
输出契约（8 个字段，位置 $.output_contract）：
  - translation [string] → 脚本自动填充（translation）
  - bilingual_alignment [array] → 脚本自动填充（pairs）
  …
原文：source.md（md，抽取方式 markdown）
分段：共 15 段（小标题 4、正文 4、参考文献 3[保留原文]、标题 1、公式 1[保留原文]、表格 1、图表题注 1）
语言：en → zh（依据：任务说明中的措辞）
翻译范围：全部可译段落，共 11 段、约 980 字符，分 1 批。
术语：案例术语表 2 条；候选 3 条已写入 …/glossary.txt（其中种子表给出建议译名 1 条）。
  候选（出现次数）：water flux(2) · permeate volume(2) · desalination(2)→海水淡化
已保存部分结果：…/result.json（状态：部分完成）
```

### next（节选）

```text
[lt] next：已译 0/11 段。⏱ 已用时约 41 秒 / 预算 900 秒。
术语表已锁定 5 条（案例 2，种子 1，本次确定 2）。
===== 第 1/1 批（11 段，约 980 字符）→ 用 write 工具写入 …/tr/batch_01.txt =====
术语（必须照用；标〔首现〕的在译名后括注原文一次）：desalination → 海水淡化〔首现〕；graphene oxide → 氧化石墨烯〔首现〕；…

@@ P003 〔正文 §Abstract〕 保留项: [1, 2] · Fig. 2a · 97.3% · 5 bar · 12.5 L m⁻² h⁻¹ · 3
Graphene oxide (GO) membranes reject 97.3% of NaCl at 5 bar [1, 2]. The water flux reaches …
```

### check 与 finalize（节选）

```text
[lt] check 第 1 轮。⏱ 已用时约 42 秒 / 预算 900 秒。
状态: 成功（范围内 11 段全部翻译，核验无未解决错误）。段落覆盖 11/11（100.0%）；术语一致 11/11（100.0%）；
保留项（数字、引用、图表公式编号） 25/25（100.0%）；句对齐 100.0%；未解决错误 0；待人工确认 0。
下一步运行：python3 "…/scripts/lt.py" finalize

[lt] finalize 完成。⏱ 已用时约 42 秒 / 预算 900 秒。
输出文件（输出目录只放这一个）：
  /tmp/lt_demo/out/result.json — 结构化结果（含 case_id 与全部契约字段），12 KB
供人阅读的报告（在工作目录 /tmp/lt_demo/work/reports，不属于提交产物）：
  bilingual.md — 段落级双语对照，含译法依据与核验提示
  glossary.tsv — 锁定术语表与一致性统计
  sentence_alignment.tsv — 句级对齐表（含每句原文与译文）
  verification_report.md — 核验报告与人工确认清单
契约字段：translation←translation；bilingual_alignment←pairs；glossary←glossary；…
result.json 已由脚本生成并校验（JSON 合法、case_id 与契约字段齐全），不必再读取或复核。
```

### result.json（示意，已删节）

实际文件不缩进：顶层每个字段一行，每个段落对一行。下面为了便于阅读加了换行和缩进。

```json
{
  "case_id": "demo-translation-example",
  "translation": "用于海水淡化的氧化石墨烯膜\n\n摘要\n\n氧化石墨烯（graphene oxide，GO）膜在 5 bar 下……",
  "bilingual_alignment": [
    {
      "id": "P003",
      "kind": "paragraph",
      "location": "§ Abstract",
      "state": "translated",
      "source": "Graphene oxide (GO) membranes reject 97.3% of NaCl at 5 bar [1, 2]. …",
      "translation": "氧化石墨烯（graphene oxide，GO）膜在 5 bar 下对 NaCl 的截留率为 97.3% [1, 2]。……",
      "basis": {
        "terms": ["graphene oxide → 氧化石墨烯", "water flux → 水通量"],
        "protected": "6/6: [1, 2] · Fig. 2a · 97.3% · 5 bar · 12.5 L m⁻² h⁻¹ · 3"
      },
      "sentences": {"source": 3, "target": 3, "map": "1=1 2=2 3=3", "confidence": "high"}
    },
    {"id": "P008", "kind": "formula", "state": "kept_as_source", "reason": "行间公式，原样保留",
     "source": "$$ J = V / (A t) $$", "translation": "$$ J = V / (A t) $$"}
  ],
  "glossary": [{"source": "graphene oxide", "target": "氧化石墨烯", "origin": "case",
                "source_occurrences": 4, "paragraphs": 3, "paragraphs_consistent": 3, "first_paragraph": "P001"}],
  "verification": {"metrics": {"coverage_rate": 1.0, "term_consistency_rate": 1.0, "protected_rate": 1.0,
                               "errors": 0, "warnings": 0},
                   "errors": [], "needs_human_review": []},
  "status": "success",
  "status_detail": {"state": "success", "label": "成功", "reason": "范围内 11 段全部翻译，核验无未解决错误",
                    "limits": [], "handover": ""},
  "sources": [{"file": "source.md", "type": "md", "extraction": {"method": "markdown"}, "paragraphs": 15},
              {"file": "glossary.txt", "type": "glossary", "entries": 2}],
  "uncertainty": [{"id": null, "type": "convention", "text": "参考文献列表 3 条按学术惯例保留原文，未翻译。"},
                  {"id": "P003", "type": "translator", "text": "“cross-linked” 译作“交联”；原文未说明交联剂"}],
  "change_records": [{"action": "prepare", "detail": "读取 source.md（抽取方式 markdown）；分段编号 15 段，剔除页眉页脚等 0 处"},
                     {"action": "glossary_lock", "detail": "锁定术语 5 条"},
                     {"action": "check", "detail": "第 1 轮核验：错误 0 处，待人工确认 0 处"},
                     {"action": "finalize", "detail": "组装最终结果"}],
  "skill_output": {"skill": {"name": "weekly-skill", "version": "1.6.1"}, "metrics": {"…": "…"},
                   "files": ["/tmp/lt_demo/out/result.json"],
                   "reports": ["/tmp/lt_demo/work/reports/bilingual.md", "…"]}
}
```

句级对齐 `"map": "1=1 2=2 3=3"` 只写句号，句子原文不重抄；读法见 `references/alignment-conventions.md`。

## 试一试核验能发现什么

把示例译文改坏一处再运行 `check`，可以看到对应的报告。前五种是错误，列在“需要修正的段落”下，状态变为“部分完成”：

| 改动 | `check` 的报告 |
| --- | --- |
| 把 P003 中的 `97.3%` 改成 `93.7%` | `P003: 数字 97.3 缺失或被改动 [97.3%]` |
| 删掉 P003 中的 `[1, 2]` | `P003: 文献引用标记缺失 [[1, 2]]` |
| 把 P003 中两处“氧化石墨烯”都改成“GO 材料” | `P003: 术语“graphene oxide”须译为“氧化石墨烯”` |
| 把 P009 中的“见式 (1) 和表 1”改成“见表 1” | `P009: 图/表/公式/章节编号缺失：1 [Eq. (1)]` |
| 删掉 P005 整段 | `P005: 该段没有译文` |

后三种不改变任何可逐字比对的要素，脚本无法断定是错，于是列在“待人工确认的提示”下交给译者核对，状态仍为“成功”：

| 改动 | `check` 的报告 |
| --- | --- |
| 把 P003 中的“不稳定，除非经过交联”改成“稳定，并经过交联” | `P003: 原文的否定表达在译文中没有找到常见的对应说法 [not]；原文的例外条件（除非、除了）表达在译文中没有找到常见的对应说法 [unless]` |
| 把 P005 中的 `3.5 kWh` 改成 `3.5 kW` | `P005: 单位 kWh 未在译文中找到 [3.5 kWh]` |
| 只把 P003 第一处“氧化石墨烯”改成“GO 材料” | `P003: 术语“graphene oxide”在原文出现 2 次，译名“氧化石墨烯”只出现 1 次，请确认其余位置没有换用别的译法` |

带一处提示时 `check` 第一轮的输出（节选）：

```text
状态: 成功（范围内 11 段全部翻译，核验无未解决错误；另有 2 处列入人工确认清单）。…；未解决错误 0；待人工确认 2。
待人工确认的提示（1 段）。它们不算错误，但常对应真实的误译，请逐条对照原文核对：
  P003: 原文的否定表达在译文中没有找到常见的对应说法 [not]；原文的例外条件（除非、除了）表达在译文中没有找到常见的对应说法 [unless]
  确有问题的：把改正后的【整段译文】写入 …/tr/fix_01.txt。没有问题的不必处理，也不必写 @@ack。
下一步：写了修正稿就再运行一次 python3 "…/scripts/lt.py" check；没有要改的就运行 python3 "…/scripts/lt.py" finalize
```
