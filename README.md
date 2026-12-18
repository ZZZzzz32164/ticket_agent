# Ticket Agent · AI 客服工单智能处理平台

> 给中小电商客服团队用的工单系统：**AI 先分类、先起草，人只做确认。**

一个面向中小电商客服团队的售后工单系统：客户提单后自动分类与定级；客服处理时可检索售后政策、生成带引用的回复草稿，并按置信度 / 金额 / 情绪 / 优先级决定「可自动处理 / 建议后人工确认 / 转人工」；客服采纳或修改后发送，关单后进入报表统计。

技术栈：**Python · FastAPI · SQLAlchemy · MySQL 8 / SQLite（Alembic 迁移）· Vue3 + Element Plus · DeepSeek API · pytest · Docker**

> 指标与复现记录见 [docs/VERIFICATION.md](docs/VERIFICATION.md)：各数字对应的代码位置、原始输出与复现命令。
> 指标核对脚本：`python -m scripts.check_metrics`（可选 `--tests` 真实跑测试、`--live` 校验运行中的服务）。

![工单工作台](docs/shot_board.png)
![AI 建议回复与引用溯源](docs/shot_detail.png)
![运营报表](docs/shot_report.png)

---

## 1. 它解决什么问题

| | 改造前 | 改造后 |
|---|---|---|
| 分类/定级 | 客服凭经验看标题，新人要培训两周 | LLM 结构化输出意图/优先级/情绪/金额，落库可审计 |
| 回复 | 翻文档、复制粘贴，口径不一 | 政策知识库检索 + 强制 `[n]` 引用 + 越界回退模板，检索不到就拒答转人工 |
| 人机分工 | 全人工 | 高置信度且金额小 → 标记为可自动处理（草稿仍由客服确认发送）；其余 → 建议后人工确认；差评/投诉/大额/低置信 → 转人工 |
| 复盘 | 拍脑袋 | 采纳率、自动解决率、平均响应/处理时长、分类分布、7 日趋势 |

所有 AI 结论都带**置信度与决策依据**并写入 `agent_runs` 表，客服能看到"为什么这样建议"，主管能看到"AI 到底有没有变好"。

## 2. 功能

**业务侧（不依赖 AI 也能用）**

- 工单 CRUD、状态机（待受理 → 处理中 → 待客户确认 → 已关闭 / 已升级）、操作日志
- 角色权限：客户（提单/看自己的）/ 客服（处理、采纳建议、转人工）/ 主管（分派、报表、知识库）
- 工作台：筛选（状态/分类/优先级/关键词）、只看我的、分页；详情抽屉内对话时间线与状态流转
- 运营报表：分类/状态分布、近 7 日新增与关闭、平均响应与处理时长、AI 采纳率与自动解决率
- 知识库：Markdown 政策文档导入、切块、BM25 检索、来源可回查

**AI 侧**

- `POST /api/agent/classify`：意图（退款/换货/物流/质量/发票/其他）+ 优先级 + 情绪 + 金额 + 置信度
- `POST /api/tickets/{id}/suggest`：检索政策 → 生成 ≤150 字草稿 → 每个结论带 `[n]` → 校验引用是否越界/缺失 → 不合格回退模板；检索分低于阈值直接拒答
- 建单（`POST /api/tickets`）时执行「分类 → 检索判无依据 → 决策」，把分类/决策写回工单；草稿在调用 `POST /api/tickets/{id}/suggest` 时生成；`GET /api/agent/runs` 可回查每次运行
- 决策规则（阈值均可 `.env` 覆盖）：置信度 `< 0.80`、金额 `> 300`、情绪为负或优先级为 `high/urgent` → 不自动；其余标记为 `auto`（自动处理标签，草稿仍由客服确认发送）；检索无命中或最高分低于阈值 → 拒答并转人工
- 降级：未配置 API Key 或调用失败 → 规则分类 + 模板回复，功能不中断

## 3. 架构

```mermaid
flowchart LR
  B[Vue3 前端<br/>登录/工作台/报表] -->|JWT| A[FastAPI]
  A --> DB[(SQLite / MySQL)]
  A --> R[RAG 检索<br/>jieba BM25 + 切块]
  A --> L[DeepSeek API]
  A --> G[Agent 编排<br/>classify → retrieve → draft → decide]
  G --> AR[(agent_runs 全链路日志)]
  R --> KB[(政策知识库 12 篇)]
```

一次"生成建议回复"的完整链路：

```
工单 → 分类(LLM, JSON) → 检索(标题+正文+最近客户消息) → 命中?
  ├─ 否 / 最高分 < 3.0 → 拒答（建议转人工）
  └─ 是 → 拼 3 条政策上下文 → 生成草稿 → 引用校验
            ├─ 引用缺失/越界 → 回退模板（引用第 1 条）
            └─ 通过 → 决策(置信度/金额/情绪) → 前端展示依据
```

## 4. 指标（可复现）

> 全部由仓库内脚本产出，原始 JSON 在 `eval/results/`。

| 指标 | 数值 | 复现 |
|---|---|---|
| 意图分类准确率 / 宏 F1 | **80.8% / 0.752**（26 条工单测试集） | `py -3.12 scripts/eval.py` |
| 回复引用合法率 | **100%**（8 条生成回复，引用序号均在检索结果内，无越界） | 同上 |
| 拒答率（政策覆盖不到时） | **12.5%**（1/8 自动转人工） | 同上 |
| 分类平均延迟 | **2584 ms/条**（DeepSeek API） | 同上 |
| 自动解决率（演示数据） | **60.0%** | `/api/stats/overview` |
| AI 建议采纳率（演示数据） | **69.2%**（9/13） | 同上 |
| 单元 + 接口测试 | **20 passed**（SQLite / MySQL 双跑） | `pytest -q` |

说明：演示数据为 26 条模拟工单 + 12 篇政策文档（`scripts/seed.py`、`data/kb/`），指标用于展示评估方法与链路有效性，不代表线上效果。上述指标在 **SQLite** 种子库上测得；**MySQL 8** 上同一套迁移 + seed + 测试的实测结果见 [docs/VERIFICATION.md](docs/VERIFICATION.md) 第 1.9 节。

## 5. 快速开始

### 方式 A：SQLite（零依赖，最低门槛）

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS: source .venv/bin/activate
pip install -r requirements.txt

copy .env.example .env          # 填 DEEPSEEK_API_KEY（不填降级规则模式）与 JWT_SECRET（>=32 字节，生成见 .env.example）

py -3.12 -m scripts.seed --reset
py -3.12 -m uvicorn app.main:app --port 8000
```

### 方式 B：MySQL 8 + Alembic（真实数据库）

```bash
# 1) 起 MySQL 8（示例为独立实例，端口 3307；也可用现有实例改端口）
# 2) 建库建账号
mysql -h127.0.0.1 -P3307 -uroot -p < scripts/mysql_init.sql

# 3) 指向 MySQL 并执行迁移（建 8 张业务表 + alembic_version）
$env:DATABASE_URL="mysql+pymysql://ticket:ticket@127.0.0.1:3307/ticket_agent?charset=utf8mb4"
py -3.12 -m alembic upgrade head
py -3.12 -m scripts.seed --reset
py -3.12 -m uvicorn app.main:app --port 8000
```

macOS / Linux 把 `$env:DATABASE_URL=...` 换成 `export DATABASE_URL=...`。

- 迁移检查：`py -3.12 -m alembic current`（应为 `e5475ec4e04c (head)`）、`alembic check`（应输出 `No new upgrade operations detected.`）
- 库表检查：`py -3.12 -m scripts.mysql_check`（版本 / 表清单 / 各表行数 / Alembic 版本）
- 双跑测试：`$env:TEST_DATABASE_URL="mysql+pymysql://ticket:ticket@127.0.0.1:3307/ticket_agent_test?charset=utf8mb4"; py -3.12 -m pytest tests -q`

> MySQL 数据与日志全部落在 `D:\MySQL`（可改），不占 C 盘；Windows 下用 `mysqld --defaults-file=D:\MySQL\my.ini` 启动，库为 `ticket_agent` / `ticket_agent_test`，账号 `ticket/ticket`。


打开 <http://127.0.0.1:8000/>，演示账号密码均为 `123456`：

![登录页](docs/shot_login.png)

| 角色 | 账号 | 说明 |
|---|---|---|
| 客服 | `kefu01` / `kefu02` | 处理工单、生成 AI 建议、采纳 |
| 主管 | `zhuguan` | 全量工单、报表、知识库、分派 |
| 客户 | `xiaolin` / `chenyu` | 提交工单、查看自己的记录 |

### 方式 C：Docker Compose（app + MySQL 一条命令）

```bash
# 1) 设置 JWT_SECRET（>=32 字节；compose 未设置会直接报错；也可写进 .env 由 compose 自动读取）
$env:JWT_SECRET=(py -3.12 -c "import secrets; print(secrets.token_urlsafe(48))")
docker compose up -d --build
docker compose exec app python -m scripts.seed --reset
# 打开 http://127.0.0.1:8000/ ；数据卷在 ./data（MySQL 数据在 ./data/mysql，宿主端口 3308）
```

compose 里两个服务：`db`（mysql:8.0，utf8mb4，healthcheck，宿主 **3308** → 容器 3306，避免与本机 3307 实例冲突）+ `app`（启动时自动 `alembic upgrade head` 再起 uvicorn，依赖 db 健康后启动）；`JWT_SECRET` 为必填环境变量。

## 6. 测试

```bash
pytest -q                    # 20 个测试：鉴权、权限隔离、状态机、知识库（检索需登录）、Agent 降级/规则、daily 报表、分页、评估隔离、LLM 重试
py -3.12 scripts/smoke.py    # 末尾到末尾冒烟：健康检查 → 登录 → 列表 → 分类 → 建议

# 同一套测试在 MySQL 上再跑一遍
$env:TEST_DATABASE_URL="mysql+pymysql://ticket:ticket@127.0.0.1:3307/ticket_agent_test?charset=utf8mb4"
py -3.12 -m pytest tests -q
```

## 7. 主要接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（db / llm 状态） |
| GET | `/` | 前端页面（静态资源托管于 `/static`） |
| POST | `/api/auth/register` | 注册（客户角色） |
| POST | `/api/auth/login` | JWT 登录 |
| GET | `/api/auth/me` | 当前登录用户 |
| GET | `/api/auth/users` | 客服 / 主管列表（分派用，需职员权限） |
| POST | `/api/tickets` | 新建工单，提交后立即做 AI 分类 / 定级 / 分流 |
| GET | `/api/tickets` | 工单列表（状态 / 分类 / 优先级 / 关键词 / 只看我的 / 分页） |
| GET | `/api/tickets/{id}` | 工单详情（消息时间线、AI 依据） |
| PATCH | `/api/tickets/{id}` | 修改状态 / 分派 / 优先级 / 分类（按角色校验，客户只能改状态确认关闭） |
| POST | `/api/tickets/{id}/messages` | 追加消息；采纳 AI 草稿时写 `is_ai_draft=true` |
| POST | `/api/tickets/{id}/suggest` | 基于工单上下文生成带 `[n]` 引用的建议回复（可拒答） |
| POST | `/api/tickets/{id}/feedback` | 对 AI 建议 / 回复打分反馈 |
| POST | `/api/agent/classify` | 仅做分类 + 定级 + 情绪（不写回工单；带 `ticket_id` 时校验存在，否则 404） |
| GET | `/api/agent/runs` | Agent 运行记录（审计 / 调试） |
| GET | `/api/kb/search` | 售后政策知识库检索（返回片段与分数，需职员登录） |
| POST | `/api/kb/ingest` | 导入 Markdown 文档并入库 |
| POST | `/api/kb/reindex` | 重建知识库索引 |
| GET | `/api/kb/docs` | 知识库文档列表 |
| GET | `/api/stats/overview` | 报表总览（工单量 / 状态 / 分类 / AI 指标） |
| GET | `/api/stats/daily` | 近 N 日工单新增 / 关闭趋势 |

## 8. 关键设计取舍

- **不用 LangChain/LangGraph**：编排只有 4 步，自研 200 行更可控——尤其"引用校验失败必须回退模板"这种业务约束，框架里反而绕。LangGraph 对照版列入 Roadmap。
- **强制引用 + 拒答**：宁可回答"建议转人工"，也不让模型编政策时效。引用校验用正则提取 `[n]`，与检索结果下标比对，越界/缺失即回退模板。
- **阈值 0.80 / 300 元 / 3.0**：置信度低说明分类不确定；金额大保证不误退款；检索分低说明政策覆盖不到。三个条件任一不满足都不自动，宁可多转人工。
- **SQLite 起步、MySQL 双跑**：演示零依赖；生产路径用 MySQL 8 + Alembic 迁移（`migrations/`），CI 里 SQLite 与 MySQL 两套测试并行跑。SQLAlchemy 层不写方言特性，切库只改 `DATABASE_URL`；迁移文件由 `alembic revision --autogenerate` 生成、`alembic check` 防止模型漂移。
- **前端手写 Vue 无构建**：单文件可读可改、本地 vendor 无网络依赖，方便阅读和修改；生产可换 Vite + 组件库。
- **降级优先**：无 Key / 超时 / 429 时规则分类 + 模板回复，并把 `source`、失败原因写进 `agent_runs`，保证演示与 CI 稳定。
- **安全与健壮性**：`JWT_SECRET` 启动校验（≥32 字节，未设置时生成临时随机串）；CORS 仅允许 `CORS_ORIGINS` 白名单；知识库检索需职员登录；客户不能改优先级/分类；离线评估调用 `log=False` 不写 `AgentRun`、不污染业务报表；LLM 只对 429 / 5xx / 网络异常重试（4xx 立即失败）。

## 9. 目录结构

```
ticket_agent/
├─ app/
│  ├─ main.py          FastAPI 入口、静态页、异常处理
│  ├─ models.py        users/tickets/messages/kb_docs/kb_chunks/agent_runs/ticket_logs/feedback
│  ├─ agent.py         分类 / 检索 / 草稿 / 决策 编排（可降级）
│  ├─ rag.py           jieba 分词 + BM25 + 切块 + 引用校验
│  ├─ llm.py           DeepSeek 调用（超时、重试、JSON 模式）
│  ├─ routers/         auth / tickets / agent_api / kb / stats
│  └─ security.py      JWT + bcrypt
├─ migrations/          Alembic 迁移（versions/e5475ec4e04c_initial_schema.py）
├─ alembic.ini          迁移配置（从 app.config.DB_URL 读取连接）
├─ static/             无构建 Vue3 前端（本地 vendor）
├─ data/kb/            12 篇售后政策 Markdown
├─ scripts/            seed.py / smoke.py / eval.py / mysql_check.py / mysql_init.sql / check_metrics.py
├─ tests/              pytest（20 项，SQLite / MySQL 双跑）
├─ eval/results/       分类与引用评估原始 JSON
├─ verification/artifacts/ 指标、MySQL 双跑、pytest 的原始产物
├─ Dockerfile · docker-compose.yml（app + mysql:8.0）· .github/workflows/ci.yml
```

## 10. 已知限制 / Roadmap

- [x] MySQL 8 接入：Alembic 迁移、seed、SQLite / MySQL 双跑测试（本地 + CI）
- [x] 工程加固：安全默认值（JWT / CORS / 知识库鉴权 / 客户字段权限）、评估隔离、LLM 重试策略、依赖锁定、compose 端口与 JWT 必填、20 个测试双跑
- [ ] LangGraph 版本 Agent（对比自研编排的可观测性差异）
- [ ] MCP Server：把查订单/查政策/建退款暴露为标准工具
- [ ] MySQL 并发压测与慢查询/索引优化（当前只做了正确性与双跑验证）
- [ ] SSE 流式生成草稿（当前一次性返回）
- [ ] 真实语料替换模拟工单，重跑评估
