# -*- coding: utf-8 -*-
"""知识库：检索、录入、文档列表、重建索引。"""
import pathlib

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import rag, security
from ..config import DATA_DIR
from ..db import get_db
from ..models import KbChunk, KbDoc
from ..schemas import IngestIn

router = APIRouter(prefix="/api/kb", tags=["kb"])


@router.get("/search")
def search(
    q: str = Query(..., min_length=1),
    k: int = Query(3, ge=1, le=10),
    user=Depends(security.staff_only),
    db: Session = Depends(get_db),
):
    hits = rag.get_retriever(db).search(q, k=k)
    return {"query": q, "hits": hits}


@router.post("/ingest")
def ingest(body: IngestIn, user=Depends(security.supervisor_only), db: Session = Depends(get_db)):
    doc = rag.ingest_text(db, body.title, body.content, body.source)
    db.commit()
    return {"id": doc.id, "title": doc.title, "chunks": db.query(KbChunk).filter(KbChunk.doc_id == doc.id).count()}


@router.post("/reindex")
def reindex(user=Depends(security.supervisor_only), db: Session = Depends(get_db)):
    rag.invalidate_cache()
    retriever = rag.get_retriever(db)
    return {"chunks": len(retriever.chunks)}


@router.get("/docs")
def docs(user=Depends(security.staff_only), db: Session = Depends(get_db)):
    rows = db.query(KbDoc).order_by(KbDoc.id).all()
    out = []
    for doc in rows:
        out.append(
            {
                "id": doc.id,
                "title": doc.title,
                "source": doc.source,
                "chars": len(doc.content or ""),
                "chunks": db.query(KbChunk).filter(KbChunk.doc_id == doc.id).count(),
            }
        )
    return out


def load_kb_dir(db: Session):
    """启动时把 data/kb/*.md 灌进库（幂等：已有同名文档则跳过）。"""
    kb_dir = pathlib.Path(DATA_DIR) / "kb"
    if not kb_dir.exists():
        return 0
    added = 0
    for path in sorted(kb_dir.glob("*.md")):
        title = path.stem
        if db.query(KbDoc).filter(KbDoc.title == title).first():
            continue
        rag.ingest_text(db, title, path.read_text(encoding="utf-8"), source=str(path.name))
        added += 1
    if added:
        db.commit()
    return added
