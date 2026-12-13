# 简历证据链 · Ticket Agent

> 简历上每个数字，都能在仓库里找到「产生它的代码 + 原始输出 + 一条复现命令」。
> 本文件是索引；原始产物在 `eval/results/` 与 `evidence/artifacts/`，自检脚本是 `scripts/verify_evidence.py`。

| 项 | 值 |
|---|---|
| 仓库 | https://github.com/ZZZzzz32164/ticket_agent |
| 证据基线提交 | `7eedc27`（feat: AI 客服工单智能处理平台） |
| CI（含证据基线） | https://github.com/ZZZzzz32164/ticket_agent/actions/runs/49106288158 — **success**（test + docker 两个 job） |
| 证据生成时间 | 2026-12-13（Asia/Shanghai） |
| 复现环境 | Python 3.12.10；依赖见 `requirements.txt`；无 API Key 时 `LLM_ENABLED=0` 可跑通业务与测试 |

---

## 0. 3 分钟自检

```bash
git clone https://github.com/ZZZzzz32164/ticket_agent.git && cd ticket_agent
python -m venv .venv && .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                                     # 期望：11 passed
python -m scripts.verify_evidence                       # 期望：全部 PASS
python -m scripts.verify_evidence --tests               # 额外：真实跑测试后再判定
```

服务态验证（可选）：`python -m scripts.seed --reset && python -m uvicorn app.main:app --port 8000`，
浏览器打开 `http://127.0.0.1:8000/` 用 `kefu01 / 123456` 登录；或 `python -m scripts.verify_evidence --live`。

---

## 1. 简历表述 → 证据映射

### 1.1 「工单 CRUD、状态机、三角色权限、操作日志、报表；19 个 REST 接口、8 张表」

| 证据类型 | 位置 | 验证方式 | 期望 |
|---|---|---|---|
| 代码 | `app/routers/tickets.py:19`（状态机 `TRANSITIONS`） | 读代码 | 5 个状态、合法迁移集合 |
| 代码 | `app/security.py:2`（bcrypt + JWT + 角色依赖） | 单测 `tests/test_api.py` | 客户越权 403 / 客服 200 |
| 代码 | `app/routers/stats.py:17`（运营报表聚合） | 打开报表页或 `GET /api/stats/overview` | 总量/分布/采纳率/趋势 |
| 代码 | `app/models.py`（8 张表） | `python -m scripts.verify_evidence` | `数据表数 = 8` PASS |
| 接口 | `app/routers/*.py` 共 19 个 `@router` | 同上 | `REST 接口数 = 19` PASS |
| 截图 | `docs/shot_board.png`（客服视角工作台） | 打开图片 | 列表/筛选/统计卡/AI 决策列 |

> 说明：简历原写“12 个接口”，与仓库实际 19 个不符，已按代码更正为 19。

### 1.2 「Agent 编排：分类 → 政策检索 → 草稿生成 → 转人工决策」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| 代码 | `app/agent.py:82` `classify()` | LLM 结构化输出类别/优先级/情绪/置信度；无 Key 时 `:43 _rule_classify()` 兜底 |
| 代码 | `app/agent.py:117` `retrieve()` | 调 `app/rag.py:105 Retriever`（jieba 分词 + BM25，切块 420/80） |
| 代码 | `app/agent.py:141` `suggest_reply()` | 检索 → 生成 → 引用校验 → 落 `agent_runs` |
| 代码 | `app/agent.py:192` `decide()` | 三条件转人工（见 1.4）；`:218 run_triage()` 串联全链路 |
| 截图 | `docs/shot_detail.png` | 工单详情里 AI 建议卡 + 决策依据 + 引用来源 |
| 调用链证据 | `agent_runs` 表；`GET /api/agent/runs?ticket_id=19` | node/耗时/token/输出 JSON 全量落库 |

### 1.3 「强制 `[n]` 引用、引用越界回退模板、检索低分拒答」

| 证据类型 | 位置 | 验证 |
|---|---|---|
| 代码 | `app/rag.py:17` `CITE = re.compile(r"\[(\d+)\]")`；`:133 extracted_citations()`；`:137 citation_report()` | 引用编号抽取与合法性判定 |
| 代码 | `app/agent.py:126`、`:165` `REFUSE_TEXT` | 无命中/低分 → 拒答话术，不编造 |
| 代码 | `config.py:38` `RETRIEVE_MIN_SCORE=3.0`；`RETRIEVE_TOP_K=3` | 检索阈值可配置 |
| 原始输出 | `eval/results/eval_20261213_193842.json` → `reply.samples` | 8 条样本中 7 条带合法引用、id=13 为拒答；`invalid_index_total=0` |
| 截图 | `docs/shot_detail.png` | 客服端显示「引用：[3] 11-售后时效与超时赔付 (15.753)」 |

### 1.4 「26 条测试集分类准确率 80.8%、宏 F1 0.752、引用合法率 100%」

| 证据类型 | 位置 | 数值 |
|---|---|---|
| 原始 JSON | `eval/results/eval_20261213_193842.json`（9710B，sha256 前缀 `FFF9E9563E7EBEC5`） | `accuracy=0.8077`，`macro_f1=0.7521`，`n=26`，`rule_fallback=0`，`avg_latency_ms=2584` |
| 混淆矩阵 | 同上 `classification.confusion` | 5 个错误：quality→refund/exchange、exchange→refund、other→logistics/refund |
| 回复评估 | 同上 `reply` | `n=8`，`refuse_rate=0.125`，`citation_valid_rate=1.0`，`invalid_index_total=0`，`template_fallback_count=0`，`avg_latency_ms=3324` |
| 生成脚本 | `scripts/eval.py` | 分类 + 回复两段评估，输出 JSON 到 `eval/results/` |
| 复现命令 | `python -m scripts.eval --reply-limit 8` | 需在 `.env` 配 `DEEPSEEK_API_KEY`；结果含时间戳新文件，不会覆盖基线 |

> 注意：这是 26 条人工构造的测试集上的**单次采样**，样本小（`exchange` 支持 2 条、`other` 3 条），置信区间宽；模型调用默认 `temperature=0.0`，重跑数值可能有小幅波动，脚本会容差比对（±0.05）。

### 1.5 「决策规则可配置（置信度 < 0.80、金额 > 300 元、情绪为负 → 转人工），落 `agent_runs`，支撑采纳率/自动解决率复盘」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| 配置 | `app/config.py:35` `AUTO_CONFIDENCE=0.80`；`:36` `AUTO_MAX_AMOUNT=300` | 均可通过环境变量覆盖 |
| 决策代码 | `app/agent.py:192-208` | 逐条输出决策理由（写进 `decide.reasons`） |
| 日志 | `agent_runs`（`app/models.py`） | `_log()` 于 `app/agent.py:30`，记录 node/输入/输出/耗时/token |
| 统计口径 | `app/routers/stats.py:38` | `suggest_count` = `agent_runs.node=="reply"` 次数；`adopt_count` = `messages.is_ai_draft` 采纳数 |
| 截图 | `docs/shot_detail.png` | 卡片明确显示「决策依据：分类置信度 0.76 < 0.80」 |
| 业务指标 | `evidence/artifacts/stats_overview.json` | `auto_resolve_rate=0.6`（6/10）、`adopt_rate=0.6923`（9/13）、`avg_agent_latency_ms=1482` |

### 1.6 「无 API Key 或调用失败自动降级为规则分类 + 模板回复」

| 证据类型 | 位置 | 验证 |
|---|---|---|
| 代码 | `app/llm.py:18` `enabled()`；`:22 chat()` 失败抛 `LLMError` | 无 Key 时 `enabled()` 为 False |
| 降级 | `app/agent.py:43` `_rule_classify()`；`:124` `_template_reply()` | 关键词规则 + 模板话术 + 拒答 |
| CI 证据 | `.github/workflows/ci.yml` 中 `LLM_ENABLED: "0"` | 测试与冒烟都在无 Key 下通过 |
| 本地验证 | `LLM_ENABLED=0 python -m pytest -q` | 11 passed（不触发任何外部调用） |

### 1.7 「docker-compose 一键启动、pytest 11 项通过、GitHub Actions 测试与镜像构建」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| 部署 | `docker-compose.yml`（单服务 `app`，端口 8000，SQLite 数据卷 `./data`）+ `Dockerfile`（非 root） | 未编排 MySQL/Redis/nginx：README 第 7 节将其列为后续生产化路线 |
| 测试 | `tests/conftest.py` + `tests/test_api.py` | 11 个用例；`evidence/artifacts/pytest.txt` 记录 `11 passed, 16 warnings` |
| CI | https://github.com/ZZZzzz32164/ticket_agent/actions/runs/49106288158 | job `test`（pytest + seed + smoke）+ job `docker`（`docker build`）均 success |
| 自检 | `python -m scripts.verify_evidence --tests` | 现场再跑一遍 pytest 并比对 |

> 诚实边界：本机没有 Docker，容器**未在本地实际启动**，镜像构建由 CI 的 `docker` job 验证；`docker compose up` 的数据库连接路径未在本地端到端跑过。

### 1.8 「配套离线评估：准确率 / 宏 F1 / 混淆矩阵、引用合法率与 badcase 清单、原始 JSON 可复现」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| 脚本 | `scripts/eval.py`（分类 + 回复两段；`--reply-limit` 控制样本数） | 输出含 `per_class`、`confusion`、`errors`、`samples` |
| 原始产物 | `eval/results/eval_20261213_193842.json` | badcase 5 条（含 gold/pred/confidence/reason） |
| 自检 | `python -m scripts.verify_evidence` | 校验 JSON 含混淆矩阵与错误清单、数字与简历一致 |

---

## 2. 产物索引（含哈希，便于核对未被篡改）

| 产物 | 大小 | SHA256 前缀 | 说明 |
|---|---|---|---|
| `eval/results/eval_20261213_193842.json` | 9710 B | `FFF9E9563E7EBEC5` | 分类 + 回复评估原始结果 |
| `evidence/artifacts/stats_overview.json` | 928 B | `F6013F300588D0FE` | `--reset` 后从运行中服务抓取的业务指标 |
| `evidence/artifacts/pytest.txt` | 1916 B | `9FC4390CCC908579` | 本地 pytest 原始输出（11 passed，UTF-8） |
| `docs/shot_login.png` | 376469 B | `54B1A96FA01BCAAB` | 登录页（产品定位） |
| `docs/shot_board.png` | 110757 B | `108F8EEE926702D2` | 客服工作台：列表/AI 决策/统计卡 |
| `docs/shot_detail.png` | 130338 B | `C3D73228D3174FB0` | AI 建议卡：决策依据 + 引用来源 + 采纳按钮 |
| `docs/shot_report.png` | 87926 B | `D8B0AF3624A059A0` | 运营报表：分类/状态分布 + 7 日趋势 + 指标 |

业务指标口径（`evidence/artifacts/stats_overview.json`，基于 `python -m scripts.seed --reset` 的 26 条**模拟**工单）：

```json
{"total":26,"open":16,"closed":10,"auto_resolved":6,"auto_resolve_rate":0.6,
 "suggest_count":13,"adopt_count":9,"adopt_rate":0.6923,"avg_agent_latency_ms":1482,
 "by_decision":{"auto":6,"suggest":17,"escalate":3}}
```

> 自动解决率 = 已关闭且 `ai_resolved=True` 的工单 / 已关闭工单 = 6/10；采纳率 = 采纳 AI 草稿数 / AI 建议数 = 9/13。
> **这些是演示数据指标，不是线上真实业务数据**；面试时应表述为“在 26 条模拟工单的演示库中测得”。

---

## 3. 未入仓证据（需要线下扫描）

| 简历表述 | 需要的材料 | 建议存放 |
|---|---|---|
| 正大杯全国大学生市场调查与分析大赛 省三等奖 | 获奖证书扫描件 / 官网获奖名单截图 | `交付文件/证书/正大杯-省三等奖.pdf` |
| 全国计算机等级（MS Office） | 证书扫描件 | `交付文件/证书/计算机等级.pdf` |
| 英语四级 | 成绩单截图 | `交付文件/证书/CET4.pdf` |
| 浙江农林大学 数据科学与大数据技术（2023.09–2027.06） | 学信网学籍在线验证报告 / 学生证 | `交付文件/证书/学籍验证.pdf` |

> 这部分仓库无法自动验证，投递前请补齐；面试官若追问“证书呢”，能当场拿出扫描件即可。

---

## 4. 已知边界（建议面试时主动说，反而加分）

1. **样本小**：分类测试集 26 条，`exchange`（2 条）、`other`（3 条）的 F1 0.5 参考价值有限；真实场景需要几百到上千条标注。
2. **指标是演示数据**：60% 自动解决率、69.2% 采纳率来自 26 条种子工单，用于证明“系统能算、能看板、能归因”，不代表线上效果。
3. **知识库规模小**：12 篇自编售后政策；生产需要版本化、权限、失效策略与增量索引。
4. **容器未本地跑通**：本机无 Docker，镜像构建由 CI 的 `docker` job 验证；compose 只编排了单服务 `app`（SQLite），MySQL/Redis/nginx 属于路线图，不是已实现能力。
5. **检索是 BM25 + 词面匹配**：没有向量召回；升级路径已在 `app/rag.py` 预留 `Retriever` 抽象（面试可讲“下一步接 embedding + RRF”）。
6. **单实例 SQLite**：并发写与多租户未做；生产化需 MySQL + 连接池 + 迁移工具。

---

## 5. 与简历一一对应的自检结果

运行 `python -m scripts.verify_evidence` 会输出下表（当前仓库状态）：

| # | 检查项 | 结果 |
|---|---|---|
| 1 | REST 接口数 = 19 | ✅ PASS |
| 2 | 数据表数 = 8 | ✅ PASS |
| 3 | 分类准确率与简历一致（±0.05） | ✅ PASS |
| 4 | 分类宏 F1 与简历一致（±0.05） | ✅ PASS |
| 5 | 引用合法率 ≥ 95% | ✅ PASS |
| 6 | 评估 JSON 含混淆矩阵/错误清单 | ✅ PASS |
| 7 | 四张截图存在 | ✅ PASS |
| 8 | CI 含 pytest 与镜像构建 | ✅ PASS |
| 9 | compose 可一键起服务（app + SQLite 卷） | ✅ PASS |
| 10 | README 链接证据链 | ✅ PASS |
| 11 | pytest 记录 11 passed | ✅ PASS |
| 12 | 自动解决率 = 60% | ✅ PASS |
| 13 | AI 采纳率 = 69.2%（9/13） | ✅ PASS |
| 14 | 当前分支 main 且有提交 | ✅ PASS |

> 每次改动后重跑该脚本；任何一项 FAIL 都不应带着投递。
