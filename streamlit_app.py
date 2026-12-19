"""Streamlit Community Cloud 部署入口（单进程直连模式）。

云端免费版只能跑一个 Streamlit 进程，起不了 FastAPI 后端。
所以这个入口做三件事：

  1. 把平台 Secrets 里的密钥注入环境变量（config 会读到）；
  2. 打开直连模式（APP_MODE=direct），UI 直接在进程内调 RAG 管线；
  3. 执行现有界面文件，界面代码完全复用，一行不改。

本地也能这样跑：
    streamlit run streamlit_app.py
"""
import os
import runpy
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent

_SECRET_KEYS = (
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "EMBEDDING_API_KEY",
    "EMBEDDING_BASE_URL",
    "EMBEDDING_MODEL",
)

# 1) 云端 Secrets → 环境变量
try:
    for _key in _SECRET_KEYS:
        if _key in st.secrets:
            os.environ[_key] = str(st.secrets[_key])
except Exception:
    pass  # 本地没有 secrets.toml，正常，继续用 .env

# 2) 直连模式（云端没有独立后端进程）
os.environ.setdefault("APP_MODE", "direct")

# 3) 复用现有界面
runpy.run_path(str(ROOT / "app" / "ui" / "app.py"), run_name="__main__")
