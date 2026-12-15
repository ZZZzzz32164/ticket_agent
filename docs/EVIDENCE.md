# 简历证据链 · Ticket Agent

> 简历上每个数字，都能在仓库里找到「产生它的代码 + 原始输出 + 一条复现命令」。
> 本文件是索引；原始产物在 `eval/results/` 与 `evidence/artifacts/`，自检脚本是 `scripts/verify_evidence.py`。

| 项 | 值 |
|---|---|
| 仓库 | https://github.com/ZZZzzz32164/ticket_agent |
| 证据基线提交 | `c0edfe2`（问题清单修复收尾；历史基线：`cc3bdde` MySQL 接入） |
| CI | [Actions run 49460499676](https://github.com/ZZZzzz32164/ticket_agent/actions/runs/49460499676)（`c0edfe2`）：`test`（SQLite 20 passed）+ `mysql`（Alembic/测试 20 passed）+ `docker`（build + compose 起栈冒烟，JWT_SECRET 由 CI 注入）全部 success；历史：`49214285050`（`cc3bdde`） |
| 证据生成时间 | 2026-12-15（Asia/Shanghai） |
| 复现环境 | Python 3.12.10；MySQL 8.0.37（本机 `D:\MySQL`，`127.0.0.1:3307`，库 `ticket_agent`/`ticket_agent_test`）；CI 用 `mysql:8.0` service |
| 无 Key 运行 | `LLM_ENABLED=0` 时业务、测试、MySQL 双跑均通过 |

---

## 0. 3 分钟自检

```bash
git clone https://github.com/ZZZzzz32164/ticket_agent.git && cd ticket_agent
python -m venv .venv && .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                                     # 期望：20 passed
python -m scripts.verify_evidence                       # 期望：27 项全部 PASS
python -m scripts.verify_evidence --live                # 额外校验运行中的服务（30 项）
python -m scripts.verify_evidence --tests               # 额外真实跑测试后再判定
```

MySQL 双跑（可选，需本机有 MySQL 8）：

```bash
mysql -h127.0.0.1 -P3307 -uroot -p < scripts/mysql_init.sql
$env:DATABASE_URL="mysql+pymysql://ticket:ticket@127.0.0.1:3307/ticket_agent?charset=utf8mb4"
python -m alembic upgrade head && python -m alembic current && python -m alembic check
python -m scripts.seed --reset
python -m scripts.mysql_check                           # 版本/表/行数/Alembic 版本
$env:TEST_DATABASE_URL="mysql+pymysql://ticket:ticket@127.0.0.1:3307/ticket_agent_test?charset=utf8mb4"
python -m pytest tests -q                               # 期望：20 passed
```

服务态验证：`python -m uvicorn app.main:app --port 8000`，浏览器 `http://127.0.0.1:8000/` 用 `kefu01 / 123456` 登录；或 `python -m scripts.verify_evidence --live`。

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
| 业务指标（SQLite） | `evidence/artifacts/stats_overview.json` | `auto_resolve_rate=0.6`（6/10）、`adopt_rate=0.6923`（9/13）、`avg_agent_latency_ms=1482` |
| 业务指标（MySQL） | `evidence/artifacts/stats_mysql.json` | 同一 seed 数据上 `auto_resolve_rate=0.6`；`adopt_rate=0.6429`（9/14，多出的 1 次由冒烟脚本触发、未采纳，属正常波动） |

### 1.6 「无 API Key 或调用失败自动降级为规则分类 + 模板回复」

| 证据类型 | 位置 | 验证 |
|---|---|---|
| 代码 | `app/llm.py:18` `enabled()`；`:22 chat()` 失败抛 `LLMError` | 无 Key 时 `enabled()` 为 False |
| 降级 | `app/agent.py:43` `_rule_classify()`；`:124` `_template_reply()` | 关键词规则 + 模板话术 + 拒答 |
| CI 证据 | `.github/workflows/ci.yml` 中 `LLM_ENABLED: "0"` | 三个 job 都在无 Key 下运行 |
| 本地验证 | `LLM_ENABLED=0 python -m pytest -q` | 20 passed（不触发任何外部调用） |

### 1.7 「docker-compose 一键启动、pytest 20 项通过、GitHub Actions 测试与镜像构建（含 MySQL）」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| 部署 | `docker-compose.yml`：`db`（mysql:8.0，utf8mb4，healthcheck，`./data/mysql` 卷）+ `app`（启动命令 `alembic upgrade head && uvicorn`，`DATABASE_URL` 指向 db，`depends_on: service_healthy`，`JWT_SECRET` 必填） | 数据卷 `./data`，端口 8000 / 3308（容器内 MySQL 3306） |
| Dockerfile | 内置 `HEALTHCHECK`，`COPY migrations` + `alembic.ini`，容器内可直接执行 `alembic upgrade head` | |
| 测试 | `tests/conftest.py` 支持 `TEST_DATABASE_URL` 覆盖；`tests/test_api.py` + `test_agent_rules.py` + `test_llm.py` 共 20 个用例 | 同套测试在 SQLite 与 MySQL 上各 20 passed |
| CI | `.github/workflows/ci.yml`：`test`（SQLite：pytest + seed + smoke）、`mysql`（service + `alembic upgrade/current/check` + pytest）、`docker`（`docker build` + `docker compose up -d --build` + seed + `/health` + `scripts.mysql_check` + 失败日志 + down） | 三 job 见 Actions |
| 自检 | `python -m scripts.verify_evidence --tests` | 现场再跑一遍 pytest 并比对 |

> 诚实边界：本机没有 Docker，容器**未在本机实际启动**；`docker compose up -d --build`（app + MySQL + seed + `/health`）由 CI `docker` job 真实执行并通过，见 CI run `49460499676`（`c0edfe2`）与 `49214285050`（`cc3bdde`）的 `Compose up (app + MySQL)` 与 `Smoke test via compose` 两步。本机 MySQL 是独立实例（`D:\MySQL`，端口 3307），不是容器；compose 容器 db 映射宿主 3308。

### 1.8 「配套离线评估：准确率 / 宏 F1 / 混淆矩阵、引用合法率与 badcase 清单、原始 JSON 可复现」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| 脚本 | `scripts/eval.py`（分类 + 回复两段；`--reply-limit` 控制样本数） | 输出含 `per_class`、`confusion`、`errors`、`samples` |
| 原始产物 | `eval/results/eval_20261213_193842.json` | badcase 5 条（含 gold/pred/confidence/reason） |
| 自检 | `python -m scripts.verify_evidence` | 校验 JSON 含混淆矩阵与错误清单、数字与简历一致 |

### 1.9 「SQLite / MySQL 8 双跑：Alembic 迁移、seed、同套测试、运行态健康检查」

| 证据类型 | 位置 | 实测结果 |
|---|---|---|
| 迁移 | `alembic.ini` + `migrations/env.py` + `migrations/versions/e5475ec4e04c_initial_schema.py` | `alembic upgrade head` → 8 张业务表 + `alembic_version`；`alembic check` → `No new upgrade operations detected.` |
| 库表自检 | `evidence/artifacts/mysql_check.json`（580B，sha256 前缀 `5BA9ABB4CA2FDE74`） | MySQL **8.0.37**，库 `ticket_agent`，9 张表，Alembic 版本 `e5475ec4e04c`；行数 users=5 / tickets=26 / messages=50 / kb_chunks=12 / agent_runs=13 / feedback=10 / ticket_logs=50 |
| 迁移日志 | `evidence/artifacts/alembic_mysql.txt`（1574B，前缀 `81EC2F2ABB2C6524`） | `e5475ec4e04c (head)` + `No new upgrade operations detected.` |
| 运行态 | `evidence/artifacts/health_mysql.json`（106B，前缀 `37602CF3F36420A3`） | `{"status":"ok","db":"mysql","db_ok":true,"llm":true}` |
| 业务指标 | `evidence/artifacts/stats_mysql.json`（696B，前缀 `78D0F136A7AE5752`） | `total=26, auto_resolve_rate=0.6, adopt_rate=0.6429(9/14)` |
| 双跑测试 | `evidence/artifacts/pytest_mysql.txt`（101B，前缀 `3B2356F0CE6F772D`） | `20 passed`（MySQL）；SQLite 见 `pytest.txt` |
| 冒烟 | `evidence/artifacts/smoke_mysql.txt`（1505B，前缀 `C59FD81FEC3A0D4C`） | 健康 → 登录 → 列表 26 → 分类 → 建议 200 |
| 复现命令 | 见第 0 节 | `mysql_check.py` 支持 `--out` 直接产出 JSON |

### 1.10 「按问题清单修复：安全默认值 / 评估隔离 / LLM 重试策略 / 依赖锁定 / 20 个测试双跑」

| 证据类型 | 位置 | 说明 |
|---|---|---|
| JWT 启动校验 | `app/config.py`（未设置时 `secrets.token_urlsafe(48)`；<32 字节启动 `RuntimeError`） | 本地 `.env` 已轮换为 75 字符随机串；`tests/conftest.py` 用 ≥32 字节测试密钥 |
| CORS 白名单 | `app/config.py` `CORS_ORIGINS` + `app/main.py` | 默认 `http://127.0.0.1:8000,http://localhost:8000`，不再 `allow_origins=["*"]` |
| 权限收紧 | `app/routers/kb.py`（检索需职员登录）、`app/routers/tickets.py`（客户改优先级/分类 403）、`app/routers/agent_api.py`（`ticket_id` 不存在 404） | 对应单测：未登录 401 / 客户 403 / 404 |
| 评估隔离 | `app/agent.py` `classify(..., log=True)`、`suggest_reply(..., log=True)`；`scripts/eval.py` 传 `log=False` | `test_agent_calls_can_skip_run_log`：调用前后 `AgentRun` 计数不变 |
| 拒答阈值统一 | `app/agent.py should_refuse()`（`run_triage` 与 `suggest_reply` 共用） | `test_should_refuse_threshold`：2.99 拒 / 3.0 不拒 |
| LLM 重试策略 | `app/llm.py` 只重试 429 / 5xx / 网络异常，4xx 直接 `LLMError` | `tests/test_llm.py`：400 仅 1 次调用；503 后成功共 2 次 |
| compose 端口与密钥 | `docker-compose.yml`：`3308:3306`；`JWT_SECRET:?` 必填校验；CI docker job 注入 `JWT_SECRET` | `verify_evidence.py` 静态检查 |
| 依赖锁定 | `requirements.txt` 12 个直接依赖全部 `==` | `verify_evidence.py` 静态检查 |
| 测试 12 → 20 | `tests/test_api.py`（新增 4 个 + 知识库鉴权/拒答断言）、`tests/test_agent_rules.py`、`tests/test_llm.py` | SQLite / MySQL 各 `20 passed`；产物哈希见 §2 |
| 日期分桶修复（前一步） | `app/routers/stats.py`：`str(k)` 统一 SQLite（str）/ MySQL（date）键 | `test_stats_daily_buckets_by_date`，SQLite + MySQL 双跑通过 |

---

## 2. 产物索引（含哈希，便于核对未被篡改）

| 产物 | 大小 | SHA256 前缀 | 说明 |
|---|---|---|---|
| `eval/results/eval_20261213_193842.json` | 9710 B | `FFF9E9563E7EBEC5` | 分类 + 回复评估原始结果 |
| `evidence/artifacts/stats_overview.json` | 928 B | `F6013F300588D0FE` | SQLite `--reset` 后从运行中服务抓取的业务指标 |
| `evidence/artifacts/pytest.txt` | 101 B | `EA6D7377FF4BD9AE` | 本地 SQLite pytest 原始输出（20 passed，UTF-8） |
| `evidence/artifacts/mysql_check.json` | 580 B | `5BA9ABB4CA2FDE74` | MySQL 版本/表/行数/Alembic 版本 |
| `evidence/artifacts/health_mysql.json` | 106 B | `37602CF3F36420A3` | MySQL 运行态 `/health` |
| `evidence/artifacts/stats_mysql.json` | 696 B | `78D0F136A7AE5752` | MySQL 运行态业务指标 |
| `evidence/artifacts/pytest_mysql.txt` | 101 B | `3B2356F0CE6F772D` | MySQL pytest 原始输出（20 passed） |
| `evidence/artifacts/alembic_mysql.txt` | 1574 B | `81EC2F2ABB2C6524` | alembic current/check 输出 |
| `evidence/artifacts/smoke_mysql.txt` | 1505 B | `C59FD81FEC3A0D4C` | MySQL 上 `smoke.py` 冒烟输出 |
| `docs/shot_login.png` | 376469 B | `54B1A96FA01BCAAB` | 登录页（产品定位） |
| `docs/shot_board.png` | 110757 B | `108F8EEE926702D2` | 客服工作台：列表/AI 决策/统计卡 |
| `docs/shot_detail.png` | 130338 B | `C3D73228D3174FB0` | AI 建议卡：决策依据 + 引用来源 + 采纳按钮 |
| `docs/shot_report.png` | 87926 B | `D8B0AF3624A059A0` | 运营报表：分类/状态分布 + 7 日趋势 + 指标 |

业务指标口径（SQLite 版 `evidence/artifacts/stats_overview.json`，基于 `python -m scripts.seed --reset` 的 26 条**模拟**工单）：

```json
{"total":26,"open":16,"closed":10,"auto_resolved":6,"auto_resolve_rate":0.6,
 "suggest_count":13,"adopt_count":9,"adopt_rate":0.6923,"avg_agent_latency_ms":1482,
 "by_decision":{"auto":6,"suggest":17,"escalate":3}}
```

> 自动解决率 = 已关闭且 `ai_resolved=True` 的工单 / 已关闭工单 = 6/10；采纳率 = 采纳 AI 草稿数 / AI 建议数 = 9/13。
> **这些是演示数据指标，不是线上真实业务数据**；面试时应表述为"在 26 条模拟工单的演示库中测得"。

---

## 3. 未入仓证据（需要线下扫描）

| 简历表述 | 需要的材料 | 建议存放 |
|---|---|---|
| 正大杯全国大学生市场调查与分析大赛 省三等奖 | 获奖证书扫描件 / 官网获奖名单截图 | `交付文件/证书/正大杯-省三等奖.pdf` |
| 全国计算机等级（MS Office） | 证书扫描件 | `交付文件/证书/计算机等级.pdf` |
| 英语四级 | 成绩单截图 | `交付文件/证书/CET4.pdf` |
| 浙江农林大学 数据科学与大数据技术（2023.09–2027.06） | 学信网学籍在线验证报告 / 学生证 | `交付文件/证书/学籍验证.pdf` |

> 这部分仓库无法自动验证，投递前请补齐；面试官若追问"证书呢"，能当场拿出扫描件即可。

---

## 4. 已知边界（建议面试时主动说，反而加分）

1. **样本小**：分类测试集 26 条，`exchange`（2 条）、`other`（3 条）的 F1 0.5 参考价值有限；真实场景需要几百到上千条标注。
2. **指标是演示数据**：60% 自动解决率、69.2% 采纳率来自 26 条种子工单，用于证明"系统能算、能看板、能归因"，不代表线上效果。
3. **知识库规模小**：12 篇自编售后政策；生产需要版本化、权限、失效策略与增量索引。
4. **容器本机未跑通**：本机没有 Docker；镜像构建与 `docker compose up` 起栈冒烟由 CI 的 `docker` job 验证（见 Actions），本机只验证了源码 + 本机 MySQL 实例这条路径。
5. **检索是 BM25 + 词面匹配**：没有向量召回；升级路径已在 `app/rag.py` 预留 `Retriever` 抽象（面试可讲"下一步接 embedding + RRF"）。
6. **MySQL 只做到双跑与正确性验证**：迁移、seed、同套测试、健康检查都通过；**并发压测、慢查询与索引调优、主从/连接池上限**尚未做，面试要主动区分"能双跑"和"生产级数据库运维"。
7. **本机 MySQL 是独立实例**：`D:\MySQL`（端口 3307，root/root，账号 ticket/ticket），为避开 C 盘空间单独初始化，不是机房/容器方案；compose 容器 db 映射宿主 3308；CI 里用的是 `mysql:8.0` service。

---

## 5. 与简历一一对应的自检结果

运行 `python -m scripts.verify_evidence` 会输出下表（当前仓库状态，**27 项**；加 `--live` 会再追加 3 项在线检查，共 30 项）：

| # | 检查项 | 结果 |
|---|---|---|
| 1 | REST 接口数 = 19 | ✅ PASS |
| 2 | 数据表数 = 8 | ✅ PASS |
| 3 | 分类准确率与简历一致（±0.05） | ✅ PASS |
| 4 | 分类宏 F1 与简历一致（±0.05） | ✅ PASS |
| 5 | 引用合法率 ≥ 95% | ✅ PASS |
| 6 | 评估 JSON 含混淆矩阵/错误清单 | ✅ PASS |
| 7–10 | 四张截图存在 | ✅ PASS |
| 11 | CI 含 pytest 与镜像构建 | ✅ PASS |
| 12 | CI docker job 含 compose 起栈验证 | ✅ PASS |
| 13 | compose 编排 app + MySQL（db 服务 + 自动迁移） | ✅ PASS |
| 14 | compose 端口避冲突且强制 JWT_SECRET | ✅ PASS |
| 15 | Alembic 迁移可用（ini + versions） | ✅ PASS |
| 16 | 依赖含 pymysql / alembic / cryptography | ✅ PASS |
| 17 | requirements 依赖版本全部锁定（==） | ✅ PASS |
| 18 | README 链接证据链 | ✅ PASS |
| 19 | 安全默认值：JWT 启动校验 + CORS 白名单 | ✅ PASS |
| 20 | pytest 记录为 20 passed（SQLite） | ✅ PASS |
| 21 | MySQL 实例与迁移已实测（8.0.37，9 表，行数匹配） | ✅ PASS |
| 22 | `/health` 在 MySQL 上返回 `db=mysql` | ✅ PASS |
| 23 | MySQL 上 pytest 20 passed | ✅ PASS |
| 24 | `alembic current` = head 且 `check` 无漂移 | ✅ PASS |
| 25 | 自动解决率 = 60%（SQLite 种子） | ✅ PASS |
| 26 | AI 采纳率 = 69.2%（9/13，SQLite 种子） | ✅ PASS |
| 27 | 当前分支 main 且有提交 | ✅ PASS |
| +1 | 本地服务 `/health` 正常（`--live`） | ✅ PASS |
| +2 | 在线数据库类型可识别（sqlite/mysql）（`--live`） | ✅ PASS |
| +3 | 在线统计与证据一致（容差）（`--live`） | ✅ PASS |

> 每次改动后重跑该脚本；任何一项 FAIL 都不应带着投递。
