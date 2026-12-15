# -*- coding: utf-8 -*-
"""Agent 规则单元测试：拒答阈值口径 + 决策分支（不依赖 LLM / 数据库）。"""
from app import agent


def test_should_refuse_threshold():
    assert agent.should_refuse([]) is True
    assert agent.should_refuse([{"score": 2.99}]) is True
    assert agent.should_refuse([{"score": 3.0}]) is False


def _ticket(priority="medium", amount=100.0):
    class _T:
        pass

    t = _T()
    t.priority = priority
    t.amount = amount
    return t


def test_decide_branches():
    cls = {"confidence": 0.9, "emotion": "neutral"}
    assert agent.decide(_ticket(), cls, {"refuse": True})["decision"] == "escalate"
    assert agent.decide(_ticket(), cls, {"refuse": False})["decision"] == "auto"
    assert agent.decide(_ticket(amount=500), cls, {"refuse": False})["decision"] == "suggest"
    assert agent.decide(_ticket(priority="high"), cls, {"refuse": False})["decision"] == "suggest"
    assert agent.decide(_ticket(), {"confidence": 0.9, "emotion": "negative"}, {"refuse": False})["decision"] == "suggest"
    assert agent.decide(_ticket(), {"confidence": 0.55, "emotion": "neutral"}, {"refuse": False})["decision"] == "suggest"
    assert agent.decide(_ticket(), {"confidence": 0.3, "emotion": "neutral"}, {"refuse": False})["decision"] == "escalate"
