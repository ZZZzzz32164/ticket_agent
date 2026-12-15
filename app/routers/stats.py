# -*- coding: utf-8 -*-
"""运营报表：工单概览、每日趋势、AI 采纳情况。"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import security
from ..db import get_db
from ..models import AgentRun, Message, Ticket

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/overview")
def overview(user=Depends(security.staff_only), db: Session = Depends(get_db)):
    total = db.query(func.count(Ticket.id)).scalar() or 0
    closed = db.query(func.count(Ticket.id)).filter(Ticket.status == "closed").scalar() or 0
    auto_resolved = (
        db.query(func.count(Ticket.id)).filter(Ticket.status == "closed", Ticket.ai_resolved.is_(True)).scalar() or 0
    )
    today = date.today()
    today_new = (
        db.query(func.count(Ticket.id)).filter(func.date(Ticket.created_at) == today.isoformat()).scalar() or 0
    )
    by_status = dict(db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all())
    by_category = dict(db.query(Ticket.category, func.count(Ticket.id)).group_by(Ticket.category).all())
    by_priority = dict(db.query(Ticket.priority, func.count(Ticket.id)).group_by(Ticket.priority).all())
    decisions = dict(db.query(Ticket.ai_decision, func.count(Ticket.id)).group_by(Ticket.ai_decision).all())

    adopted = (
        db.query(func.count(Message.id))
        .filter(Message.sender_type == "agent", Message.is_ai_draft.is_(True))
        .scalar()
        or 0
    )
    suggests = db.query(func.count(AgentRun.id)).filter(AgentRun.node == "reply").scalar() or 0
    latency = (
        db.query(func.avg(AgentRun.latency_ms)).filter(AgentRun.node == "reply").scalar() or 0
    )

    handle_hours = None
    closed_rows = db.query(Ticket.created_at, Ticket.closed_at).filter(Ticket.status == "closed").all()
    spans = [(c - t).total_seconds() / 3600 for t, c in closed_rows if c]
    if spans:
        handle_hours = round(sum(spans) / len(spans), 2)

    open_count = total - closed
    return {
        "total": total,
        "open": open_count,
        "closed": closed,
        "today_new": today_new,
        "auto_resolved": auto_resolved,
        "auto_resolve_rate": round(auto_resolved / closed, 4) if closed else 0.0,
        "suggest_count": suggests,
        "adopt_count": adopted,
        "adopt_rate": round(adopted / suggests, 4) if suggests else 0.0,
        "avg_agent_latency_ms": round(latency or 0),
        "avg_handle_hours": handle_hours,
        "by_status": by_status,
        "by_category": by_category,
        "by_priority": by_priority,
        "by_decision": decisions,
    }


@router.get("/daily")
def daily(days: int = Query(7, ge=1, le=30), user=Depends(security.staff_only), db: Session = Depends(get_db)):
    start = date.today() - timedelta(days=days - 1)
    # SQLite 的 func.date() 返回 'YYYY-MM-DD' 字符串，MySQL 返回 datetime.date；
    # 统一转成 ISO 字符串作为键，避免 MySQL 下用字符串查不到而统计恒为 0。
    created = {
        str(k): v
        for k, v in db.query(func.date(Ticket.created_at), func.count(Ticket.id))
        .filter(func.date(Ticket.created_at) >= start.isoformat())
        .group_by(func.date(Ticket.created_at))
        .all()
    }
    closed = {
        str(k): v
        for k, v in db.query(func.date(Ticket.closed_at), func.count(Ticket.id))
        .filter(Ticket.closed_at.isnot(None), func.date(Ticket.closed_at) >= start.isoformat())
        .group_by(func.date(Ticket.closed_at))
        .all()
    }
    out = []
    for i in range(days):
        day = (start + timedelta(days=i)).isoformat()
        out.append({"date": day, "created": created.get(day, 0), "closed": closed.get(day, 0)})
    return out
