"""用户端组件。会话和评价仅保存在当前 Streamlit 会话。"""
import html
from uuid import uuid4

import streamlit as st

from app.ui import api_client as api
from app.ui.design import ASSETS, hero

ss = st.session_state

EXAMPLES = [
    ("schedule", "考勤制度", "迟到一次扣多少钱？"),
    ("beach_access", "假期政策", "年假没休完可以顺延吗？"),
    ("flight_takeoff", "差旅报销", "出差住宿标准是多少？"),
]


def navigate(page, sid=None):
    ss.page = page
    ss.pop("confirm_delete", None)
    if sid:
        ss.current = sid


def new_chat():
    if not ss.sessions or ss.sessions[ss.current]:
        for sid, turns in ss.sessions.items():
            if not turns:
                navigate("问答", sid)
                return
        ss.current = uuid4().hex
        ss.sessions[ss.current] = []
    navigate("问答")


def sidebar(health):
    if not ss.sessions:
        new_chat()
    with st.sidebar:
        st.html('<div class="brand"><i></i><b>Folio</b></div>')
        st.button("新建对话", icon=":material/add:", on_click=new_chat,
                  key="new_chat", type="primary", width="stretch")
        for page, icon, label in [("问答", "forum", "知识问答"), ("文档", "folder_open", "文档管理")]:
            st.button(label, icon=f":material/{icon}:", key="nav" + page, width="stretch",
                      on_click=navigate, args=(page,), type="secondary" if page == ss.page else "tertiary")
        st.divider()
        st.caption("最近对话")
        with st.container(height=196, border=False):
            for sid, turns in reversed(ss.sessions.items()):
                label = turns[0]["question"] if turns else "新对话"
                st.button(label[:16], key="goto-" + sid, icon=":material/chat_bubble_outline:",
                          type="tertiary", width="stretch", help=label[:120],
                          on_click=navigate, args=("问答", sid))
        st.divider()
        st.toggle("夜间模式", key="dark")
        with st.container(horizontal=True, vertical_alignment="center"):
            if health:
                model = html.escape(str(health.get("llm_model", "")))
                st.html(f'<div class="online">服务正常 · {model}</div>')
            else:
                st.caption("服务未连接")
            st.button("刷新", key="refresh", icon=":material/refresh:", type="tertiary", on_click=api.refresh)


def select_example(question):
    ss.draft = question


def welcome(health, docs):
    subtitle = "上传制度与手册，从回答回到原文"
    if docs:
        subtitle = f'已收录 {len(docs)} 份文档，{health["chunks"]:,} 个知识片段'
    hero("今天想查什么？", subtitle)
    with st.container(key="compose"):
        prompt = st.chat_input("输入问题，按回车发送", key="draft", disabled=not health)
    st.html('<div class="suggest">试试这样问</div>')
    with st.container(key="examples"):
        for col, (icon, label, question) in zip(st.columns(3), EXAMPLES):
            with col:
                st.button(f"**{label}**  \n{question}", icon=f":material/{icon}:",
                          width="stretch", on_click=select_example, args=(question,), disabled=not health)
    return prompt


def render(turn):
    st.html(f'<div class="question">{html.escape(turn["question"])}</div>')
    if "error" in turn:
        st.error(turn["error"])
        return
    with st.container(key="reply-" + turn["id"]):
        st.html('<div class="author"><i></i>Folio</div>')
        st.markdown(turn["answer"])
        if turn["citations"]:
            with st.expander(f"查看出处 · {len(turn['citations'])} 条"):
                for c in turn["citations"]:
                    st.text(f'[{c["index"]}]  {c["doc_name"]}  ·  第 {c["page_no"]} 页')
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f'{turn["elapsed_ms"] / 1000:.2f} 秒', help=turn.get("request_id"))
            st.html('<button class="copy-answer" type="button">复制</button>')
            mark = st.feedback("thumbs", key="vote-" + turn["id"], default=turn.get("vote"))
            turn["vote"] = mark
            if mark is not None:
                st.caption("评价仅在本次会话可见")


def chat(health, docs):
    turns = ss.sessions[ss.current]
    if not health:
        st.warning("未连接知识库，请启动后端并点击侧栏刷新。")
    elif docs is None:
        st.warning("文档列表暂时不可用，可以继续提问。")
    if not turns and "queued" not in ss:
        prompt = welcome(health, docs)
        if not prompt or not prompt.strip():
            return
        ss.queued = prompt.strip()
        st.rerun()

    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader("知识问答")
        if st.button("清空对话", type="tertiary", icon=":material/restart_alt:"):
            turns.clear()
            st.rerun()
    st.html(ASSETS / "copy.html", unsafe_allow_javascript=True)
    for turn in turns:
        render(turn)
    prompt = st.chat_input("输入问题，按回车发送", key="followup", disabled=not health)
    retry = st.button("重新生成", type="tertiary", icon=":material/refresh:", disabled=not health or not turns)
    question = ss.pop("queued", None) or prompt
    if retry:
        question = turns[-1]["question"]
    if not question or not question.strip():
        return
    turn = {"id": uuid4().hex, "question": question.strip()}
    st.html(f'<div class="question">{html.escape(turn["question"])}</div>')
    with st.spinner("正在查找相关资料…"):
        try:
            turn.update(api.request("post", "/api/ask", json={"question": turn["question"]}))
        except api.ServiceError as exc:
            if retry and "error" not in turns[-1]:
                st.error(str(exc))
                return
            turn["error"] = str(exc)
    if retry:
        turns.pop()
    turns.append(turn)
    st.rerun()


def documents(docs, online):
    hero("文档管理", "上传、整理知识库中的资料", compact=True)
    if not online:
        st.warning("未连接知识库，请启动后端并刷新。")
        return
    if "notice" in ss:
        st.success(ss.pop("notice"))
    with st.container(border=True):
        uploaded = st.file_uploader("上传文档", type=["pdf", "docx", "md", "markdown", "txt"],
                                    key=f"upload-{ss.upload_key}", max_upload_size=50)
        if uploaded and st.button("上传并入库", type="primary"):
            try:
                with st.spinner("解析、分块并写入知识库…"):
                    data = api.request("post", "/api/documents",
                                       files={"file": (uploaded.name, uploaded.getvalue(), uploaded.type)})
                ss.notice = f"入库成功，共 {data['chunks']} 个知识片段。"
                ss.upload_key += 1
                api.refresh()
                st.rerun()
            except api.ServiceError as exc:
                st.error(str(exc))
    if docs is None:
        st.error("无法获取文档列表，请稍后刷新。")
        return
    st.subheader(f"已收录 · {len(docs)} 份文档")
    for doc in docs:
        name = doc["doc_name"]
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.text(name)
                st.caption(f"{doc['pages']} 页 · {doc['chunks']} 个片段")
                if st.button("删除", key="del-" + name, type="tertiary", icon=":material/delete:"):
                    ss.confirm_delete = name
                    st.rerun()
            if ss.get("confirm_delete") == name:
                st.warning("删除将同时移除该文档的全部知识片段。")
                with st.container(horizontal=True):
                    if st.button("确认删除"):
                        try:
                            api.remove(name)
                            ss.pop("confirm_delete")
                            api.refresh()
                            st.rerun()
                        except api.ServiceError as exc:
                            st.error(str(exc))
                    if st.button("取消"):
                        ss.pop("confirm_delete")
                        st.rerun()
