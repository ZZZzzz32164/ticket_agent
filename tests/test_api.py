# -*- coding: utf-8 -*-
"""接口级测试：鉴权、权限隔离、工单状态机、Agent 兜底、知识库、报表。"""


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_login_and_me(client, staff):
    r = client.get("/api/auth/me", headers=staff["agent1"])
    assert r.status_code == 200
    assert r.json()["role"] == "agent"


def test_unauthorized(client):
    assert client.get("/api/tickets").status_code == 401


def test_customer_create_ticket_with_triage(client, customer):
    r = client.post(
        "/api/tickets",
        headers=customer,
        json={"title": "退款三天没到账", "content": "退款申请通过了，钱还没到，订单 123，金额 199 元", "amount": 199},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ticket"]["category"] == "refund"
    assert data["ticket"]["ai_decision"] in ("auto", "suggest", "escalate")
    assert "confidence" in data["triage"]["classify"]


def test_customer_cannot_see_others_ticket(client, customer, staff):
    r = client.post("/api/tickets", headers=customer, json={"title": "测试隔离", "content": "内容"})
    ticket_id = r.json()["ticket"]["id"]
    # 另一个客户
    r2 = client.post("/api/auth/register", json={"username": "cust2", "password": "123456", "name": "客户乙"})
    other = {"Authorization": "Bearer " + r2.json()["token"]}
    assert client.get("/api/tickets/%d" % ticket_id, headers=other).status_code == 403
    assert client.get("/api/tickets/%d" % ticket_id, headers=staff["agent1"]).status_code == 200


def test_state_machine_rejects_illegal_transition(client, customer):
    r = client.post("/api/tickets", headers=customer, json={"title": "状态机测试", "content": "测试"})
    tid = r.json()["ticket"]["id"]
    # new -> waiting_customer 不合法
    r = client.patch("/api/tickets/%d" % tid, headers=customer, json={"status": "waiting_customer"})
    assert r.status_code in (400, 403)


def test_agent_assign_and_process(client, customer, staff):
    r = client.post("/api/tickets", headers=customer, json={"title": "换货尺码问题", "content": "尺码大了想换"})
    tid = r.json()["ticket"]["id"]
    me = client.get("/api/auth/me", headers=staff["agent1"]).json()
    r = client.patch("/api/tickets/%d" % tid, headers=staff["agent1"], json={"assignee_id": me["id"]})
    assert r.status_code == 200 and r.json()["status"] == "assigned"
    r = client.patch("/api/tickets/%d" % tid, headers=staff["agent1"], json={"status": "processing"})
    assert r.status_code == 200


def test_customer_can_close_waiting_ticket(client, customer, staff):
    r = client.post("/api/tickets", headers=customer, json={"title": "确认关闭测试", "content": "已解决"})
    tid = r.json()["ticket"]["id"]
    me = client.get("/api/auth/me", headers=staff["agent1"]).json()
    client.patch("/api/tickets/%d" % tid, headers=staff["agent1"], json={"assignee_id": me["id"]})
    client.patch("/api/tickets/%d" % tid, headers=staff["agent1"], json={"status": "processing"})
    client.patch("/api/tickets/%d" % tid, headers=staff["agent1"], json={"status": "waiting_customer"})
    r = client.patch("/api/tickets/%d" % tid, headers=customer, json={"status": "closed"})
    assert r.status_code == 200 and r.json()["status"] == "closed"


def test_kb_ingest_and_search(client, staff):
    r = client.post(
        "/api/kb/ingest",
        headers=staff["boss"],
        json={"title": "测试政策", "content": "质量问题退货由商家承担来回运费，上限二十元。"},
    )
    assert r.status_code == 200, r.text
    # 知识库检索需要登录（员工），未登录 401
    r = client.get("/api/kb/search", params={"q": "质量问题 运费 谁承担"})
    assert r.status_code == 401
    r = client.get("/api/kb/search", params={"q": "质量问题 运费 谁承担"}, headers=staff["agent1"])
    assert r.status_code == 200
    assert r.json()["hits"], "应该有检索结果"
    # 普通客服不能录入知识库
    r = client.post("/api/kb/ingest", headers=staff["agent1"], json={"title": "x", "content": "y"})
    assert r.status_code == 403


def test_agent_suggest_refuses_without_kb(client, customer, staff):
    client.post(
        "/api/kb/ingest",
        headers=staff["boss"],
        json={"title": "无关政策", "content": "本条款仅说明会员等级权益，不涉及任何售后处理。"},
    )
    # 用 BM25 完全命不中的描述触发拒答（"坏了" 这类常见词会被政策文档弱命中，不适合做拒答用例）
    r = client.post(
        "/api/tickets",
        headers=customer,
        json={"title": "zzzzqqqq", "content": "xxyyzz wwvvuu"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["ticket"]["ai_decision"] == "escalate"
    tid = r.json()["ticket"]["id"]
    r = client.post("/api/tickets/%d/suggest" % tid, headers=staff["agent1"])
    assert r.status_code == 200, r.text
    data = r.json()
    assert "draft" in data
    assert data["draft"]["refuse"] is True
    assert data["decision"]["decision"] == "escalate"


def test_stats_overview(client, staff):
    r = client.get("/api/stats/overview", headers=staff["boss"])
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 1
    assert "by_status" in body and "by_category" in body


def test_stats_daily_buckets_by_date(client, staff, customer):
    """SQLite / MySQL 双跑回归：daily 按日期分桶必须命中。

    MySQL 的 func.date() 返回 datetime.date，而 SQLite 返回字符串；
    若字典键不统一，MySQL 下 created/closed 会全部查不到（恒为 0）。
    """
    from datetime import datetime, timedelta

    from app.db import SessionLocal
    from app.models import Ticket, User

    headers = staff["boss"]
    before = {
        row["date"]: row
        for row in client.get("/api/stats/daily", params={"days": 3}, headers=headers).json()
    }

    db = SessionLocal()
    try:
        cust = db.query(User).filter(User.username == "cust1").first()
        assert cust is not None
        today = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)
        db.add(
            Ticket(
                order_no="DAILY-1",
                title="昨日工单（daily 回归）",
                content="daily 测试",
                customer_id=cust.id,
                status="closed",
                created_at=yesterday,
                closed_at=yesterday + timedelta(hours=2),
            )
        )
        db.add(
            Ticket(
                order_no="DAILY-2",
                title="今日工单（daily 回归）",
                content="daily 测试",
                customer_id=cust.id,
                status="closed",
                created_at=today,
                closed_at=today + timedelta(hours=1),
            )
        )
        db.commit()
    finally:
        db.close()

    r = client.get("/api/stats/daily", params={"days": 3}, headers=headers)
    assert r.status_code == 200, r.text
    rows = {row["date"]: row for row in r.json()}
    assert len(rows) == 3
    for day in (yesterday.date().isoformat(), today.date().isoformat()):
        assert day in rows
        assert rows[day]["created"] == before[day]["created"] + 1
        assert rows[day]["closed"] == before[day]["closed"] + 1
    # 客户无权查看报表
    assert client.get("/api/stats/daily", headers=customer).status_code == 403


def test_agent_classify_validates_ticket_id(client, staff):
    """MySQL 外键会拦非法 ticket_id，因此入口必须先校验并返回 404 而不是 500。"""
    r = client.post(
        "/api/agent/classify",
        headers=staff["agent1"],
        json={"text": "我要退款", "ticket_id": 999999},
    )
    assert r.status_code == 404
    r = client.post("/api/agent/classify", headers=staff["agent1"], json={"text": "我要退款"})
    assert r.status_code == 200
    assert r.json()["category"] == "refund"


def test_customer_cannot_change_priority_or_category(client, customer):
    r = client.post("/api/tickets", headers=customer, json={"title": "客户改字段测试", "content": "测试内容"})
    tid = r.json()["ticket"]["id"]
    assert client.patch("/api/tickets/%d" % tid, headers=customer, json={"priority": "high"}).status_code == 403
    assert client.patch("/api/tickets/%d" % tid, headers=customer, json={"category": "refund"}).status_code == 403


def test_agent_calls_can_skip_run_log(client, customer):
    """离线评估传 log=False：分类 / 建议回复不写 AgentRun，不污染业务报表指标。"""
    from app import agent
    from app.db import SessionLocal
    from app.models import AgentRun, Ticket

    r = client.post("/api/tickets", headers=customer, json={"title": "免日志调用", "content": "退款多久到账"})
    tid = r.json()["ticket"]["id"]
    db = SessionLocal()
    try:
        before = db.query(AgentRun).count()
        t = db.get(Ticket, tid)
        agent.classify(db, "测试分类", ticket_id=tid, log=False)
        agent.suggest_reply(db, t, log=False)
        assert db.query(AgentRun).count() == before
    finally:
        db.close()


def test_tickets_pagination(client, staff):
    r = client.get("/api/tickets", params={"page": 1, "page_size": 2}, headers=staff["agent1"])
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 2
    assert len(body["items"]) == 2
    assert body["page"] == 1 and body["page_size"] == 2
    r2 = client.get("/api/tickets", params={"page": 2, "page_size": 2}, headers=staff["agent1"])
    assert r2.status_code == 200
    ids1 = {t["id"] for t in body["items"]}
    ids2 = {t["id"] for t in r2.json()["items"]}
    assert ids1.isdisjoint(ids2)
