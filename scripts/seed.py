# -*- coding: utf-8 -*-
"""初始化演示数据：账号、知识库、历史工单与消息、AI 运行记录。

用法：
    py -3.12 -m scripts.seed          # 库为空时灌入
    py -3.12 -m scripts.seed --reset  # 清库重灌（会删除 data/ticket_agent.db）
"""
import os
import random
import sys
from datetime import datetime, timedelta

os.environ.setdefault("LLM_ENABLED", "0")  # 灌数据走规则分类，不烧 token

from sqlalchemy import text  # noqa: E402

from app import rag  # noqa: E402
from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.models import AgentRun, Feedback, KbChunk, KbDoc, Message, Ticket, TicketLog, User  # noqa: E402
from app.routers.kb import load_kb_dir  # noqa: E402
from app.security import hash_password  # noqa: E402

random.seed(42)

USERS = [
    ("xiaolin", "小林", "customer"),
    ("chenyu", "陈宇", "customer"),
    ("kefu01", "客服小周", "agent"),
    ("kefu02", "客服小杨", "agent"),
    ("zhuguan", "王主管", "supervisor"),
]

TICKETS = [
    ("买的羽绒服穿了一次袖子跑绒，能退吗", "上周买的羽绒服，穿了一次袖子就开始跑绒，吊牌剪了还能退吗？订单 20261203001，金额 699 元。", "quality", "high", 699.0, "closed", 9),
    ("快递显示签收但我没收到", "快递显示已签收，但我根本没收到，打快递员电话也不接。订单 20261205002，金额 129 元。", "logistics", "urgent", 129.0, "processing", 7),
    ("想开一张公司抬头的专票", "订单完成后一直没找到开票入口，麻烦开一张增值税专用发票，抬头是杭州某某科技有限公司。", "invoice", "low", 1599.0, "waiting_customer", 6),
    ("尺码买大了想换小一码", "卫衣买大了，想换 M 码，吊牌还在没穿过。订单 20261206003。", "exchange", "normal", 259.0, "closed", 6),
    ("退款三天了还没到账", "退款申请 3 天前就通过了，我的银行卡还没到账，是不是漏打了？订单 20261204004，金额 89 元。", "refund", "high", 89.0, "processing", 5),
    ("收到货发现外包装破损", "快递盒压扁了，里面的杯子碎了一个，拍了开箱视频，怎么补发？订单 20261207005。", "quality", "high", 156.0, "closed", 5),
    ("降价了能补差价吗", "前天买的外套今天降价 80 元，还在 15 天内，能申请价保吗？订单 20261208006，金额 429 元。", "refund", "normal", 429.0, "closed", 4),
    ("生鲜收到有异味", "买的虾仁收到有异味，冰袋也化了，要求退款。订单 20261208007，金额 68 元。", "quality", "urgent", 68.0, "escalated", 4),
    ("一直显示待发货", "下单 5 天了还是待发货，什么时候能发？订单 20261208008，金额 239 元。", "logistics", "high", 239.0, "processing", 4),
    ("退货后运费谁出", "衣服不喜欢想退，客服说要扣 12 元运费，这个合理吗？订单 20261209009，金额 199 元。", "refund", "normal", 199.0, "closed", 3),
    ("发票抬头开错了", "发票抬头写错了一个字，能作废重开吗？订单 20261209010。", "invoice", "low", 88.0, "closed", 3),
    ("换货后颜色还是发错", "换了一次货，颜色还是发错，已经第二次了，很生气，要求退款并投诉。订单 20261209011，金额 358 元。", "exchange", "urgent", 358.0, "escalated", 3),
    ("少发了一件赠品", "订单说送化妆包，收到没有赠品，能补发吗？订单 20261210012。", "other", "low", 129.0, "closed", 2),
    ("手机开机就黑屏", "新手机开机黑屏，要求换新。订单 20261210013，金额 2999 元。", "quality", "urgent", 2999.0, "processing", 2),
    ("退款金额和实付不一致", "实付 156 元，退款只退了 128 元，少了 28 元，怎么回事？订单 20261210014。", "refund", "high", 156.0, "processing", 2),
    ("物流三天没更新", "快递三天没更新了，是不是丢了？订单 20261211015，金额 45 元。", "logistics", "normal", 45.0, "waiting_customer", 1),
    ("定制相册做错了", "定制相册尺寸做错了，要求重做或者退款。订单 20261211016，金额 268 元。", "quality", "high", 268.0, "processing", 1),
    ("咨询会员能不能退", "买了年度会员，用了一个月，能不能退剩下的钱？", "other", "low", 0.0, "new", 1),
    ("退货申请一直待审核", "提交退货申请 2 天了还在待审核，能不能快点？订单 20261211018，金额 319 元。", "refund", "high", 319.0, "processing", 1),
    ("快递被放到驿站丢了", "快递员放驿站没通知，去拿已经没了，谁负责？订单 20261212019，金额 79 元。", "logistics", "urgent", 79.0, "processing", 0),
    ("想补开发票", "去年买的还能补开发票吗？订单 20251220020。", "invoice", "low", 0.0, "new", 0),
    ("衣服起球算质量问题吗", "洗了一次就起球，算质量问题吗？能不能退？订单 20261212021，金额 149 元。", "quality", "normal", 149.0, "waiting_customer", 0),
    ("客服态度差要投诉", "刚才客服一直敷衍我，我要投诉她，还要打 12315。订单号 20261212022。", "other", "urgent", 0.0, "escalated", 0),
    ("花呗分期退款怎么算", "用花呗分期买的，退款后手续费退吗？订单 20261202023，金额 899 元。", "refund", "normal", 899.0, "closed", 11),
    ("大件沙发想退", "沙发颜色和图片不一样，想退货，但太大了怎么寄？订单 20261201024，金额 3599 元。", "refund", "high", 3599.0, "closed", 12),
    ("电子发票没收到", "申请了电子发票，邮箱一直没收到，麻烦重发一下。订单 20261203025，金额 66 元。", "invoice", "low", 66.0, "closed", 10),
]

REPLIES = {
    "refund": "您好，退款审核通过后会按支付渠道原路退回，微信/支付宝一般 1-3 个工作日到账。我这边已帮您提交加急核实[1]。",
    "logistics": "您好，已联系快递核实物流轨迹，会在 48 小时内给您结论；如果确认丢失，我们会为您补发或全额退款[1]。",
    "invoice": "您好，电子发票会在 24 小时内发送到预留邮箱，也可以在订单详情页下载；专票需要您提供公司名称、税号、开户行及账号[1]。",
    "quality": "您好，质量问题支持退货或换货，请提供问题部位照片，因质量问题产生的运费由我们承担[1]。",
    "exchange": "您好，换货需要商品吊牌完整、不影响二次销售，寄回质检通过后 48 小时内为您发出新品[1]。",
    "other": "您好，已收到您的反馈，我们会尽快核实处理，请您耐心等待。",
}

CITATIONS = {
    "refund": [{"index": 1, "doc": "03-退款时效与到账", "chunk_id": 3, "score": 6.1}],
    "logistics": [{"index": 1, "doc": "05-物流异常处理", "chunk_id": 5, "score": 5.8}],
    "invoice": [{"index": 1, "doc": "06-发票开具规则", "chunk_id": 6, "score": 5.2}],
    "quality": [{"index": 1, "doc": "08-质量问题与破损", "chunk_id": 8, "score": 6.4}],
    "exchange": [{"index": 1, "doc": "09-换货流程", "chunk_id": 9, "score": 4.9}],
}


def main():
    reset = "--reset" in sys.argv
    if reset:
        Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        if db.query(User).count() and not reset:
            print("已有数据，跳过（需要重灌请加 --reset）")
            return

        users = {}
        for username, name, role in USERS:
            user = User(username=username, name=name, role=role, password_hash=hash_password("123456"))
            db.add(user)
            users[username] = user
        db.commit()

        added = load_kb_dir(db)
        rag.invalidate_cache()
        print("知识库文档：", added)
        db.refresh(users["kefu01"])

        customers = [users["xiaolin"], users["chenyu"]]
        agents = [users["kefu01"], users["kefu02"]]
        boss = users["zhuguan"]
        now = datetime.now()

        for i, (title, content, category, priority, amount, status, days_ago) in enumerate(TICKETS):
            created = now - timedelta(days=days_ago, hours=random.randint(1, 6))
            ticket = Ticket(
                order_no="20261%03d%03d" % (days_ago, i),
                title=title,
                content=content,
                category=category,
                priority=priority,
                status=status,
                amount=amount,
                customer_id=customers[i % 2].id,
                channel=random.choice(["app", "web", "phone"]),
                ai_confidence=round(random.uniform(0.62, 0.95), 2),
                ai_emotion="negative" if any(w in content for w in ["生气", "投诉", "差", "破损", "异味"]) else "neutral",
                ai_decision=random.choice(["auto", "suggest", "suggest", "escalate"]),
                created_at=created,
                updated_at=created,
            )
            if status != "new":
                ticket.assignee_id = agents[i % 2].id
            if status == "closed":
                ticket.closed_at = created + timedelta(hours=random.randint(4, 40))
            # 决策与状态保持自洽：结案且无人工回复=自动解决；升级工单=escalate
            if status == "closed" and i % 3 == 0:
                ticket.ai_decision = "auto"
                ticket.ai_resolved = True
            elif status == "escalated":
                ticket.ai_decision = "escalate"
            else:
                ticket.ai_decision = "suggest"
            db.add(ticket)
            db.flush()

            db.add(
                Message(
                    ticket_id=ticket.id,
                    sender_type="customer",
                    sender_id=ticket.customer_id,
                    sender_name=customers[i % 2].name,
                    content=content,
                    created_at=created + timedelta(minutes=2),
                )
            )
            ai_only = status == "closed" and i % 3 == 0
            if ai_only:
                db.add(
                    Message(
                        ticket_id=ticket.id,
                        sender_type="ai",
                        sender_name="AI 助手",
                        content=REPLIES.get(category, REPLIES["other"]),
                        citations=__import__("json").dumps(CITATIONS.get(category, []), ensure_ascii=False),
                        created_at=created + timedelta(minutes=3),
                    )
                )
            elif ticket.assignee_id:
                reply = REPLIES.get(category, REPLIES["other"])
                db.add(
                    Message(
                        ticket_id=ticket.id,
                        sender_type="agent",
                        sender_id=ticket.assignee_id,
                        sender_name=agents[i % 2].name,
                        content=reply,
                        is_ai_draft=(i % 3 == 1),
                        citations=__import__("json").dumps(CITATIONS.get(category, []), ensure_ascii=False),
                        created_at=created + timedelta(minutes=random.randint(10, 90)),
                    )
                )
            if status == "closed":
                ticket.ai_resolved = ai_only
                db.add(Feedback(ticket_id=ticket.id, rating=random.choice([4, 5, 5, 3]), comment=""))
            db.add(TicketLog(ticket_id=ticket.id, actor_id=ticket.customer_id, action="create", detail="客户创建工单"))
            if ticket.assignee_id:
                db.add(TicketLog(ticket_id=ticket.id, actor_id=boss.id, action="assign", detail="分派工单"))
            if status in ("closed", "escalated"):
                db.add(
                    AgentRun(
                        ticket_id=ticket.id,
                        node="reply",
                        input_text=title,
                        output_json='{"draft":"%s"}' % REPLIES.get(category, REPLIES["other"])[:60],
                        latency_ms=random.randint(700, 2200),
                        created_at=created + timedelta(minutes=5),
                    )
                )
        db.commit()
        total = db.query(Ticket).count()
        print("工单：%d，用户：%d，知识块：%d" % (total, db.query(User).count(), db.query(KbChunk).count()))
    finally:
        db.close()


if __name__ == "__main__":
    main()

