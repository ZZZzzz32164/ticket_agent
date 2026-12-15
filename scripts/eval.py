# -*- coding: utf-8 -*-
"""离线评估：分类质量 + 建议回复的引用可信度。

用法：
    py -3.12 scripts/eval.py                      # 全量分类 + 8 条回复评估
    py -3.12 scripts/eval.py --classify-limit 10  # 只评估 10 条（省 token）
结果写到 eval/results/eval_<时间戳>.json，并打印摘要，便于写进 README / 简历。
"""
import argparse
import json
import pathlib
import re
import sys
import time
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Ticket  # noqa: E402

CATEGORIES = ["refund", "exchange", "logistics", "quality", "invoice", "other"]
CITE = re.compile(r"\[(\d+)\]")


def evaluate_classify(db, limit=0):
    tickets = db.query(Ticket).order_by(Ticket.id).all()
    if limit:
        tickets = tickets[:limit]
    tp = {c: 0 for c in CATEGORIES}
    fp = {c: 0 for c in CATEGORIES}
    fn = {c: 0 for c in CATEGORIES}
    confusion = {}
    errors = []
    started = time.time()
    rule_fallback = 0
    latencies = []
    for t in tickets:
        t0 = time.time()
        pred = agent.classify(db, t.title + "\n" + t.content, ticket_id=None, log=False)
        latencies.append(time.time() - t0)
        gold = t.category
        if pred["source"] == "rule":
            rule_fallback += 1
        if pred["category"] == gold:
            tp[gold] += 1
        else:
            fp[pred["category"]] += 1
            fn[gold] += 1
            confusion[gold + "->" + pred["category"]] = confusion.get(gold + "->" + pred["category"], 0) + 1
            if len(errors) < 12:
                errors.append({"id": t.id, "title": t.title, "gold": gold, "pred": pred["category"],
                               "confidence": pred["confidence"], "reason": pred["reason"]})
    n = len(tickets)
    correct = sum(tp.values())
    per_class = {}
    macro_f1 = 0.0
    for c in CATEGORIES:
        precision = tp[c] / (tp[c] + fp[c]) if (tp[c] + fp[c]) else 0.0
        recall = tp[c] / (tp[c] + fn[c]) if (tp[c] + fn[c]) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        per_class[c] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4), "support": tp[c] + fn[c]}
        macro_f1 += f1
    macro_f1 /= len(CATEGORIES)
    return {
        "n": n,
        "accuracy": round(correct / n, 4) if n else 0.0,
        "macro_f1": round(macro_f1, 4),
        "per_class": per_class,
        "confusion": dict(sorted(confusion.items(), key=lambda x: -x[1])),
        "rule_fallback": rule_fallback,
        "avg_latency_ms": round(sum(latencies) / len(latencies) * 1000) if latencies else 0,
        "total_seconds": round(time.time() - started, 1),
        "errors": errors,
    }


def evaluate_reply(db, limit=8):
    tickets = [t for t in db.query(Ticket).order_by(Ticket.id).all() if t.content]
    step = max(1, len(tickets) // limit) if limit else 1
    sample = tickets[::step][:limit]
    results = []
    for t in sample:
        t0 = time.time()
        draft = agent.suggest_reply(db, t, log=False)
        latency = int((time.time() - t0) * 1000)
        cited = [c["index"] for c in draft.get("citations", [])]
        indexes = [int(i) for i in CITE.findall(draft["content"])]
        out_of_range = [i for i in indexes if i not in cited]
        valid = (
            not draft.get("refuse")
            and bool(draft.get("citations"))
            and not out_of_range
            and all(1 <= i <= agent.RETRIEVE_TOP_K for i in indexes)
        )
        results.append({
            "id": t.id,
            "title": t.title,
            "refuse": bool(draft.get("refuse")),
            "content": draft["content"][:200],
            "citations": draft.get("citations", []),
            "citation_indexes": indexes,
            "invalid_indexes": out_of_range,
            "valid": valid,
            "fallback": "引用缺失" in (draft.get("reason") or ""),
            "latency_ms": latency,
        })
    answered = [r for r in results if not r["refuse"]]
    return {
        "n": len(results),
        "refuse_count": len(results) - len(answered),
        "refuse_rate": round((len(results) - len(answered)) / len(results), 4) if results else 0.0,
        "citation_valid_rate": round(sum(1 for r in answered if r["valid"]) / len(answered), 4) if answered else 0.0,
        "invalid_index_total": sum(len(r["invalid_indexes"]) for r in results),
        "template_fallback_count": sum(1 for r in results if r["fallback"]),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in results) / len(results)) if results else 0,
        "samples": results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--classify-limit", type=int, default=0)
    parser.add_argument("--reply-limit", type=int, default=8)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        print("LLM enabled:", agent.enabled())
        cls = evaluate_classify(db, args.classify_limit)
        rep = evaluate_reply(db, args.reply_limit)
    finally:
        db.close()

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "llm": agent.enabled(),
        "model": "deepseek-chat",
        "classification": cls,
        "reply": rep,
    }
    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = pathlib.Path(args.out) if args.out else out_dir / ("eval_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".json")
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n== 分类 ==")
    print("n=%d accuracy=%.4f macro_f1=%.4f fallback=%d avg=%dms" % (
        cls["n"], cls["accuracy"], cls["macro_f1"], cls["rule_fallback"], cls["avg_latency_ms"]))
    print("per class:", {k: v["f1"] for k, v in cls["per_class"].items()})
    print("confusion:", cls["confusion"])
    print("\n== 回复 ==")
    print("n=%d refuse_rate=%.2f citation_valid_rate=%.2f invalid_idx=%d fallback=%d avg=%dms" % (
        rep["n"], rep["refuse_rate"], rep["citation_valid_rate"],
        rep["invalid_index_total"], rep["template_fallback_count"], rep["avg_latency_ms"]))
    print("\n结果写入:", out_path)


if __name__ == "__main__":
    main()
