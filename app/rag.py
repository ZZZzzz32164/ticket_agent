# -*- coding: utf-8 -*-
"""知识库：切块、jieba 分词 BM25 检索、引用抽取与合法性校验。

为什么不用向量：工单场景的问题短、专有名词多（运费/发票/价保/时效），
BM25 对"精确词面"更稳；向量检索在这个规模（几十个块）边际收益低，
且会给项目增加一个必须联网下载的 100MB 模型。取舍写进 README。
"""
import math
import re

import jieba
from sqlalchemy.orm import Session

from .models import KbChunk, KbDoc

PUNCT = re.compile(r"^[\s\W_]+$", re.U)
CITE = re.compile(r"\[(\d+)\]")


def tokenize(text: str):
    return [w for w in jieba.lcut(text or "") if w.strip() and not PUNCT.match(w)]


def chunk_text(text: str, size: int = 420, overlap: int = 80):
    """按段落聚合成 ~420 字块，块间保留 80 字重叠，避免答案被切断。"""
    text = (text or "").strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    chunks, buf = [], ""
    for para in paras:
        if len(buf) + len(para) + 1 <= size:
            buf = (buf + "\n" + para).strip()
            continue
        if buf:
            chunks.append(buf)
        while len(para) > size:
            chunks.append(para[:size].strip())
            para = para[size - overlap :]
        buf = ((buf[-overlap:] + "\n") if (overlap and buf) else "") + para.strip()
    if buf:
        chunks.append(buf.strip())
    return [c for c in chunks if c]


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.tokens = [tokenize(d) for d in docs]
        self.n = len(self.tokens)
        self.doc_len = [len(t) for t in self.tokens]
        self.avgdl = (sum(self.doc_len) / self.n) if self.n else 0.0
        self.tf, self.df = [], {}
        for toks in self.tokens:
            counter = {}
            for w in toks:
                counter[w] = counter.get(w, 0) + 1
            self.tf.append(counter)
            for w in counter:
                self.df[w] = self.df.get(w, 0) + 1

    def idf(self, w):
        df = self.df.get(w, 0)
        return math.log(1.0 + (self.n - df + 0.5) / (df + 0.5))

    def scores(self, query):
        q = tokenize(query)
        out = [0.0] * self.n
        if not q:
            return out
        for i in range(self.n):
            tf, dl = self.tf[i], self.doc_len[i]
            s = 0.0
            for w in q:
                f = tf.get(w)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1.0))
                s += self.idf(w) * f * (self.k1 + 1) / denom
            out[i] = s
        return out


class Retriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.index = BM25([c["content"] for c in chunks])

    def search(self, query, k=3):
        scores = self.index.scores(query)
        order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        hits = []
        for i in order:
            if scores[i] <= 0:
                continue
            c = dict(self.chunks[i])
            c["score"] = round(scores[i], 3)
            hits.append(c)
        return hits


_CACHE = {"key": None, "retriever": None}


def build_retriever(db: Session) -> Retriever:
    rows = (
        db.query(KbChunk, KbDoc.title)
        .join(KbDoc, KbDoc.id == KbChunk.doc_id)
        .order_by(KbChunk.doc_id, KbChunk.seq)
        .all()
    )
    chunks = [
        {"id": chunk.id, "doc_id": chunk.doc_id, "doc_title": title, "content": chunk.content}
        for chunk, title in rows
    ]
    return Retriever(chunks)


def get_retriever(db: Session) -> Retriever:
    count = db.query(KbChunk).count()
    key = (str(DB_KEY), count)
    if _CACHE["key"] != key:
        _CACHE["key"] = key
        _CACHE["retriever"] = build_retriever(db)
    return _CACHE["retriever"]


def invalidate_cache():
    _CACHE["key"] = None
    _CACHE["retriever"] = None


def extracted_citations(text: str):
    return [int(x) for x in CITE.findall(text or "")]


def citation_report(text: str, hits):
    nums = extracted_citations(text)
    valid_nums = set(range(1, len(hits) + 1))
    bad = [n for n in nums if n not in valid_nums]
    return {
        "cited": sorted(set(nums)),
        "invalid": bad,
        "valid": bool(nums) and not bad,
        "uncited": not nums,
    }


def ingest_text(db: Session, title: str, content: str, source: str = ""):
    doc = KbDoc(title=title, content=content, source=source)
    db.add(doc)
    db.flush()
    for seq, piece in enumerate(chunk_text(content)):
        db.add(KbChunk(doc_id=doc.id, seq=seq, title=title, content=piece))
    invalidate_cache()
    return doc


# SQLite 单文件路径足够做缓存指纹；切 MySQL 时也无影响（只用于本地缓存失效判断）
DB_KEY = "ticket_agent"
