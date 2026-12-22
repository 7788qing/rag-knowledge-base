"""两个页面共享的本地样式与插画。"""
import base64
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).with_name("assets")


def theme(dark=False):
    st.html(ASSETS / "styles.css")
    if dark:
        st.html(ASSETS / "night.css")


def hero(title, subtitle, compact=False):
    encoded = base64.b64encode((ASSETS / "library.jpg").read_bytes()).decode("ascii")
    st.html(f'<style>:root{{--art:url("data:image/jpeg;base64,{encoded}")}}</style>')
    size = " compact" if compact else ""
    st.html(f'<section class="vista{size}"><div class="kicker">私有知识库　 /　 LIBRARY</div>'
            f'<h1>{title}</h1><p>{subtitle}</p></section>')
