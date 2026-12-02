---
name: weekly-skill
description: "科研文献翻译与译文核验（英↔中）。凡任务要求翻译论文、文献（含 PDF、Markdown、case.json 内联段落）的全文、章节或指定段落，或要求双语对照、术语表、已有译稿核验与修订、把结果写入 result.json 时，务必先加载本 Skill 再动手。配套脚本自动抽取原文并分段编号（跨页跨栏接续）、锁定术语并全篇回填、分批续译、核验数字/单位/公式/图表编号/文献引用、生成句级对齐，并按 case.json 的 output_contract 组装 /app/output/result.json。非翻译或非文献核验任务（如纯代码开发、闲聊、数据分析）勿加载本 Skill。Use for any scientific paper or literature translation task (PDF, Markdown, embedded case.json paragraphs, or draft translation revision/QA): translate, bilingual alignment, glossary, translation QA."
metadata:
  version: "1.6.1-craft"
  language: zh-CN
  license: MIT
---

# 科研文献翻译：术语锁定 · 段落对齐 · 译文核验

脚本负责“读原文、分段编号、锁术语、核验、组装结果”，你只做两件事：**定术语**和**逐段翻译**。
不要自己解析 PDF，不要手写 `result.json`，不要凭印象概括原文。

脚本入口（下文简称 `LT`）：

```bash
python3 -B /skills/weekly-skill/scripts/lt.py <命令>
```

若该路径不存在，把 `/skills/weekly-skill` 换成 skill 工具给出的 Base directory；若没有 `python3`，改用 `python -B`（`-B` 避免生成 `.pyc` 缓存）。
默认目录：输入 `/input`，工作 `/app/work`，输出 `/app/output`（可用 `--input --work --output` 覆盖）。

## 流程

每条命令的输出末尾都会写明“下一步”，照做即可。全程通常 15～45 次工具调用（视篇幅与批次数而定）。
不需要先浏览 skill 目录、运行 `glob`、单独读 `glossary.tsv`、阅读 `references/` 或查看脚本源码：直接用 skill 工具给出的 Base directory 下的 `scripts/lt.py` 运行 `prepare`（其输出已包含章节目录、契约与案例术语）。

1. **读任务**：先读 `/input/task.md` 和 `/input/case.json`（尤其是 `output_contract` 与翻译范围）。实际文件是依据，标签和文件名不是；若发现**原文未报告**的事项或**材料冲突**（如 `case.json` 领域/语种/页码标签与真实 PDF 内容不符），绝不据错误标签补造数据，务必记入 `@@uncertain` 或 `extra_fields.json`。
2. **准备**：运行 `LT prepare`。脚本读原文、分段编号（P001…）、打印章节目录、列出候选术语、报告输出契约各字段由谁填写，并立即保存一份“部分完成”的 `result.json`。
3. **限定范围**（任务只要求一部分时才需要，直接对照 `prepare` 打印的章节目录或显式页码提示执行，不必先读 `source.md`）：
   `LT scope --pages 2-3`、`LT scope --ids P010-P040`、`LT scope --sections "Title;Abstract;1;2"`、`LT scope --first 20`（若 `glossary.txt` 尚未手工编辑，`scope` 会自动按新范围重筛术语候选）。
   含文字表头或紧凑文字内容的轻量 PDF 表格默认纳入翻译；密集数值矩阵表体与参考文献默认保留原文，若任务要求一并翻译，运行 `LT scope --add-kinds table,reference`（若 `task.md` 明确要求翻译全部表格，`prepare` 会自动开启）。
4. **定术语**：用 write 工具重写 `/app/work/glossary.txt`，每行一条：
   `原文术语 => 译名 | avoid: 禁用译法 | note: 依据`。
   案例自带的术语（标 `[case]`）译名不得改动；候选里不是专业术语的常见词组删掉即可；**通用大写缩写（如 LLM、RAG、DFT、DNA）保留原缩写（`LLM => LLM` 或删去该行），不要强行展开为长中文**；不要自行添加候选和案例之外的原文术语；不要把 `〔首现〕` 写进 `glossary.txt`（由 `LT next` 自动标出）；未列入术语表的词语按语境翻译；**拿不准译名的生僻词或多义词不要强行锁定**，从表中删除，译文可保留原文附简注或标 `@@uncertain`；译后随时可修改 `glossary.txt`，`check`/`finalize` 会自动全篇回填（脚本按词边界与大小写不敏感匹配原文，回填仅替换 `avoid` 禁用译法与重复英文括注，译文请直接采用锁定译名，**无需查阅脚本源码**）。
5. **分批翻译**：运行 `LT next`，它锁定术语表并打印一批原文。把这一批译文用 write 工具写入它指定的文件，然后再运行 `LT next` 取下一批（“写文件 + 运行 next”可放在同一轮回复里；**写完最后一批后直接运行 `LT check`，无需再调 `LT next`**）。译文文件写法：

   ```text
   @@ P012
   这一段的完整译文……
   @@ P013
   下一段的完整译文……
   @@uncertain P013: “aging” 可指老化或时效，按材料语境译为“时效”
   ```
6. **核验与语义抽检**：全部批次写完后运行 `LT check`。它列出两类段落：**需要修正的段落**（错误）和**待人工确认的提示**（不算错误，如否定、限定、单位、误增数字、倍数歧义、`respectively` 数值顺序、重复句、括号配对、术语次数，却常对应真实的误译），同时自动挑出最多 3 个最高风险段供**盲回译抽检**，并提前列出尚未填写的 `★ extra_fields.json` 契约字段模板（如 `answer`/`key_findings`/`answer_summary`）。两类提示都对照原文核对；对高风险段做一次快速盲回译，排查主客倒置、限定词滑移、修饰语挂错等语义偏差。把确有问题的段落改正后的**整段**译文写入它指定的 `fix_NN.txt`（格式同上；**务必用改好的句子替换原句，切勿把新旧两句并排重复**），再运行一次 `LT check`。错误确属误报的写一行 `@@ack 段号: 理由`；提示没有问题的不必处理。最多两轮。
7. **出结果**：若 `check` 或 `finalize` 用 ★ 提示有必填契约字段需要你填写（尤其是问答/总结字段如 `answer`、`key_findings`、`answer_summary`；未填齐时 `status` 会如实保持 `部分完成` 而非 `成功`），先直接作答并附上**页码 + 段号 + 简短原文引句**写入 `/app/work/extra_fields.json`（一个 JSON 对象，键为字段名；对象字段的成员写成 `字段.成员`），再运行 `LT finalize`（提前在 `check` 后写好可省一轮调用）。任务说明要求、而契约没有列出的内容也写进这个文件，它会进入结果顶层。`finalize` 生成的 `result.json` 已由脚本校验，不必再读取或逐项复核；想补充译注或存疑说明，把 `@@uncertain 段号: 说明` 逐行写入 `/app/work/tr/notes.txt` 后再运行一次 `LT finalize`。最后用两三句话向用户说明状态（`成功`/`部分完成`/`无法判断`/`拒答`）、产物路径、待人工确认要点，并如实说明确定性脚本仅核验术语与保留项、无法替代全部语义复核。

任务是**核验或修改一份已有译文**时：`LT prepare` 后先定术语，再运行 `LT import --file <译文路径>` 把它对齐到原文段号，然后从第 6 步继续；`check` 列出的问题就是修改建议的依据。

## 翻译规则

1. **逐段全译**：一段原文对应一段译文。不合并、不拆段、不跳过、不概括、不添加原文没有的内容。
2. **术语**：术语表里的术语必须用表中译名，全篇一致；英译中时，仅对 `LT next` 标出的核心术语 `〔首现〕`（或原文自带缩写的术语，如“检索增强生成（RAG）”）在正文首次出现时括注一次原文或缩写，其余位置、常见词组以及标题与小标题不加英文括注，避免段内堆砌括号影响流畅度；中译英时不加中文括注。
3. **保留项与变量符号原样**：每段标题行“保留项”列出的内容必须原样出现在译文中，包括数字、小数位、正负号、单位、变量与行内公式、化学式、缩写，以及文献引用标记（`[12]`、上标数字、`Smith et al., 2020`，作者姓名不译）。**原文物理量与变量符号（如 `Pr`、`heff`、`d ln C`、`S21`）严格照原文写法保留，切勿自行改成不同下标（如把 `heff` 误改 `h_c`）或擅增多余下划线**。
4. **编号写法**：Fig. 2a → 图 2a；Table 1 → 表 1；Eq. (3) → 式 (3)；Section 3.2 → 第 3.2 节；Ref. 41 → 文献 41；标题编号照抄（“2.1 Methods” → “2.1 方法”）。即使保留项栏列出 `Figure 1b`/`Table 1`/`Section 5.4`，中文正文中也译为“图 1b / 表 1 / 第 5.4 节”，勿留半角英文 `(Figure 1b)`。
5. **逻辑、极性与指代关系**：否定、限定（only、at least、up to、unless）、因果、让步、对照（rather than、in contrast）、前者/后者（the former/the latter）、双重否定（cannot rule out → 无法排除，切勿翻转为“已排除”）与 `respectively` 对应及数值先后顺序必须与原文严格一致；倍数变化（如 `increased by N-fold`）避开歧义的“提高了 N 倍”，明确译为“提高至原来的 N 倍 / 提高至 N 倍 / 为原来的 N 倍”；推测词（may/might/suggest）不得拔高为“证明/必然”；数字量级词（万/亿/million/billion）不得漏译；概念表表头逐格保留 `No / -free / without` 否定与免除限定（如 `No extra LLM` 译为“无需额外 LLM”而非“额外 LLM”，`Pre-LLM` 译为“LLM 调用前”而非“前置 LLM”）。
6. **学术文体与精校**：英译中遵循顶刊学术中文习惯——`(ours)` 译为“本文”或“本文方法”而非“我们的”；按学科语境消歧多义词，切忌在算法/安全语境把 `legitimate` 机械误译为法律义“合法”（应译“正常/可信”），`ground-truth` 译为“真实/基准答案”，`adapt as a baseline` 译为“适配为基线”，`grounded in` 译为“以……为依据”；化被动为主动或无主句，减少生硬“被”字句；理顺长后置定语与主谓施受关系，保留语境限定（如 `under ...`、`at least N`、`across all X and Y`），中文正文中的作者年份引用统一采用全角标点。
7. **拿不准与 OCR 残缺就标出来**：写 `@@uncertain 段号: 说明`，不要含混带过，不要编造。扫描件经 OCR 损坏的指数、单位、上标引用或符码（如 `10*`、`10°`、`uC/cm?`、`5 pm`、`Q-cm`）以及页尾截断段落（标 `ends_mid_sentence` / `ocr_damaged`），**严禁凭常识猜测补全**——损坏的上标引用在对应处写 `[引用无法辨认]`，损坏的指数写 `10^[无法辨认]`，其余残缺写 `[无法辨认]`，同时写 `@@uncertain` 并按实际残缺诚实保持 `partial` 状态；修订已有译稿时，仅把**实际写入 `fix_NN.txt` 并经 `check` 确认的修改**写入修订摘要/缺陷报告，绝不声称已修却未改动译文。
8. **不用管的部分**：行间公式、参考文献列表、作者与单位、图内文字由脚本原样保留并在结果中注明。

## 顶刊双语精校准则（Semantic Craft）

- **拒绝机械翻译腔**：拆分英文长后置定语为符合中文流水逻辑的短句；优先用无主句或主动语态（如“结果表明”而非“被实验所证明”）；避免堆砌“进行……的处理”“实现了……的提升”等虚化动词。
- **数量与比较精确度**：`more than X` 译为“不仅限于 X / 不止于 X”；`approximately / ~` 必留“约”；`decreases gradually / drops rapidly` 保留速率副词（逐渐降低 / 急剧下降）；`below which ... vanishes` 保留“低于该阈值时……消失”。
- **二轮语义精校**：`LT check` 会打印高风险段的原文/现译对照台，发现细微语义滑移、修饰语挂错或翻译腔时，直接写入 `fix_01.txt` 精修一轮再 `finalize`。

## 交付前校验门（Validation）

交付 `/app/output/result.json` 前由脚本 + 语义抽检逐项把关：

1. **契约与状态自洽**：`case_id` 逐字回填，`output_contract` 全部必填字段已填齐；任一必填字段未填或仍有未解错误时 `status` 必须为 `partial`，绝不虚报 `success`。
2. **覆盖与对齐**：范围内 100% 段落对齐，无漏段、跳段、错序或跨页截断。
3. **术语与保留项**：锁定术语全篇一致，重复英文括注已清除；数字与量级（万/million）、正负号（含 `−`）、单位、公式、引文标记与图表编号 100% 守恒，无跨句数值对调。
4. **逻辑与表头极性**：否定、双重否定、限定、推测强度、指代关系与表头 `No/-free` 极性零反转。
5. **证据与诚实边界**：每段保留来源锚点、译法依据与机器检测到的 `material_conflict`/存疑记录（`extra_fields.json` 中的 `uncertainty` 会自动合并，不覆盖脚本存疑）。

## 时间与预算

每条命令第一行都有用时提示，整场预算 900 秒、64 次模型请求、单次回复 16384 token。
参考节奏：`prepare/scope ≤2 次 → 定术语 ≤2 次 → 分批译 ≤42 次 → check/fix ≤10 次 → finalize ≤2 次`。

- 一批一批地写，不要把多批译文塞进同一次回复；思考保持简洁，切勿单段反复斟酌导致撞上单次回复 16384 token 上限。
- 若当前批段落较多，可只写完前 5～8 段后直接运行 `LT next`（脚本自动把本批剩余段排入新文件，绝不覆盖已写内容），或在 `prepare` 时用 `--batch-chars 3500` 缩小批次。
- 看到 `⚠`：译完手头这一批就运行 `LT finalize`。
- 看到 `⛔`：立刻运行 `LT finalize`，不要再翻译；若常规 `finalize` 异常失败，立即执行紧急兜底 `LT finalize --salvage` 确保 `/app/output/result.json` 合法落地。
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
3. 手写 `/app/output/result.json`：`case_id`、`output_contract` 的每一个字段、`status`（成功、部分完成、无法判断或拒答，附原因）、`sources`（文件名与页码）、`uncertainty`、`change_records`；每段译文带段号和原文位置。
4. 在 `status` 的原因里写明“脚本未能运行，核验由人工完成”。

## 产物

`LT finalize` 在 `/app/output` 只写一个文件：

- `result.json`：`case_id`、`output_contract` 的全部字段、`status`、`sources`、`uncertainty`、`change_records`，以及 `skill_output`（指标、契约填充说明）。每个段落对带段号、位置、原文、译文、术语与保留项依据；句级对齐只写句号。文件不缩进，每段文字只写一次。

供人阅读的报告写在工作目录 `/app/work/reports/`：`bilingual.md`（段落级双语对照）、`glossary.tsv`（术语表与一致性统计）、`sentence_alignment.tsv`（句级对齐）、`verification_report.md`（核验报告与人工确认清单）。它们的内容都已在 `result.json` 里；若 `task.md` 或 `case.json` 明确要求在 `/app/output/` 额外交付同名报告文件，直接从 `/app/work/reports/` 复制过去；若明确要求交付可编辑 Office/演示/图表文件（如 `.docx`/`.pptx`/`.xlsx`/`.svg`），须同时用环境中的 `soffice`/`libreoffice` 与 `pdftoppm` 渲染出真实 PDF/PNG 预览图一并放入 `/app/output/`；否则不要往 `/app/output/` 复制或新建别的文件。

## 参考资料（按需阅读）

- `references/workflow.md`：各命令的参数与输出说明。
- `references/glossary-format.md`：术语表格式、锁定与回填规则。
- `references/alignment-conventions.md`：段号、句号、对齐与未译标注约定。
- `references/verification-rules.md`：核验项目、判定口径与指标定义。
- `references/failure-handling.md`：各类异常的处置。
- `references/output-schema.md`：`result.json` 字段与契约映射。
- `references/limits-and-maintenance.md`：限制、依赖与维护。
- `examples/minimal-example.md`：最小调用示例。
