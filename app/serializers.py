# -*- coding: utf-8 -*-
"""ORM -> dict 序列化，避免把 SQLAlchemy 对象直接丢给 Pydantic。"""
import json


def user_dict(user):
    if not user:
        return None
    return {"id": user.id, "username": user.username, "name": user.name, "role": user.role}


def message_dict(msg):
    try:
        citations = json.loads(msg.citations or "[]")
    except ValueError:
        citations = []
    return {
        "id": msg.id,
        "ticket_id": msg.ticket_id,
        "sender_type": msg.sender_type,
        "sender_id": msg.sender_id,
        "sender_name": msg.sender_name,
        "content": msg.content,
        "is_ai_draft": bool(msg.is_ai_draft),
        "citations": citations,
        "created_at": msg.created_at.isoformat(timespec="seconds"),
    }


def ticket_dict(ticket, with_messages=False):
    data = {
        "id": ticket.id,
        "order_no": ticket.order_no,
        "title": ticket.title,
        "content": ticket.content,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "amount": ticket.amount,
        "channel": ticket.channel,
        "customer_id": ticket.customer_id,
        "customer_name": ticket.customer.name if ticket.customer else "",
        "assignee_id": ticket.assignee_id,
        "assignee_name": ticket.assignee.name if ticket.assignee else "",
        "ai_confidence": round(ticket.ai_confidence or 0, 3),
        "ai_emotion": ticket.ai_emotion,
        "ai_decision": ticket.ai_decision,
        "ai_resolved": bool(ticket.ai_resolved),
        "created_at": ticket.created_at.isoformat(timespec="seconds"),
        "updated_at": ticket.updated_at.isoformat(timespec="seconds") if ticket.updated_at else None,
        "closed_at": ticket.closed_at.isoformat(timespec="seconds") if ticket.closed_at else None,
    }
    if with_messages:
        data["messages"] = [message_dict(m) for m in ticket.messages]
    return data
