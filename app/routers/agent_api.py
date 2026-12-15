# -*- coding: utf-8 -*-
"""Agent 观测接口：单独分类、查看运行记录（给面试演示用）。"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import agent, security
from ..db import get_db
from ..models import AgentRun, Ticket
from ..schemas import ClassifyIn

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/classify")
def classify(body: ClassifyIn, user=Depends(security.staff_only), db: Session = Depends(get_db)):
    if body.ticket_id is not None and db.get(Ticket, body.ticket_id) is None:
        raise HTTPException(status_code=404, detail="工单不存在")
    return agent.classify(db, body.text, body.ticket_id)


@router.get("/runs")
def runs(
    limit: int = Query(20, ge=1, le=100),
    node: str = "",
    user=Depends(security.staff_only),
    db: Session = Depends(get_db),
):
    query = db.query(AgentRun)
    if node:
        query = query.filter(AgentRun.node == node)
    rows = query.order_by(AgentRun.id.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "ticket_id": r.ticket_id,
            "node": r.node,
            "latency_ms": r.latency_ms,
            "output": r.output_json,
            "created_at": r.created_at.isoformat(timespec="seconds"),
        }
        for r in rows
    ]
