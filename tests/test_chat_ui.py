"""用临时响应测试用户页，禁止向实际知识库发起读写请求。"""
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from streamlit.testing.v1 import AppTest


def response(payload, code=200):
    return httpx.Response(code, json=payload)


@pytest.fixture
def frontend(monkeypatch):
    monkeypatch.setenv("APP_MODE", "http")
    monkeypatch.setenv("API_BASE_URL", "http://testserver")
    page = Path(__file__).resolve().parents[1] / "app/ui/app.py"
    with patch("httpx.get") as get, patch("httpx.post") as post, patch("httpx.delete") as delete:
        get.side_effect = lambda url, **kwargs: response(
            {"chunks": 2, "llm_model": "test"} if url.endswith("health")
            else [{"doc_name": "资料.md", "chunks": 2, "pages": 1}]
        )
        yield AppTest.from_file(str(page), default_timeout=12), get, post, delete


def test_overview_reuse_and_refresh(frontend):
    ui, get, _, _ = frontend
    ui.run()
    assert not ui.exception and get.call_count == 2
    ui.toggle[0].set_value(True).run()
    ui.button(key="new_chat").click().run()
    assert not ui.exception and get.call_count == 2
    ui.button(key="refresh").click().run()
    assert get.call_count == 4 and len(ui.session_state.sessions) == 1


def test_ask_and_retry_failure(frontend):
    ui, _, post, _ = frontend
    post.return_value = response(dict(request_id="abc", answer="答复", citations=[], elapsed_ms=20))
    ui.run().chat_input[0].set_value("提问").run()
    assert not ui.exception and post.call_count == 1
    ss = ui.session_state
    assert ss.sessions[ss.current][0]["request_id"] == "abc"
    post.return_value = response({"detail": {"message": "超时", "request_id": "xyz"}}, 504)
    next(button for button in ui.button if button.label == "重新生成").click().run()
    assert "xyz" in ui.error[0].value
    assert ss.sessions[ss.current][0]["answer"] == "答复"


def test_delete_failure_and_cancel(frontend):
    ui, _, _, delete = frontend
    delete.return_value = response({}, 500)
    ui.run().button(key="nav文档").click().run()
    ui.button(key="del-资料.md").click().run()
    assert not delete.called
    next(button for button in ui.button if button.label == "确认删除").click().run()
    assert ui.error and delete.call_count == 1
    next(button for button in ui.button if button.label == "取消").click().run()
    assert not ui.exception and "confirm_delete" not in ui.session_state
