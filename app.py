"""RateFlow dashboard. Start with:  streamlit run app.py

All business logic lives in src/; this file only handles uploads, settings and display.
"""
from __future__ import annotations

import copy
import tempfile
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from src.pipeline import run
from src.report_generator import write_report
from src.utils import load_config, setup_logging

st.set_page_config(page_title="RateFlow", page_icon="📊", layout="wide")
st.markdown("<style>.block-container{padding-top:1.5rem} [data-testid='stMetricValue']{font-size:1.6rem}</style>",
            unsafe_allow_html=True)

BASE = load_config()
S = BASE["statuses"]
COLOURS = {S["no_change"]: "#A9D18E", S["increased"]: "#C00000", S["decreased"]: "#2E75B6", S["new"]: "#5B9BD5",
           S["missing"]: "#FFC000", S["exception"]: "#ED7D31"}

st.sidebar.title("📊 RateFlow")
st.sidebar.caption("Transport rate comparison · synthetic demo data")
with st.sidebar.expander("Input files", expanded=False):
    st.write("Leave empty to use the sample files.")
    up_existing = st.file_uploader("Existing valid rates", type="xlsx")
    up_generated = st.file_uploader("Newly generated rates", type="xlsx")
header_mode = st.sidebar.radio("Header row", ["Detect automatically", "Fixed row"], horizontal=True)
header_row = st.sidebar.number_input("Excel row of the header", 1, 50, 7, disabled=header_mode != "Fixed row")
tol_abs = st.sidebar.number_input("No-change tolerance (amount)", 0.0, 100.0, float(BASE["tolerance"]["absolute"]), 0.01)
tol_pct = st.sidebar.number_input("No-change tolerance (%)", 0.0, 20.0, float(BASE["tolerance"]["percent"]), 0.1)
zero_add = st.sidebar.toggle("Treat missing additional charges as 0",
                             value=BASE["calculation"]["missing_additional_charges_as_zero"])
need_overlap = st.sidebar.toggle("Require overlapping validity", value=BASE["matching"]["require_overlapping_validity"])
go = st.sidebar.button("Compare rates", type="primary", use_container_width=True)


def config_from_sidebar() -> dict:
    cfg = copy.deepcopy(BASE)
    cfg["input"]["header_row"] = "auto" if header_mode == "Detect automatically" else int(header_row)
    cfg["tolerance"].update(absolute=tol_abs, percent=tol_pct)
    cfg["calculation"]["missing_additional_charges_as_zero"] = zero_add
    cfg["matching"]["require_overlapping_validity"] = need_overlap
    return cfg


if go or "result" not in st.session_state:
    if bool(up_existing) != bool(up_generated):
        st.sidebar.error("Upload both files, or none to use the sample data.")
        st.stop()
    cfg = config_from_sidebar()
    plog = setup_logging()
    with tempfile.TemporaryDirectory() as tmp:
        paths = (None, None)
        if up_existing:
            paths = (Path(tmp) / "existing.xlsx", Path(tmp) / "generated.xlsx")
            paths[0].write_bytes(up_existing.getvalue())
            paths[1].write_bytes(up_generated.getvalue())
        progress = st.progress(0, "Reading workbooks...")
        try:
            res = run(cfg, *paths)
            progress.progress(70, "Writing Excel report...")
            report = write_report(res, cfg, plog.records, Path(tmp) / "out")
            st.session_state.report = (report.name, report.read_bytes())
        except (ValueError, FileNotFoundError) as exc:
            progress.empty()
            st.error(f"Could not process the files: {exc}")
            st.info("Check that both files contain the rate columns (see README) and that the header row setting is right.")
            st.stop()
        progress.empty()
    st.session_state.result, st.session_state.cfg = res, cfg

res, cfg = st.session_state.result, st.session_state.cfg
c, comp = res.counts, res.comparison

st.title("Transport Rate Comparison")
st.caption("Existing valid rates vs newly generated rates · matched on composite ID and route · "
           "differences are generated minus existing · per-unit amounts, never added across currencies")

k = st.columns(6)
k[0].metric("Rates processed", f"{c['existing_rows'] + c['generated_rows']:,}")
k[1].metric("Matching rate", f"{c['match_rate_pct']} %")
k[2].metric("Increased", f"{c['increased']:,}")
k[3].metric("Decreased", f"{c['decreased']:,}")
k[4].metric("New / missing", f"{c['new']:,} / {c['missing']:,}")
k[5].metric("Data quality issues", f"{len(res.quality):,}")

t_over, t_table, t_routes, t_quality = st.tabs(["📈 Overview", "🔎 Comparison table", "🛣️ Routes & modes", "🧹 Data quality"])

with t_over:
    a, b = st.columns([1, 1.3])
    sc = comp["status"].value_counts().reset_index()
    a.plotly_chart(px.pie(sc, names="status", values="count", hole=0.55, color="status", color_discrete_map=COLOURS,
                          title="Rates by status"), use_container_width=True)
    changed = comp[comp["status"].isin([S["increased"], S["decreased"]])]
    b.plotly_chart(px.histogram(changed, x="difference_pct", color="status", nbins=50, color_discrete_map=COLOURS,
                                title="Size of rate changes (%)").update_layout(bargap=0.05), use_container_width=True)
    st.subheader("Potential unit-rate changes by currency")
    st.dataframe(res.by_currency, hide_index=True, use_container_width=True)
    st.caption("Sum of per-unit differences. These are not realised amounts: they depend on volumes shipped.")

with t_table:
    f1, f2, f3, f4, f5 = st.columns(5)
    sel = {
        "status": f1.multiselect("Status", sorted(comp["status"].unique())),
        "mode": f2.multiselect("Mode", sorted(comp["mode"].dropna().unique())),
        "container_type": f3.multiselect("Container", sorted(comp["container_type"].dropna().unique())),
        "currency_generated": f4.multiselect("Currency", sorted(comp["currency_generated"].dropna().unique())),
    }
    search = f5.text_input("Route or contract")
    view = comp
    for col, values in sel.items():
        if values:
            view = view[view[col].isin(values)]
    if search:
        q = search.upper()
        view = view[view["route_id"].str.contains(q, regex=False) | view["contract_no"].astype(str).str.contains(q, regex=False)]
    st.write(f"{len(view):,} rows")
    st.dataframe(view.drop(columns=["match_key", "composite_id"]), hide_index=True, use_container_width=True, height=520)

with t_routes:
    a, b = st.columns(2)
    inc = changed.groupby("route_id", as_index=False)["difference_pct"].mean().sort_values("difference_pct").tail(15)
    a.plotly_chart(px.bar(inc, x="difference_pct", y="route_id", orientation="h", color_discrete_sequence=["#C00000"],
                          title="Routes with the largest average increase (%)").update_layout(yaxis_title=None),
                   use_container_width=True)
    by_mode = comp[comp["status"].isin(COLOURS)].groupby(["mode", "status"], as_index=False).size()
    b.plotly_chart(px.bar(by_mode, x="mode", y="size", color="status", color_discrete_map=COLOURS,
                          title="Status by transportation mode"), use_container_width=True)
    by_type = changed.groupby(["container_type", "status"], as_index=False)["difference_pct"].mean()
    st.plotly_chart(px.bar(by_type, x="container_type", y="difference_pct", color="status", barmode="group",
                           color_discrete_map=COLOURS, title="Average change by container type (%)"),
                    use_container_width=True)

with t_quality:
    q = res.quality
    st.write(f"**{len(q):,}** records were quarantined, de-duplicated or flagged. Each row keeps its file, "
             "sheet and Excel row so it can be fixed at the source.")
    if len(q):
        st.plotly_chart(px.bar(q.groupby(["status", "reason"], as_index=False).size(), x="size", y="reason",
                               color="status", orientation="h", title="Issues by reason").update_layout(yaxis_title=None),
                        use_container_width=True)
    st.dataframe(q, hide_index=True, use_container_width=True)

name, data = st.session_state.report
st.sidebar.download_button("⬇️ Download Excel report", data, file_name=name, use_container_width=True,
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
