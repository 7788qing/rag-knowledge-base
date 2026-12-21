from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from app import database as db
from app.main import app


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "log_db_path", tmp_path / "logs.db")
    db.init_db()
    client = TestClient(app)
    page = Path(__file__).resolve().parents[1] / "app/ui/admin.py"
    with patch("httpx.get", side_effect=lambda url, **kw: client.get(httpx.URL(url).path, params=kw["params"])):
        yield AppTest.from_file(str(page), default_timeout=15)
    client.close()


def test_dashboard_empty_and_refresh(dashboard):
    ui = dashboard.run()
    assert not ui.exception
    assert [m.value for m in ui.metric] == ["0", "暂无数据", "0", "暂无数据"]
    db.save_request_log(request_id="only", status="failed", elapsed_ms=10, error_type="LLMTimeoutError")
    ui.button[0].click().run()
    assert not ui.exception
    assert ui.metric[1].value == "0.00%"
    assert ui.dataframe[0].value.iloc[0]["异常类型"] == "LLMTimeoutError"
    ui.radio[0].set_value("成功").run()
    assert ui.info and not ui.dataframe


def test_dashboard_paging_and_filter(dashboard):
    for i in range(23):
        db.save_request_log(request_id=str(i), status="success" if i else "empty",
                            elapsed_ms=300, embed_ms=80, search_ms=2, llm_ms=200 if i else None)
    stats = db.get_request_stats()
    assert stats["avg_embed_ms"] == 80 and stats["avg_search_ms"] == 2
    ui = dashboard.run()
    assert not ui.exception
    assert len(ui.dataframe[0].value) == 20
    ui.button[2].click().run()
    assert len(ui.dataframe[0].value) == 3
    ui.selectbox[0].select(10).run()
    assert ui.button[1].disabled and len(ui.dataframe[0].value) == 10
    ui.button[2].click().run()
    ui.radio[0].set_value("空检索").run()
    assert ui.dataframe[0].value["请求编号"].tolist() == ["0"]
    assert ui.button[1].disabled and ui.button[2].disabled


def test_dashboard_offline(dashboard):
    with patch("httpx.get", side_effect=httpx.ConnectError("offline")):
        ui = dashboard.run()
    assert not ui.exception and ui.error and not ui.metric
