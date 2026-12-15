# -*- coding: utf-8 -*-
"""FastAPI 入口：路由挂载、静态前端、启动初始化（建表 + 灌知识库）。"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import BASE_DIR, CORS_ORIGINS
from .db import SessionLocal, engine, init_db
from .routers import agent_api, auth, kb, stats, tickets


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        kb.load_kb_dir(db)
    finally:
        db.close()
    yield


app = FastAPI(title="售后工单智能处理平台", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(tickets.router)
app.include_router(agent_api.router)
app.include_router(kb.router)
app.include_router(stats.router)

STATIC_DIR = BASE_DIR / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001  健康检查不应因数据库短暂异常而 500
        db_ok = False
    return {
        "status": "ok",
        "service": "ticket_agent",
        "db": engine.dialect.name,
        "db_ok": db_ok,
        "llm": bool(os.getenv("DEEPSEEK_API_KEY")),
    }


@app.get("/")
def index():
    return FileResponse(str(STATIC_DIR / "index.html"))
