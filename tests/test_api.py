"""接口层测试：TestClient + 假实现（FakeEmbedder / FakeChat），不联网。

关键手法：dependency_overrides。
FastAPI 通过 Depends 拿工具，测试里把「拿工具的函数」换掉，
接口代码一行不用改，就能跑在假环境里。
"""
import sqlite3
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch
from uuid import UUID
from app.rag.exceptions import LLMTimeoutError
import app.main as api
from app.main import app, get_embedder, get_llm, get_pipeline, get_store
from app.rag.embedder import FakeEmbedder
from app.rag.llm import FakeChat
from app.rag.qa import QAPipeline
from app.rag.vector_store import VectorStore
from app.database import save_request_log
FAKE_ANSWER = "迟到超过 30 分钟按事假半天处理[1]。"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """每个测试一个干净库 + 假模型 + 临时上传目录。"""
    monkeypatch.setattr(api, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(api.settings, "log_db_path", tmp_path / "request_logs.db")
    store = VectorStore(persist_dir=tmp_path / "chroma")
    embedder = FakeEmbedder()
    llm = FakeChat(FAKE_ANSWER)

    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_embedder] = lambda: embedder
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_pipeline] = lambda: QAPipeline(store, embedder, llm)

    monkeypatch.setattr(api, "VectorStore", lambda: store)
    monkeypatch.setattr(api, "build_embedder", lambda: embedder)
    monkeypatch.setattr(api, "OpenAICompatChat", lambda: llm)
    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["chunks"] == 0


def test_upload_and_list(client):
    content = "# 员工手册\n\n## 考勤\n\n迟到超过 30 分钟按事假半天处理。\n"
    resp = client.post(
        "/api/documents",
        files={"file": ("员工手册.md", content.encode("utf-8"), "text/markdown")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["doc_name"] == "员工手册.md"
    assert body["chunks"] >= 1

    docs = client.get("/api/documents").json()
    assert len(docs) == 1
    assert docs[0]["doc_name"] == "员工手册.md"
    assert docs[0]["chunks"] == body["chunks"]


def test_upload_rejects_unsupported_type(client):
    resp = client.post(
        "/api/documents",
        files={"file": ("病毒.exe", b"binary", "application/octet-stream")},
    )
    assert resp.status_code == 400


def test_ask_returns_answer_with_citation(client):
    content = "# 员工手册\n\n## 考勤\n\n迟到超过 30 分钟按事假半天处理。\n"
    client.post(
        "/api/documents",
        files={"file": ("员工手册.md", content.encode("utf-8"), "text/markdown")},
    )

    resp = client.post("/api/ask", json={"question": "迟到怎么算？", "top_k": 3})
    assert resp.status_code == 200
    body = resp.json()
    assert "事假" in body["answer"]
    assert len(body["citations"]) == 1
    assert body["citations"][0]["doc_name"] == "员工手册.md"
    assert body["elapsed_ms"] >= 0


def test_ask_on_empty_store(client):
    resp = client.post("/api/ask", json={"question": "库是空的会怎样"})
    assert resp.status_code == 200
    assert resp.json()["citations"] == []


def test_delete_document(client):
    content = "# 手册\n\n正文内容若干。\n"
    client.post(
        "/api/documents",
        files={"file": ("临时.md", content.encode("utf-8"), "text/markdown")},
    )
    assert len(client.get("/api/documents").json()) == 1

    resp = client.delete("/api/documents/临时.md")
    assert resp.status_code == 200
    assert client.get("/api/documents").json() == []
    assert client.get("/health").json()["chunks"] == 0


@pytest.mark.parametrize("question", ["", "  ", "\t\n", "　"])
def test_ask_rejects_blank_question(client, question):
    response = client.post("/api/ask", json={"question": question})
    assert response.status_code == 422
def test_ask_returns_504_on_timeout(client):
    with patch.object(
        QAPipeline,
        "ask",
        side_effect=LLMTimeoutError("模型响应超时")
    ):
        response = client.post(
            "/api/ask",
            json={"question": "年假有多少天？"}
        )

    assert response.status_code == 504

    detail = response.json()["detail"]

    assert detail["message"] == "模型响应超时，请稍后重试"
    assert UUID(detail["request_id"]).version == 4
    log_response = client.get(
        "/api/admin/logs",
        params={"status": "failed"},
    )

    assert log_response.status_code == 200

    logs = log_response.json()

    assert len(logs) == 1
    assert logs[0]["status"] == "failed"
    assert logs[0]["error_type"] == "LLMTimeoutError"
    assert logs[0]["request_id"] == detail["request_id"]
def test_admin_stats_empty(client):
    response = client.get("/api/admin/stats")

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 0
    assert data["success_count"] == 0
    assert data["failed_count"] == 0
    assert data["empty_count"] == 0
    assert data["avg_elapsed_ms"] is None
    assert data["avg_llm_ms"] is None
    assert data["success_rate"] is None

def test_admin_stats_with_records(client):
    save_request_log(
        request_id="test-001",
        status="success",
        elapsed_ms=1000,
        llm_ms=800,
    )

    save_request_log(
        request_id="test-002",
        status="success",
        elapsed_ms=2000,
        llm_ms=1200,
    )

    save_request_log(
        request_id="test-003",
        status="failed",
        elapsed_ms=15000,
        error_type="LLMTimeoutError",
    )

    response = client.get("/api/admin/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 3
    assert data["success_count"] == 2
    assert data["failed_count"] == 1
    assert data["empty_count"] == 0
    assert data["avg_elapsed_ms"] == 6000
    assert data["avg_llm_ms"] == 1000
    assert data["success_rate"] == 66.67

@pytest.mark.parametrize(
    "params, expected_code",
    [
        ({"status": "success"}, 200),
        ({"status": "failed"}, 200),
        ({"offset": 0}, 200),
        ({"limit": 1}, 200),
        ({"limit": 100}, 200),
        ({"limit": 0}, 422),
        ({"limit": 101}, 422),
        ({"offset": -1}, 422),
        ({"status": "unknown"}, 422),
    ],
)
def test_admin_logs_params(client, params, expected_code):
    response = client.get("/api/admin/logs", params=params)

    assert response.status_code == expected_code

@pytest.fixture()
def logs_client(client):
    statuses = [
        "success",
        "failed",
        "success",
        "failed",
        "empty",
        "failed",
    ]

    for i, status in enumerate(statuses, start=1):
        save_request_log(
            request_id=f"test-{i:03d}",
            status=status,
            elapsed_ms=1000,
        )

    return client


def test_admin_logs_filter_failed(logs_client):
    response = logs_client.get(
        "/api/admin/logs",
        params={"status": "failed"},
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 3
    assert all(row["status"] == "failed" for row in data)

def test_admin_logs_filter_and_pagination(logs_client):
    response = logs_client.get(
        "/api/admin/logs",
        params={
            "status": "failed",
            "limit": 2,
            "offset": 1,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 2
    assert data[0]["request_id"] == "test-004"
    assert data[1]["request_id"] == "test-002"

def test_admin_logs_offset_out_of_range(logs_client):
    response = logs_client.get(
        "/api/admin/logs",
        params={"limit": 10, "offset": 990},
    )

    assert response.status_code == 200
    assert response.json() == []


def test_ask_when_log_save_fails(client):
    content = "# 员工手册\n\n迟到超过30分钟按事假半天处理。"

    client.post(
        "/api/documents",
        files={"file": ("员工手册.md", content.encode("utf-8"), "text/markdown")},
    )

    with patch(
        "app.main.save_request_log",
        side_effect=sqlite3.OperationalError("模拟数据库写入失败"),
    ) as mock_save:
        response = client.post(
            "/api/ask",
            json={"question": "迟到怎么算？"},
        )
    mock_save.assert_called_once()

    assert response.status_code == 200

    data = response.json()

    assert "事假" in data["answer"]
    assert len(data["citations"]) == 1