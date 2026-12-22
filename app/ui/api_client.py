"""问答页的 HTTP 和云端直连适配。每个浏览器会话单独缓存概览。"""
import os
from time import monotonic
from urllib.parse import quote

import httpx
import streamlit as st


class ServiceError(Exception):
    pass


def request(method, path, **kwargs):
    direct = os.getenv("APP_MODE") == "direct"
    try:
        if direct:
            from app.ui import direct_backend

            resp = getattr(direct_backend, method)(path, **kwargs)
        else:
            base = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
            resp = getattr(httpx, method)(base + path, timeout=5 if method == "get" else 180, **kwargs)
        data = resp.json()
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ServiceError("请求超时，请稍后再试。") from exc
    except Exception as exc:
        raise ServiceError("服务暂时不可用，请检查连接后刷新。") from exc

    if resp.status_code != 200:
        detail = data.get("detail", "") if isinstance(data, dict) else ""
        if isinstance(detail, dict):
            message = detail.get("message", "请求失败")
            if detail.get("request_id"):
                message += " · 请求编号 " + detail["request_id"]
        else:
            message = detail if isinstance(detail, str) and resp.status_code < 500 else ""
        raise ServiceError(message or f"请求失败（HTTP {resp.status_code}）")
    return data


def remove(name):
    filename = name if os.getenv("APP_MODE") == "direct" else quote(name, safe="")
    return request("delete", "/api/documents/" + filename)


def refresh():
    st.session_state.pop("overview", None)


def snapshot():
    cached = st.session_state.get("overview")
    if cached and monotonic() - cached[0] < 30:
        return cached[1:]
    health = docs = None
    try:
        health = request("get", "/health")
        docs = request("get", "/api/documents")
    except ServiceError:
        pass
    st.session_state.overview = (monotonic(), health, docs)
    return health, docs
