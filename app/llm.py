# -*- coding: utf-8 -*-
"""DeepSeek 调用封装：超时 / 限流 / 5xx 重试，JSON 模式。"""
import json
import time

import httpx

from .config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, LLM_ENABLED

RETRIES = 3
TIMEOUT = 60


class LLMError(RuntimeError):
    pass


def enabled() -> bool:
    return LLM_ENABLED and bool(DEEPSEEK_API_KEY)


def chat(messages, temperature=0.0, max_tokens=800, json_mode=False) -> str:
    if not enabled():
        raise LLMError("LLM 未启用或缺少 DEEPSEEK_API_KEY")
    url = DEEPSEEK_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + DEEPSEEK_API_KEY, "Content-Type": "application/json"}

    last = ""
    for attempt in range(RETRIES):
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                resp = client.post(url, json=payload, headers=headers)
            if resp.status_code >= 500 or resp.status_code == 429:
                last = "HTTP %d" % resp.status_code
                if attempt < RETRIES - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
            if resp.status_code >= 400:
                # 4xx（除 429）是确定性错误（鉴权 / 参数 / 余额不足），重试没有意义
                raise LLMError("LLM 调用失败：HTTP %d %s" % (resp.status_code, resp.text[:120]))
            return resp.json()["choices"][0]["message"]["content"]
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = "%s: %s" % (type(exc).__name__, exc)
            if attempt < RETRIES - 1:
                time.sleep(1.5 * (attempt + 1))
            continue
    raise LLMError("LLM 调用失败：%s" % last)
