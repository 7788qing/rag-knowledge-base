import sqlite3

from app.config import settings


def get_connection() -> sqlite3.Connection:
    db_path = settings.log_db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)

    return sqlite3.connect(db_path)

def init_db() -> None:
    conn = get_connection()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS request_logs (
                request_id TEXT PRIMARY KEY NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                user_id TEXT,
                embed_ms REAL,
                search_ms REAL,
                llm_ms REAL,
                elapsed_ms REAL,
                status TEXT NOT NULL,
                error_type TEXT
            )
        """)
        conn.commit()
    finally:
        conn.close()

def save_request_log(
    *,
    request_id: str,
    status: str,
    elapsed_ms: float,
    embed_ms: float | None = None,
    search_ms: float | None = None,
    llm_ms: float | None = None,
    error_type: str | None = None,
) -> None: 
    conn = get_connection()

    try:
        conn.execute("""
            INSERT INTO request_logs (
                request_id, status, elapsed_ms, embed_ms, search_ms, llm_ms, error_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (request_id, status, elapsed_ms, embed_ms, search_ms, llm_ms, error_type))
        conn.commit()
    finally:
        conn.close()

def get_request_stats() -> dict:
    conn = get_connection()
    try:
        row = conn.execute("""
            SELECT
                COUNT(*) AS total,
                COUNT(CASE WHEN status = 'success' THEN 1 END) AS success_count,
                COUNT(CASE WHEN status = 'failed' THEN 1 END) AS failed_count,
                COUNT(CASE WHEN status = 'empty' THEN 1 END) AS empty_count,
                AVG(elapsed_ms) AS avg_elapsed_ms,
                AVG(llm_ms) AS avg_llm_ms,
                AVG(embed_ms) AS avg_embed_ms,
                AVG(search_ms) AS avg_search_ms
            FROM request_logs
        """).fetchone()
        total = row[0]
        success_count = row[1]

        if total > 0:
            success_rate = round(success_count / total * 100, 2)
        else:
            success_rate = None
        return {
            "total": row[0],
            "success_count": row[1],
            "failed_count": row[2],
            "empty_count": row[3],
            "avg_elapsed_ms": row[4],
            "avg_llm_ms": row[5],
            "avg_embed_ms": row[6],
            "avg_search_ms": row[7],
            "success_rate": success_rate,
        }
    finally:
        conn.close()


def get_request_logs(
    limit: int = 20,
    offset: int = 0,
    status: str | None = None,
) -> list[dict]:
    conn = get_connection()

    try:
        conn.row_factory = sqlite3.Row
        sql = """
            SELECT
                request_id,
                created_at,
                embed_ms,
                search_ms,
                llm_ms,
                elapsed_ms,
                status,
                error_type
            FROM request_logs
        """

        params = []

        if status is not None:
            sql += " WHERE status = ?"
            params.append(status)

        sql += " ORDER BY created_at DESC, rowid DESC"
        sql += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = conn.execute(sql, params).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()        