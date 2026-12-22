"""本地运行：python -m streamlit run app/ui/admin.py --server.address 127.0.0.1 --server.port 8502"""
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

import httpx
import streamlit as st

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.ui.design import hero, theme

API = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
STATUS = {"success": "成功", "failed": "失败", "empty": "空检索"}
COLORS = ["#24459e", "#C35C43", "#A38241"]
STAGES = {"embed_ms": "向量化", "search_ms": "向量检索", "llm_ms": "模型生成"}
CST = timezone(timedelta(hours=8))


def fetch(path, **params):
    response = httpx.get(f"{API}/api/admin/{path}", params=params, timeout=5.0)
    response.raise_for_status()
    return response.json()


def display(value, unit):
    return "暂无数据" if value is None else f"{value:,.2f}{unit}"


def overview(stats):
    with st.container(horizontal=True):
        for name, value in [
            ("总请求数", f"{stats['total']:,}"),
            ("成功率", display(stats["success_rate"], "%")),
            ("失败次数", f"{stats['failed_count']:,}"),
            ("平均响应耗时", display(stats["avg_elapsed_ms"], " ms")),
        ]:
            st.metric(name, value, border=True)
    if not stats["total"]:
        st.info("还没有请求记录。通过 FastAPI 完成一次问答后，点击刷新数据。")
        return

    left, right = st.columns([2, 3], border=True)
    with left:
        st.markdown("**请求状态分布**")
        counts = [{"状态": label, "次数": stats[key + "_count"]} for key, label in STATUS.items()]
        st.vega_lite_chart({
            "data": {"values": counts},
            "height": 160,
            "mark": {"type": "arc", "innerRadius": 50, "padAngle": 0.025},
            "encoding": {
                "theta": {"field": "次数", "type": "quantitative"},
                "color": {"field": "状态", "type": "nominal", "legend": None,
                          "scale": {"domain": list(STATUS.values()), "range": COLORS}},
                "tooltip": [{"field": "状态", "type": "nominal"}, {"field": "次数", "type": "quantitative"}],
            },
        }, theme=None, width="stretch")
        st.caption("　·　".join(f"{r['状态']} {r['次数']:,}" for r in counts))
    with right:
        st.markdown("**各阶段平均耗时 · 毫秒**")
        values = [{"阶段": label, "耗时": stats.get("avg_" + key)} for key, label in STAGES.items()]
        if any(v["耗时"] is not None for v in values):
            st.vega_lite_chart({
                "data": {"values": values},
                "height": 160,
                "mark": {"type": "bar", "color": "#24459e", "cornerRadiusEnd": 5, "size": 23},
                "encoding": {
                    "y": {"field": "阶段", "type": "nominal", "title": None,
                          "scale": {"domain": list(STAGES.values())}},
                    "x": {"field": "耗时", "type": "quantitative", "title": None},
                    "tooltip": [{"field": "耗时", "type": "quantitative", "format": ".2f"}],
                },
            }, width="stretch")
        st.caption("　·　".join(f"{v['阶段']} {display(v['耗时'], ' ms')}" for v in values))
    st.caption("概览统计全部已入库请求。各阶段仅计算有计时的记录，缺失值不计入平均数。")


def local_time(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).astimezone(CST).strftime("%Y-%m-%d %H:%M:%S")


def change_page(step=0):
    st.session_state.page = st.session_state.page + step if step else 1


def logs(stats):
    st.subheader("请求日志")
    st.session_state.setdefault("page", 1)
    filters, sizes = st.columns([3, 1])
    choice = filters.radio("请求状态", ["全部", *STATUS.values()], horizontal=True, on_change=change_page)
    size = sizes.selectbox("每页条数", [10, 20, 50, 100], index=1, on_change=change_page)
    status = next((key for key, label in STATUS.items() if label == choice), None)
    total = stats[status + "_count"] if status else stats["total"]
    pages = max(1, (total + size - 1) // size)
    page = st.session_state.page = min(st.session_state.page, pages)
    params = {"limit": size, "offset": (page - 1) * size}
    if status:
        params["status"] = status
    rows = fetch("logs", **params)
    if not rows:
        st.info("当前条件下没有请求记录。")
        return

    table = []
    for row in rows:
        table.append({
            "北京时间": local_time(row["created_at"]),
            "状态": STATUS.get(row["status"], "未知"),
            "总耗时": row["elapsed_ms"],
            **{label: row[key] for key, label in STAGES.items()},
            "异常类型": row["error_type"] or "—",
            "请求编号": row["request_id"],
        })
    st.dataframe(table, hide_index=True, width="stretch", height=min(460, 40 + len(rows) * 36),
                 column_config={k: st.column_config.NumberColumn(format="%.2f ms")
                                for k in ["总耗时", *STAGES.values()] if any(r[k] is not None for r in table)})
    info, prev, nxt = st.columns([4, 1, 1], vertical_alignment="center")
    info.caption(f"共 {total:,} 条　·　第 {page} / {pages} 页　·　默认按时间从新到旧")
    prev.button("上一页", disabled=page <= 1, on_click=change_page, args=(-1,), width="stretch")
    nxt.button("下一页", disabled=page >= pages, on_click=change_page, args=(1,), width="stretch")


st.set_page_config(page_title="Folio · 运行监控", page_icon=":material/monitoring:", layout="wide")
theme()
title, refresh = st.columns([5, 1], vertical_alignment="center")
title.markdown("**Folio　 /　 管理后台**")
refresh.button("刷新数据", icon=":material/refresh:", width="stretch")
try:
    stats = fetch("stats")
    hero("运行监控", f"最近更新　{datetime.now(CST):%Y-%m-%d %H:%M:%S}（北京时间）", compact=True)
    overview(stats)
    logs(stats)
except httpx.HTTPStatusError as exc:
    st.error(f"管理接口返回 HTTP {exc.response.status_code}，请检查后端日志后刷新。")
except httpx.HTTPError:
    st.error("无法连接管理接口，请确认 FastAPI 已启动并检查 API_BASE_URL，然后刷新。")
except (ValueError, KeyError, TypeError):
    st.error("管理接口返回的数据格式异常，请检查前后端版本。")
