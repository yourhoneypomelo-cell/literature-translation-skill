# 限制、依赖与维护

本 Skill 能做什么、不能做什么、依赖什么，以及以后怎么改。

## 依赖

| 项目 | 要求 | 说明 |
| --- | --- | --- |
| Python | 3.8 及以上 | 只用标准库即可运行全部命令 |
| PyMuPDF（`fitz`） | 可选，推荐 | PDF 抽取质量最好：带坐标、字号、上标 |
| poppler（`pdftotext`） | 可选 | 没有 PyMuPDF 时的首选替代 |
| pypdf、`mutool`、pdfplumber | 可选 | 进一步的替代 |
| tesseract | 可选 | 扫描件 OCR；中文需要 `chi_sim` 语言包 |

没有任何 PDF 工具时，PDF 无法读取，脚本如实报告；Markdown、纯文本、LaTeX、HTML、XML、DOCX、JSON
始终可读。无需安装步骤，无需联网，脚本不向工作目录和输出目录之外写任何文件。

## 适用范围

- 英译中为主，支持中译英。其他语言对未做适配。
- 学术论文与技术文档：有标题、摘要、分节正文、题注、公式、参考文献的版式。
- 单篇文档。多篇材料需要逐篇运行并指定 `--source`。

## 已知限制

| 限制 | 表现 | 应对 |
| --- | --- | --- |
| 行间公式 | PDF 抽取丢失上下标和分式的排版，公式文字可能错位 | 公式不翻译、原样保留并注明；以原件为准 |
| PDF 表格 | 含文字表头或紧凑文字内容的表格默认纳入翻译；密集数值矩阵表体保留原文 | 需要全部表格时可 `scope --add-kinds table`（若 `task.md` 明确要求，自动开启） |
| 图内文字 | 依靠题注附近的小字号文字判断，可能把图旁的短段落误判为图内文字 | 误判的段可用 `scope --include 段号` 纳入翻译 |
| 版式复杂的页面 | 三栏、侧栏、图文环绕时阅读顺序可能出错 | 检查 `source.md`；用 `@@uncertain` 指出 |
| 没有坐标的抽取方式 | 标题、题注识别变弱，页眉可能混入正文 | 安装 PyMuPDF 或 poppler |
| 断词修复 | 行尾连字符靠文内词表判断去留，少数复合词可能被误接或误留 | 不影响数字、引用和术语核验 |
| 候选术语 | 基于词频，没有词性分析，会混入非术语短语 | 由 Agent 取舍；不是术语的行删掉即可 |
| 核验的边界 | 只核验可逐字比对的要素，不判断语义与文风 | 见 `verification-rules.md` 末节 |
| 逻辑提示词 | 基于词表，可能误报或漏报 | 只列入人工确认清单，不判为错误 |
| 作者加年份的引用 | 要求姓名保留原文拼写 | 这是有意的约定，便于回查参考文献 |
| 长文档与预算 | 900 秒内能译的字数有限 | 先 `scope` 到任务要求的范围；超出部分如实标为未译 |

## 目录结构

```text
weekly-skill/
├── SKILL.md                     入口：流程、翻译规则、异常处理
├── README.md                    使用与方法说明
├── scripts/
│   ├── lt.py                    命令行入口
│   ├── lt_check.py               文本清理、语言判断、切句、断行接续、句级对齐
│   ├── lt_intake.py             PDF/DOCX/HTML/LaTeX/Markdown/文本/JSON/OCR 抽取与段落重建
│   ├── lt_check.py              候选术语、术语锁定回填、保留项与核验指标
│   └── lt_output.py             案例与输出契约发现、result.json 与报告组装、运行状态
├── references/                  规则与约定（按需阅读）
├── resources/seed_glossary.txt  可复用的通用科研术语表（制表符分隔的文本）
├── examples/                    最小调用示例与演示案例
└── eval/                        题集与评分表
```

## 怎么改

| 想做的事 | 改哪里 |
| --- | --- |
| 增加学科术语 | `resources/seed_glossary.txt` 追加行：原文、译名、领域，制表符分隔 |
| 增加单位及其中文名 | `scripts/lt_check.py` 的 `UNITS` |
| 增加逻辑提示词 | `scripts/lt_check.py` 的 `NEGATION_CUES`、`ZH_NEGATION_CUES`：原文正则、译文对应词、类别 |
| 增加图表编号的类别或中文说法 | `scripts/lt_check.py` 的 `REF_CLASSES` |
| 调整长度比阈值 | `scripts/lt_check.py` 的 `_length` |
| 认识新的小标题或参考文献标题 | `scripts/lt_intake.py` 的 `HEADING_NAME_RE`、`REFERENCES_RE` |
| 认识新的契约字段名 | `scripts/lt_output.py` 的 `FIELD_RULES` |
| 调整每批字数 | `prepare --batch-chars N`，或 `scripts/lt.py` 的 `DEFAULT_BATCH_CHARS` |
| 调整 `result.json` 的写法 | `scripts/lt_output.py` 的 `result_text`（换行与缩进）、`build_pairs`（每个段落对带哪些键） |
| 把报告写到别处 | `scripts/lt.py` 的 `REPORTS_FOLDER`、`REPORT_FILES` |
| 调整时间与请求预算提示 | `scripts/lt_output.py` 的 `SOFT_STOP_SECONDS`、`HARD_STOP_SECONDS`、`SOFT_STOP_REQUESTS`、`HARD_STOP_REQUESTS` |
| 支持新的材料格式 | 在 `scripts/lt_intake.py` 增加一个返回段落块列表的函数，并在 `extract_document` 中登记 |

## 测试

仓库中的 `tests/` 目录（不随 Skill 提交）覆盖抽取、分段、术语、核验、对齐、契约映射和整条流程：

```bash
python -B -m unittest discover -s tests -t .
```

改动规则后先运行测试。新增规则时同时加两类用例：正确译文不报错，带一处缺陷的译文报出该缺陷。

## 版本

| 版本 | 内容 |
| --- | --- |
| 1.0.0 | 首个版本：分段编号、术语锁定与回填、分批翻译、保留项核验、句级对齐、契约驱动的结果组装 |
| 1.1.0 | 输出变小：输出目录只写 `result.json`，四份报告改写到工作目录的 `reports/`；`result.json` 不缩进，句级对齐只记句号，定位不再摘抄原文，主结果不再把全文译文和段落对各写一遍。读取 1.0.0 结果的程序需要改两处：`sentences` 由句子列表变为句数和 `map`，`basis.terms` 由对象变为 `原文 → 译名` 的字符串、`basis.protected_tokens` 变为 `basis.protected` |
| 1.2.0 | 扁平化为 5 个平级脚本（去除 `ltlib/` 嵌套包）；加固无 PyMuPDF 时的 `pdftotext` 双栏与断词/公式防护；新增 64 次请求预算估算与提前收口提示；精准首现括注与重复括注自动剥离、通用大写缩写默认原样保留、中译英双向核验对等、`prepare` 章节目录与 `finalize` 顶层键回显 |
| 1.3.0 | 契约驱动诚实状态（必填契约字段未填时自动降为 `partial` 而非 `success`）；含文字表头的轻量 PDF 表格默认纳入翻译并如实统计可译/保留数；`scope` 自动按新范围重筛未编辑术语表；新增疑似已有译稿识别、源语种标签冲突检测、每段非空译法依据 `basis`、`environment/resources.yaml` 工具路径回退发现与指代/对照关系提示词 |
| 1.4.0 | 双向数字量级词绑定（拦截 `150万→150` 与 `1.5 million→1.5`）；`case.json` 内嵌段落数组与无空格中文全文发现；修复 `_NUMBER_RE` 回溯截断（消除 `Chen 等, 2025c` 误报 `202`）；修复自定义 `*_note` 字段被 `translation` 说明劫持；`extra_fields.json` 中的 `uncertainty` 自动合并而非覆盖脚本检测项，并在 `finalize` 直接输出可照抄模板；修复旋转 PDF 表头按纵坐标错序及表格行粘连问题（按左到右恢复真实列序并分清各行）；新增 1:1 句级数值对调、表头 `No/-free` 极性、推测拔高与双重否定极性核验，以及 `SKILL.md` 阶段预算与交付校验门 |
| 1.5.0 | 无 PyMuPDF 时 `pdftotext-bbox` 45° 旋转表头与勾叉矩阵重构、子图与图内文字聚类抑制、非第 1 页切片标题防误判；QA 契约字段（`issues`/`revision_items`）防劫持与独立 `tables` 供给；外部 `.csv`/`.tsv` 术语表按表头解析 `avoid` 列及 `terms.*` 自动发现；`SKILL.md` 顶刊学术文体消歧与修订零虚报准则 |
| 1.6.0 – 1.6.1 | 中文 PDF 第 1 页防误判前置信息、Poppler 中文字距与 IEEE 小型大写字母修复；IEEE 罗马数字与字母小节标题（`II.`/`A.`）及紧凑行结构表格默认翻译；OCR 无坐标前置信息剥离、残损指数/单位/上标引用标记（`[引用无法辨认]`/`10^[无法辨认]`）、变量下标零改写与页尾截断（`ends_mid_sentence`）阻塞 `partial` 诚实降级及 `scope` 越界/纯图片表格检测；QA `answer` 字段防被主译文劫持；五类规范 `uncertainty[].category`；中译英中文单位（`ZH_UNITS_MAP`）与双向双重否定/推测拔高、`N-fold` 倍数歧义及 `respectively` 数值顺序核验；Top-3 高风险段盲回译精校、末批直通 `check` 与 `check` 提前提示 `extra_fields.json`（省 2–4 次请求）以及紧急兜底 `finalize --salvage` |

## 许可

MIT。种子术语表中的译名为通行译法的汇编，可自由使用和修改。
