# -*- coding: utf-8 -*-
"""LLM 重试策略：4xx（除 429）不重试，5xx / 429 / 网络异常才重试。"""
import pytest

from app import llm


class _Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


def _patch(monkeypatch, responses, calls):
    import httpx

    class _FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, *args, **kwargs):
            calls.append(1)
            return responses.pop(0)

    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: _FakeClient())


def test_llm_does_not_retry_4xx(monkeypatch):
    calls = []
    _patch(monkeypatch, [_Resp(400, text="bad request")], calls)
    with pytest.raises(llm.LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}])
    assert "HTTP 400" in str(exc.value)
    assert len(calls) == 1


def test_llm_retries_5xx_then_succeeds(monkeypatch):
    calls = []
    ok = _Resp(200, {"choices": [{"message": {"content": "ok"}}]})
    _patch(monkeypatch, [_Resp(503, text="busy"), ok], calls)
    assert llm.chat([{"role": "user", "content": "hi"}]) == "ok"
    assert len(calls) == 2
