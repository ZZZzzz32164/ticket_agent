# -*- coding: utf-8 -*-
"""Agent 三个节点：classify（分类/情绪/优先级）、reply（检索+引用式草稿）、decide（自动/建议/转人工）。"""
import json
import re
import time
from datetime import datetime

from sqlalchemy.orm import Session

from . import rag
from .config import AUTO_CONFIDENCE, AUTO_MAX_AMOUNT, RETRIEVE_MIN_SCORE, RETRIEVE_TOP_K
from .llm import LLMError, chat, enabled
from .models import AgentRun

CATEGORIES = ["refund", "exchange", "logistics", "quality", "invoice", "other"]
CATEGORY_CN = {
    "refund": "退款",
    "exchange": "换货",
    "logistics": "物流",
    "quality": "质量",
    "invoice": "发票",
    "other": "其他",
}
PRIORITIES = ["low", "medium", "high", "urgent"]
PRIORITY_CN = {"low": "低", "medium": "中", "high": "高", "urgent": "紧急"}

REFUSE_TEXT = "抱歉，现有售后政策中未检索到可直接依据的条款，建议转人工客服进一步核实，避免给您错误承诺。"


def _log(db: Session, ticket_id, node, input_text, output, latency_ms):
    db.add(
        AgentRun(
            ticket_id=ticket_id,
            node=node,
            input_text=(input_text or "")[:1000],
            output_json=json.dumps(output, ensure_ascii=False)[:2000],
            latency_ms=latency_ms,
        )
    )
    db.commit()


def _rule_classify(text: str):
    text = text or ""
    rules = [
        ("refund", ["退款", "退货", "退钱", "仅退款", "退一", "申请退"]),
        ("exchange", ["换货", "换新", "换个", "换一", "调换"]),
        ("logistics", ["物流", "快递", "发货", "运单", "签收", "派送", "到货", "延迟", "没收到"]),
        ("quality", ["质量", "破损", "坏了", "瑕疵", "异味", "色差", "假货", "漏了", "少件"]),
        ("invoice", ["发票", "开票", "税号", "抬头", "报销"]),
    ]
    category = "other"
    for name, words in rules:
        if any(w in text for w in words):
            category = name
            break
    amount = 0.0
    m = re.search(r"(\d+(?:\.\d+)?)\s*元", text)
    if m:
        amount = float(m.group(1))
    priority = "medium"
    if any(w in text for w in ["投诉", "12315", "曝光", "媒体", "起诉", "消协"]) or amount >= 1000:
        priority = "urgent"
    elif amount >= 300 or any(w in text for w in ["急", "尽快", "马上", "几天了"]):
        priority = "high"
    elif category == "other" and any(w in text for w in ["咨询", "请问", "怎么"]):
        priority = "low"
    negative = any(w in text for w in ["气", "差评", "垃圾", "恶心", "投诉", "失望", "生气", "骗子", "敷衍"])
    positive = any(w in text for w in ["谢谢", "满意", "好评", "感谢"])
    emotion = "negative" if negative else ("positive" if positive else "neutral")
    return {
        "category": category,
        "priority": priority,
        "emotion": emotion,
        "amount": amount,
        "confidence": 0.55,
        "reason": "规则兜底：关键词匹配",
        "source": "rule",
    }


def classify(db: Session, text: str, ticket_id=None, log: bool = True) -> dict:
    started = time.time()
    if enabled():
        prompt = (
            "你是电商售后工单分类器。阅读用户描述，输出严格 JSON，不要多余文字。\n"
            "字段：category（取值 refund/exchange/logistics/quality/invoice/other 之一）、"
            "priority（low/medium/high/urgent）、emotion（positive/neutral/negative）、"
            "amount（数字，用户提到的金额，没提到填 0）、confidence（0 到 1 的小数，"
            "表示你对分类的把握）、reason（一句话理由）。\n\n用户描述：\n" + (text or "")
        )
        try:
            raw = chat([{"role": "user", "content": prompt}], max_tokens=300, json_mode=True)
            data = json.loads(raw)
            category = data.get("category", "other")
            priority = data.get("priority", "medium")
            out = {
                "category": category if category in CATEGORIES else "other",
                "priority": priority if priority in PRIORITIES else "medium",
                "emotion": data.get("emotion", "neutral"),
                "amount": float(data.get("amount") or 0),
                "confidence": max(0.0, min(1.0, float(data.get("confidence") or 0.5))),
                "reason": str(data.get("reason", ""))[:120],
                "source": "llm",
            }
        except (LLMError, ValueError, TypeError) as exc:
            out = _rule_classify(text)
            out["reason"] = "LLM 失败，规则兜底：%s" % str(exc)[:80]
        except KeyError:
            out = _rule_classify(text)
    else:
        out = _rule_classify(text)
    if log:
        _log(db, ticket_id, "classify", text, out, int((time.time() - started) * 1000))
    return out


def retrieve(db: Session, ticket, last_customer_message="") -> list:
    query = " ".join(
        x for x in [ticket.title, ticket.content, last_customer_message, CATEGORY_CN.get(ticket.category, "")] if x
    )
    return rag.get_retriever(db).search(query, k=RETRIEVE_TOP_K)


def should_refuse(hits) -> bool:
    """统一拒答口径：无检索结果，或最高分低于阈值（run_triage / suggest_reply 共用）。"""
    return not hits or hits[0]["score"] < RETRIEVE_MIN_SCORE


def _template_reply(ticket, hits, refuse):
    if refuse or not hits:
        return {"content": REFUSE_TEXT, "citations": [], "refuse": True}
    top = hits[0]
    body = top["content"].strip().replace("\n", " ")
    text = (
        "您好，关于您反馈的「%s」，根据售后政策[1]：%s\n\n"
        "我们会在核实订单后为您处理，如信息有误请直接回复补充，感谢您的耐心等待。"
        % (ticket.title, body[:260])
    )
    return {
        "content": text,
        "citations": [{"index": 1, "doc": top["doc_title"], "chunk_id": top["id"], "score": top["score"]}],
        "refuse": False,
    }


def suggest_reply(db: Session, ticket, log: bool = True) -> dict:
    started = time.time()
    last_customer = ""
    for msg in reversed(ticket.messages):
        if msg.sender_type == "customer":
            last_customer = msg.content
            break
    hits = retrieve(db, ticket, last_customer)
    refuse = should_refuse(hits)

    out = None
    if enabled() and not refuse:
        context = "\n\n".join("【%d】《%s》%s" % (i + 1, h["doc_title"], h["content"]) for i, h in enumerate(hits))
        prompt = (
            "你是电商售后客服助手。只能依据下面的【售后政策】回答，禁止编造政策、时效、金额。\n"
            "要求：1) 中文，150 字以内；2) 每个结论后用 [序号] 标注依据，序号必须是给定政策编号；"
            "3) 如果政策不足以回答，只输出：建议转人工处理；4) 不要输出思考过程。\n\n"
            "【用户工单】\n标题：%s\n描述：%s\n\n【售后政策】\n%s"
            % (ticket.title, last_customer or ticket.content, context)
        )
        try:
            content = chat([{"role": "user", "content": prompt}], max_tokens=500).strip()
            report = rag.citation_report(content, hits)
            if "建议转人工" in content and len(content) < 40:
                out = {"content": REFUSE_TEXT, "citations": [], "refuse": True}
            elif report["invalid"] or report["uncited"]:
                out = _template_reply(ticket, hits, refuse)
                out["reason"] = "引用缺失/越界，已回退模板"
            else:
                cited = report["cited"]
                out = {
                    "content": content,
                    "citations": [
                        {"index": n, "doc": hits[n - 1]["doc_title"], "chunk_id": hits[n - 1]["id"], "score": hits[n - 1]["score"]}
                        for n in cited
                    ],
                    "refuse": False,
                }
        except LLMError as exc:
            out = _template_reply(ticket, hits, refuse)
            out["reason"] = "LLM 失败，模板兜底：%s" % str(exc)[:60]
    else:
        out = _template_reply(ticket, hits, refuse)

    out["retrieved"] = [
        {"index": i + 1, "doc": h["doc_title"], "score": h["score"], "chunk_id": h["id"]} for i, h in enumerate(hits)
    ]
    if log:
        _log(db, ticket.id, "reply", last_customer or ticket.title, out, int((time.time() - started) * 1000))
    return out


def decide(ticket, cls: dict, reply: dict) -> dict:
    confidence = float(cls.get("confidence", 0))
    emotion = cls.get("emotion", "neutral")
    amount = float(ticket.amount or 0)
    reasons = []
    if reply.get("refuse"):
        decision = "escalate"
        reasons.append("知识库无依据，拒答")
    elif confidence < AUTO_CONFIDENCE:
        decision = "suggest" if confidence >= 0.5 else "escalate"
        reasons.append("分类置信度 %.2f < %.2f" % (confidence, AUTO_CONFIDENCE))
    elif amount > AUTO_MAX_AMOUNT:
        decision = "suggest"
        reasons.append("金额 %.0f > %.0f" % (amount, AUTO_MAX_AMOUNT))
    elif emotion == "negative":
        decision = "suggest"
        reasons.append("用户情绪负面，需人工确认")
    else:
        decision = "auto"
        reasons.append("置信度、金额、情绪均满足自动回复条件")
    if ticket.priority in ("high", "urgent") and decision == "auto":
        decision = "suggest"
        reasons.append("高优先级工单不自动发送")
    return {"decision": decision, "reason": "；".join(reasons), "confidence": confidence}


def run_triage(db: Session, ticket, text: str) -> dict:
    """创建工单时跑一次：分类 + 决策（不生成回复），结果写回工单。"""
    cls = classify(db, text, ticket.id)
    hits = rag.get_retriever(db).search(text, k=RETRIEVE_TOP_K)
    reply = {"refuse": should_refuse(hits)}
    dec = decide(ticket, cls, reply)
    ticket.category = cls["category"]
    ticket.priority = cls["priority"]
    ticket.ai_confidence = cls["confidence"]
    ticket.ai_emotion = cls.get("emotion", "neutral")
    ticket.ai_decision = dec["decision"]
    if not ticket.amount and cls.get("amount"):
        ticket.amount = float(cls["amount"])
    db.commit()
    _log(db, ticket.id, "decide", text, {"classify": cls, "decide": dec}, 0)
    return {"classify": cls, "decide": dec}
