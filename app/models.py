# -*- coding: utf-8 -*-
"""数据模型：用户 / 工单 / 消息 / 知识库 / Agent 运行记录 / 操作日志 / 满意度。"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from .db import Base


def now():
    return datetime.now()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(128), nullable=False)
    name = Column(String(64), nullable=False)
    role = Column(String(16), nullable=False, default="customer")  # customer / agent / supervisor
    created_at = Column(DateTime, default=now)

    tickets = relationship("Ticket", back_populates="customer", foreign_keys="Ticket.customer_id")


class Ticket(Base):
    __tablename__ = "tickets"

    id = Column(Integer, primary_key=True)
    order_no = Column(String(64), index=True, default="")
    title = Column(String(200), nullable=False)
    content = Column(Text, default="")
    category = Column(String(32), default="other", index=True)  # refund/exchange/logistics/quality/invoice/other
    priority = Column(String(16), default="medium", index=True)  # low/medium/high/urgent
    status = Column(String(24), default="new", index=True)  # new/assigned/processing/waiting_customer/closed/escalated
    amount = Column(Float, default=0.0)
    channel = Column(String(16), default="app")
    customer_id = Column(Integer, ForeignKey("users.id"), index=True)
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    ai_confidence = Column(Float, default=0.0)
    ai_emotion = Column(String(16), default="neutral")
    ai_decision = Column(String(16), default="")  # auto / suggest / escalate
    ai_resolved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now, index=True)
    updated_at = Column(DateTime, default=now, onupdate=now)
    closed_at = Column(DateTime, nullable=True)

    customer = relationship("User", foreign_keys=[customer_id], back_populates="tickets")
    assignee = relationship("User", foreign_keys=[assignee_id])
    messages = relationship("Message", back_populates="ticket", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), index=True)
    sender_type = Column(String(16), default="customer")  # customer / agent / ai / system
    sender_id = Column(Integer, nullable=True)
    sender_name = Column(String(64), default="")
    content = Column(Text, nullable=False)
    is_ai_draft = Column(Boolean, default=False)  # 是否 AI 起草、人工采纳
    citations = Column(Text, default="[]")  # JSON: [{"index":1,"doc":"退换货政策","score":5.2}]
    created_at = Column(DateTime, default=now, index=True)

    ticket = relationship("Ticket", back_populates="messages")


class KbDoc(Base):
    __tablename__ = "kb_docs"

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    source = Column(String(200), default="")
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=now)


class KbChunk(Base):
    __tablename__ = "kb_chunks"

    id = Column(Integer, primary_key=True)
    doc_id = Column(Integer, ForeignKey("kb_docs.id"), index=True)
    seq = Column(Integer, default=0)
    title = Column(String(200), default="")
    content = Column(Text, nullable=False)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id = Column(Integer, primary_key=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=True, index=True)
    node = Column(String(32), default="")  # classify / reply / decide
    input_text = Column(Text, default="")
    output_json = Column(Text, default="{}")
    latency_ms = Column(Integer, default=0)
    created_at = Column(DateTime, default=now, index=True)


class TicketLog(Base):
    __tablename__ = "ticket_logs"

    id = Column(Integer, primary_key=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), index=True)
    actor_id = Column(Integer, nullable=True)
    action = Column(String(64), default="")
    detail = Column(String(255), default="")
    created_at = Column(DateTime, default=now)


class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id"), index=True)
    rating = Column(Integer, default=5)
    comment = Column(String(255), default="")
    created_at = Column(DateTime, default=now)
