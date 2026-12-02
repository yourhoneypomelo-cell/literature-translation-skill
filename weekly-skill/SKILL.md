---
name: weekly-skill
description: "科研文献翻译与译文核验（英↔中，双脚本三步极简混合架构）。仅需 2 个扁平 Python 3.8 标准库脚本（scripts/lt.py + scripts/lt_intake.py），3 步完成全文/节选抽取分段、术语锁定回填、保留项与极性核验及契约驱动 result.json 组装。Use for scientific paper translation, bilingual alignment, glossary enforcement, and translation QA."
metadata:
  version: "1.6.1-hybrid2"
  language: zh-CN
  license: MIT
---

# 科研文献翻译：双脚本三步直通架构（2 Flat Scripts）

仅 2 个扁平 Python 3.8 标准库脚本（`scripts/lt.py` + `scripts/lt_intake.py`），零复杂状态机摩擦，适配任意版式与任意 `output_contract`：
- 入口：`LT` = `python3 -B /skills/weekly-skill/scripts/lt.py`（若路径不同请换为 Base directory）

## 三步极速流程（通常仅需 6～16 次工具调用）

1. **一步抽取与范围锁定**：先读 `/input/task.md` 与 `/input/case.json`，直接运行：
   `LT prepare`（若任务指定页码或章节，一次加上 `--pages 2-3` 或 `--sections "Title;Abstract;1;2"`；全表翻译加 `--add-kinds table`）。
   脚本自动生成 `/app/work/source.md`（带段号、保留项与 OCR/截断警告）、`/app/work/glossary.txt`（含案例不可改术语 `[case]`），并立即落盘合法部分 `result.json`。
2. **定术语 + 翻译 + 填问答**：
   - 更新 `/app/work/glossary.txt`（每行 `原文 => 译名 | avoid: 禁用`，案例 `[case]` 不可改，通用大写缩写如 LLM/RAG/SAW/MOF 保持缩写）。
   - 按 `/app/work/source.md` 逐段翻译写入 `/app/work/tr/batch_01.txt`（长文分写 `batch_01.txt`、`batch_02.txt`…，每批约 10～15 段，避免撞 16384 token 输出上限），格式：
     ```text
     @@ P001
     该段完整译文……
     @@uncertain P001: 拿不准或 OCR 残缺说明
     ```
   - 若 `prepare` 用 ★ 列出问答/总结字段（如 `answer`、`key_findings`、`answer_summary`），同步写入 `/app/work/extra_fields.json`（每条回答须含直接结论 + 精确数值 + 页码 `p.N` + 段号 `P00N` + 短引句）。
3. **一步核验、回填与交付**：运行 `LT finalize`（或 `LT check`）。脚本自动锁定并回填术语、核验数字/量级/负号/单位/引文/图表编号/公式/否定/双重否定/`respectively`/倍数/表头极性，并组装紧凑 RFC-8259 `/app/output/result.json`。若报出真实错误或严重语义警告，把修正整段写入 `/app/work/tr/fix_01.txt` 再跑一次 `LT finalize` 即可（遇任何异常自动保底写入合法 `partial` 结果）。

## 翻译硬规则

1. 逐段 1 对 1 全译，不合并、不拆段、不跳段、不概括；英译中仅在正文核心术语首次出现时括注一次原文/缩写，中译英不加中文括注。
2. 保留项与变量符号（数字、小数位、万/million 量级、`−` 负号、单位如 `15 纳米 → 15 nm`、`[12]`、`Smith et al., 2020`、变量 `Pr`/`heff`/`S21`）100% 照原文保留；Fig. 2a → 图 2a，Table 1 → 表 1，Eq. (3) → 式 (3)。
3. 否定、双重否定（`cannot rule out` → 无法排除）、限定（only/unless/at least/at most）、推测（may/suggest 不拔高为证明）、`respectively` 数值顺序、倍数（`increased by N-fold` 译“提高至 N 倍/为原来的 N 倍”）与表头 `No/-free` 极性零反转；`(ours)` 译“本文”，减少生硬“被”字句。
4. OCR 残缺严禁臆造：上标引用标 `[引用无法辨认]`，指数标 `10^[无法辨认]`，其余标 `[无法辨认]` 并记 `@@uncertain`；页尾截断绝不补写，如实保持 `partial`。

参考资料：`README.md`、`references/output-schema.md`、`references/verification-rules.md`、`examples/minimal-example.md`。
