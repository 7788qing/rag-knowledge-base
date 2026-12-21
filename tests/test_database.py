from contextlib import closing
import sqlite3
import pytest

from app import database as db
@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    path = tmp_path / "request_logs.db"
    monkeypatch.setattr(db.settings, "log_db_path", path)
    db.init_db()
    return path
def test_init_db_creates_empty_table(temp_db):
    assert temp_db.is_file()

    with closing(db.get_connection()) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM request_logs"
        ).fetchone()[0]

    assert count == 0
def test_save_request_log(temp_db):
    db.save_request_log(
        request_id="test-001",
        status="success",
        elapsed_ms=1639,
    )
    with closing(db.get_connection()) as conn:
        row = conn.execute(
            "SELECT status, elapsed_ms FROM request_logs WHERE request_id = ?",
            ("test-001",),
        ).fetchone()
        assert row == ("success", 1639)

def test_save_timeout_log(temp_db):
    db.save_request_log(
        request_id="test-002",
        status="failed",
        elapsed_ms=15000,
        error_type="LLMTimeoutError",
    )
    with closing(db.get_connection()) as conn:
        row = conn.execute(
            """
            SELECT status, elapsed_ms, error_type
            FROM request_logs
            WHERE request_id = ?
            """,
            ("test-002",),
        ).fetchone()
        assert row == ("failed", 15000, "LLMTimeoutError")

def test_duplicate_request_id(temp_db):
    db.save_request_log(
        request_id="test-003",
        status="success",
        elapsed_ms=1200,
    )
    with pytest.raises(sqlite3.IntegrityError):
        db.save_request_log(
            request_id="test-003",
            status="failed",
            elapsed_ms=5000,
        )
    with closing(db.get_connection()) as conn:
        row = conn.execute(
            """
            SELECT status, elapsed_ms
            FROM request_logs
            WHERE request_id = ?
            """,
            ("test-003",),
        ).fetchone()
        assert row == ("success", 1200)

def test_init_db_preserves_data(temp_db):
    db.save_request_log(
        request_id="test-004",
        status="success",
        elapsed_ms=2000,
    )
    for _ in range(5):
        db.init_db()
    with closing(db.get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT request_id, status, elapsed_ms
            FROM request_logs
            """
        ).fetchall()
        assert len(rows) == 1
        assert rows[0] == ("test-004", "success", 2000)

def test_save_empty_log(temp_db):
    db.save_request_log(
        request_id="test-005",
        status="empty",
        elapsed_ms=213,
        embed_ms=210,
        search_ms=3,
    )
    with closing(db.get_connection()) as conn:
        row = conn.execute(
            """
            SELECT status, embed_ms, search_ms, llm_ms, error_type
            FROM request_logs
            WHERE request_id = ?
            """,
            ("test-005",),
        ).fetchone()
    assert row == ("empty", 210, 3, None, None)