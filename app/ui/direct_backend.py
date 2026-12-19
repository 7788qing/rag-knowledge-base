"""进程内直连后端：没有 FastAPI 时，让前端直接调用 RAG 管线。

为什么需要它：
  Streamlit Community Cloud（免费）只能跑「一个」Streamlit 进程，
  没法同时起 FastAPI 后端。这个模块把接口层那几个动作搬进进程内，
  前端只需把 HTTP 调用换成直连调用，UI 代码一行不用改。

对外提供三个函数（签名刻意模仿 httpx）：
  get(path) / post(path, json, files) / delete(path)
返回一个带 status_code / json() / text 的轻量响应对象。
"""
from __future__ import annotations

import json as _json
import tempfile
import time
from pathlib import Path

from app.config import settings
from app.ingestion.parsers import ParseError
from app.rag.embedder import build_embedder
from app.rag.llm import OpenAICompatChat
from app.rag.qa import QAPipeline
from app.rag.vector_store import VectorStore, ingest_file

ALLOWED_SUFFIX = {".pdf", ".docx", ".md", ".markdown", ".txt"}

_state: dict = {}


class Resp:
    """模拟 httpx.Response 的两个属性，够前端用就行。"""

    def __init__(self, status_code: int, payload) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload

    @property
    def text(self) -> str:
        return _json.dumps(self._payload, ensure_ascii=False)


def _bootstrap(store: VectorStore) -> None:
    """云端容器重启后文件系统会重置，这里自动把 data/raw 里的文档重新入库。

    只跑一次（库为空时），91 块大约 3 秒，首屏可接受。
    """
    raw_dir = settings.data_dir / "raw"
    if not raw_dir.is_dir():
        return
    embedder = build_embedder()
    for path in sorted(raw_dir.iterdir()):
        if path.suffix.lower() not in ALLOWED_SUFFIX:
            continue
        try:
            ingest_file(path, embedder, store)
        except Exception as exc:  # noqa: BLE001 - 单个文件坏了不该拖垮启动
            print(f"[bootstrap] 跳过 {path.name}: {exc}")


def _pipe() -> QAPipeline:
    """首次调用时建好管线；之后进程内复用。"""
    if "pipe" not in _state:
        store = VectorStore()
        if store.count() == 0:
            _bootstrap(store)
        _state["store"] = store
        _state["pipe"] = QAPipeline(store, build_embedder(), OpenAICompatChat())
    return _state["pipe"]


def get(path: str) -> Resp:
    if path == "/health":
        pipe = _pipe()
        return Resp(
            200,
            {
                "status": "ok",
                "chunks": pipe.store.count(),
                "llm_model": settings.llm_model,
                "embedding_model": settings.embedding_model,
            },
        )
    if path == "/api/documents":
        return Resp(200, _pipe().store.list_documents())
    return Resp(404, {"detail": f"未知路径 {path}"})


def post(path: str, json: dict | None = None, files: dict | None = None) -> Resp:
    if path == "/api/ask":
        question = ((json or {}).get("question") or "").strip()
        if not question:
            return Resp(422, {"detail": "question 不能为空"})
        t0 = time.perf_counter()
        result = _pipe().ask(question, top_k=(json or {}).get("top_k"))
        elapsed = int((time.perf_counter() - t0) * 1000)
        return Resp(
            200,
            {
                "answer": result.answer,
                "citations": [
                    {"index": c.index, "doc_name": c.doc_name, "page_no": c.page_no}
                    for c in result.citations
                ],
                "elapsed_ms": elapsed,
            },
        )

    if path == "/api/documents":
        if not files or "file" not in files:
            return Resp(400, {"detail": "缺少文件字段 file"})
        name, data, _mime = files["file"]
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIX:
            return Resp(400, {"detail": f"不支持的文件类型：{suffix or '(无后缀)'}"})

        # 云端没有持久上传目录，落临时目录即可（入库后就不需要原文件了）
        tmp = Path(tempfile.gettempdir()) / Path(name).name
        tmp.write_bytes(data)
        try:
            n = ingest_file(tmp, build_embedder(), _pipe().store)
        except ParseError as exc:
            return Resp(422, {"detail": str(exc)})
        finally:
            tmp.unlink(missing_ok=True)
        return Resp(200, {"doc_name": name, "chunks": n})

    return Resp(404, {"detail": f"未知路径 {path}"})


def delete(path: str) -> Resp:
    prefix = "/api/documents/"
    if path.startswith(prefix):
        name = path[len(prefix) :]
        _pipe().store.delete_document(name)
        return Resp(200, {"deleted": name})
    return Resp(404, {"detail": f"未知路径 {path}"})
