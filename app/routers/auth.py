# -*- coding: utf-8 -*-
"""鉴权路由：注册（仅客户）、登录、当前用户。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import security
from ..db import get_db
from ..models import User
from ..schemas import LoginIn, RegisterIn
from ..serializers import user_dict

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=400, detail="用户名已存在")
    user = User(
        username=body.username,
        password_hash=security.hash_password(body.password),
        name=body.name,
        role="customer",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": security.create_token(user), "user": user_dict(user)}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not security.verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return {"token": security.create_token(user), "user": user_dict(user)}


@router.get("/me")
def me(user: User = Depends(security.current_user)):
    return user_dict(user)


@router.get("/users")
def users(user: User = Depends(security.staff_only), db: Session = Depends(get_db)):
    """客服/主管列表，供分派工单时选择。"""
    rows = db.query(User).filter(User.role.in_(("agent", "supervisor"))).order_by(User.id).all()
    return [user_dict(u) for u in rows]
