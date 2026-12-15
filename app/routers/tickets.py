# -*- coding: utf-8 -*-
"""工单：创建（自动分类）、列表、详情、状态流转、消息、AI 建议起草、采纳、满意度。"""
import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import agent, security
from ..db import get_db
from ..models import Feedback, Message, Ticket, TicketLog, User
from ..schemas import FeedbackIn, MessageIn, TicketCreate, TicketUpdate
from ..serializers import message_dict, ticket_dict

router = APIRouter(prefix="/api/tickets", tags=["tickets"])

STATUSES = ["new", "assigned", "processing", "waiting_customer", "closed", "escalated"]
TRANSITIONS = {
    "new": {"assigned", "processing", "escalated", "closed"},
    "assigned": {"processing", "escalated", "closed", "assigned"},
    "processing": {"waiting_customer", "escalated", "closed", "assigned"},
    "waiting_customer": {"processing", "closed"},
    "escalated": {"processing", "closed", "assigned"},
    "closed": set(),
}


def _get_ticket(db: Session, ticket_id: int, user: User) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="工单不存在")
    if user.role == "customer" and ticket.customer_id != user.id:
        raise HTTPException(status_code=403, detail="无权查看该工单")
    return ticket


def _log(db: Session, ticket_id: int, actor_id, action: str, detail: str = ""):
    db.add(TicketLog(ticket_id=ticket_id, actor_id=actor_id, action=action, detail=detail[:250]))


@router.post("")
def create_ticket(body: TicketCreate, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    if user.role != "customer":
        raise HTTPException(status_code=403, detail="客服请在客户会话中处理工单，建单请使用客户账号")
    ticket = Ticket(
        title=body.title,
        content=body.content,
        order_no=body.order_no,
        amount=body.amount,
        channel=body.channel,
        customer_id=user.id,
        status="new",
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    _log(db, ticket.id, user.id, "create", "客户创建工单")
    db.commit()
    triage = agent.run_triage(db, ticket, body.title + "\n" + body.content)
    db.refresh(ticket)
    return {"ticket": ticket_dict(ticket), "triage": triage}


@router.get("")
def list_tickets(
    status: str = "",
    category: str = "",
    priority: str = "",
    q: str = "",
    mine: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    user: User = Depends(security.current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Ticket)
    if user.role == "customer":
        query = query.filter(Ticket.customer_id == user.id)
    elif mine:
        query = query.filter(Ticket.assignee_id == user.id)
    if status:
        query = query.filter(Ticket.status == status)
    if category:
        query = query.filter(Ticket.category == category)
    if priority:
        query = query.filter(Ticket.priority == priority)
    if q:
        like = "%" + q + "%"
        query = query.filter(or_(Ticket.title.like(like), Ticket.content.like(like), Ticket.order_no.like(like)))
    total = query.count()
    rows = (
        query.order_by(Ticket.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"items": [ticket_dict(t) for t in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/{ticket_id}")
def ticket_detail(ticket_id: int, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    ticket = _get_ticket(db, ticket_id, user)
    data = ticket_dict(ticket, with_messages=True)
    data["logs"] = [
        {"action": log.action, "detail": log.detail, "created_at": log.created_at.isoformat(timespec="seconds")}
        for log in db.query(TicketLog).filter(TicketLog.ticket_id == ticket.id).order_by(TicketLog.id.desc()).limit(20)
    ]
    return data


@router.patch("/{ticket_id}")
def update_ticket(
    ticket_id: int,
    body: TicketUpdate,
    user: User = Depends(security.current_user),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket(db, ticket_id, user)
    if body.assignee_id is not None:
        if user.role == "customer":
            raise HTTPException(status_code=403, detail="客户不能分派工单")
        assignee = db.get(User, body.assignee_id)
        if assignee is None or assignee.role not in ("agent", "supervisor"):
            raise HTTPException(status_code=400, detail="被分派人必须是客服或主管")
        ticket.assignee_id = assignee.id
        if ticket.status == "new":
            ticket.status = "assigned"
        _log(db, ticket.id, user.id, "assign", "分派给 " + assignee.name)
    if body.priority is not None:
        if user.role == "customer":
            raise HTTPException(status_code=403, detail="客户不能修改优先级")
        if body.priority not in agent.PRIORITIES:
            raise HTTPException(status_code=400, detail="非法优先级")
        ticket.priority = body.priority
        _log(db, ticket.id, user.id, "priority", "优先级改为 " + body.priority)
    if body.category is not None:
        if user.role == "customer":
            raise HTTPException(status_code=403, detail="客户不能修改分类")
        if body.category not in agent.CATEGORIES:
            raise HTTPException(status_code=400, detail="非法分类")
        ticket.category = body.category
    if body.status is not None:
        if body.status not in STATUSES:
            raise HTTPException(status_code=400, detail="非法状态")
        if body.status == ticket.status:
            db.commit()
            db.refresh(ticket)
            return ticket_dict(ticket)
        allowed = TRANSITIONS.get(ticket.status, set())
        if body.status not in allowed:
            raise HTTPException(status_code=400, detail="不允许从 %s 流转到 %s" % (ticket.status, body.status))
        if user.role == "customer" and not (ticket.status == "waiting_customer" and body.status == "closed"):
            raise HTTPException(status_code=403, detail="客户只能确认关闭工单")
        ticket.status = body.status
        if body.status == "closed":
            ticket.closed_at = datetime.now()
            human_replied = (
                db.query(func.count(Message.id))
                .filter(Message.ticket_id == ticket.id, Message.sender_type == "agent")
                .scalar()
            )
            ticket.ai_resolved = not bool(human_replied)
        if body.status == "processing" and ticket.assignee_id is None and user.role in ("agent", "supervisor"):
            ticket.assignee_id = user.id
        _log(db, ticket.id, user.id, "status", "状态改为 " + body.status)
    db.commit()
    db.refresh(ticket)
    return ticket_dict(ticket)


@router.post("/{ticket_id}/messages")
def add_message(
    ticket_id: int,
    body: MessageIn,
    user: User = Depends(security.current_user),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket(db, ticket_id, user)
    if ticket.status == "closed":
        raise HTTPException(status_code=400, detail="工单已关闭，无法继续回复")
    sender_type = "customer" if user.role == "customer" else "agent"
    msg = Message(
        ticket_id=ticket.id,
        sender_type=sender_type,
        sender_id=user.id,
        sender_name=user.name,
        content=body.content,
        is_ai_draft=body.is_ai_draft and sender_type == "agent",
        citations=json.dumps(body.citations, ensure_ascii=False),
    )
    db.add(msg)
    if sender_type == "customer" and ticket.status == "waiting_customer":
        ticket.status = "processing"
    if sender_type == "agent" and ticket.status in ("new", "assigned"):
        ticket.status = "processing"
    _log(db, ticket.id, user.id, "reply", ("AI 起草采纳 " if msg.is_ai_draft else "") + body.content[:40])
    db.commit()
    db.refresh(msg)
    return message_dict(msg)


@router.post("/{ticket_id}/suggest")
def suggest(ticket_id: int, user: User = Depends(security.staff_only), db: Session = Depends(get_db)):
    ticket = _get_ticket(db, ticket_id, user)
    draft = agent.suggest_reply(db, ticket)
    stored = {
        "category": ticket.category,
        "priority": ticket.priority,
        "emotion": ticket.ai_emotion,
        "confidence": ticket.ai_confidence,
    }
    decision = agent.decide(ticket, stored, draft)
    ticket.ai_decision = decision["decision"]
    db.commit()
    return {"draft": draft, "decision": decision, "classify": stored}


@router.post("/{ticket_id}/feedback")
def feedback(
    ticket_id: int,
    body: FeedbackIn,
    user: User = Depends(security.current_user),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket(db, ticket_id, user)
    if user.role != "customer":
        raise HTTPException(status_code=403, detail="仅客户可评价")
    row = Feedback(ticket_id=ticket.id, rating=body.rating, comment=body.comment)
    db.add(row)
    db.commit()
    return {"ok": True}
