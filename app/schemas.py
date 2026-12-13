# -*- coding: utf-8 -*-
"""请求/响应模型（Pydantic v2）。"""
from typing import List, Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=6, max_length=64)
    name: str = Field(min_length=1, max_length=32)


class TicketCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    content: str = ""
    order_no: str = ""
    amount: float = 0.0
    channel: str = "app"


class TicketUpdate(BaseModel):
    status: Optional[str] = None
    priority: Optional[str] = None
    assignee_id: Optional[int] = None
    category: Optional[str] = None


class MessageIn(BaseModel):
    content: str = Field(min_length=1)
    citations: List[dict] = []
    is_ai_draft: bool = False


class ClassifyIn(BaseModel):
    text: str
    ticket_id: Optional[int] = None


class IngestIn(BaseModel):
    title: str
    content: str
    source: str = ""


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = ""
