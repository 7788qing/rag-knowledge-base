"""运行 python -m streamlit run app/ui/app.py。"""
from pathlib import Path
import sys

import streamlit as st

# 兼容 Streamlit 文件入口和云端 runpy 入口。
ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ui import api_client as api
from app.ui.design import theme
from app.ui.views import chat, documents, sidebar

st.set_page_config(page_title="Folio · 私有知识库", page_icon=":material/menu_book:", layout="wide")

ss = st.session_state
ss.setdefault("dark", False)
ss.setdefault("page", "问答")
ss.setdefault("sessions", {})
ss.setdefault("upload_key", 0)

theme(ss.dark)

health, docs = api.snapshot()
sidebar(health)
if ss.page == "文档":
    documents(docs, bool(health))
else:
    chat(health, docs)
