import os
from io import BytesIO

import pandas as pd
import requests
import streamlit as st


def backend_url() -> str:
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


st.set_page_config(page_title="Payments Reconciliation", layout="wide")
st.title("Payments Reconciliation System")

st.caption("Upload transactions + bank settlements, reconcile deterministically, then explain mismatches via Groq.")

col1, col2 = st.columns(2)
with col1:
    tx_file = st.file_uploader("Upload Transactions CSV", type=["csv"], key="tx_file")
with col2:
    st_file = st.file_uploader("Upload Settlements CSV", type=["csv"], key="st_file")

if "dataset_id" not in st.session_state:
    st.session_state["dataset_id"] = None
if "reconcile_result" not in st.session_state:
    st.session_state["reconcile_result"] = None
if "explain_result" not in st.session_state:
    st.session_state["explain_result"] = None


def api_post(path: str, **kwargs):
    url = f"{backend_url()}{path}"
    return requests.post(url, timeout=120, **kwargs)


upload_col, reconcile_col, explain_col = st.columns(3)

with upload_col:
    if st.button("1) Upload", type="primary", disabled=not (tx_file and st_file)):
        files = {
            "transactions_file": (tx_file.name, tx_file.getvalue(), "text/csv"),
            "settlements_file": (st_file.name, st_file.getvalue(), "text/csv"),
        }
        resp = api_post("/v1/upload", files=files)
        if resp.status_code >= 400:
            st.error(resp.text)
        else:
            data = resp.json()
            st.session_state["dataset_id"] = data["dataset_id"]
            st.session_state["reconcile_result"] = None
            st.session_state["explain_result"] = None
            st.success(f"Uploaded. dataset_id={data['dataset_id']}")

with reconcile_col:
    if st.button("2) Reconcile", disabled=not st.session_state["dataset_id"]):
        resp = api_post("/v1/reconcile", json={"dataset_id": st.session_state["dataset_id"]})
        if resp.status_code >= 400:
            st.error(resp.text)
        else:
            st.session_state["reconcile_result"] = resp.json()
            st.session_state["explain_result"] = None
            st.success("Reconciliation complete.")

with explain_col:
    if st.button("3) Explain mismatches (Groq)", disabled=not st.session_state.get("reconcile_result")):
        resp = api_post("/v1/explain", json={"dataset_id": st.session_state["dataset_id"]})
        if resp.status_code >= 400:
            st.error(resp.text)
        else:
            st.session_state["explain_result"] = resp.json()
            st.success("Explanation generated.")


res = st.session_state.get("reconcile_result")
if res:
    stats = res.get("stats", {})
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Matched", stats.get("matched_count", 0))
    m2.metric("Unmatched txns", stats.get("unmatched_transactions_count", 0))
    m3.metric("Unmatched settlements", stats.get("unmatched_settlements_count", 0))
    m4.metric("Amount diff (txns - settlements)", round(stats.get("amount_difference_unmatched_txns_minus_settlements", 0.0), 2))

    # Simple visualization of mismatch counts
    chart_df = pd.DataFrame(
        {
            "bucket": ["matched", "unmatched_txns", "unmatched_settlements"],
            "count": [
                stats.get("matched_count", 0),
                stats.get("unmatched_transactions_count", 0),
                stats.get("unmatched_settlements_count", 0),
            ],
        }
    )
    st.bar_chart(chart_df.set_index("bucket"))

    tabs = st.tabs(["Matched records", "Unmatched transactions", "Unmatched settlements", "Inferred schema"])
    with tabs[0]:
        df = pd.json_normalize(res.get("matched_records", []))
        st.dataframe(df, use_container_width=True, height=350)
    with tabs[1]:
        df = pd.DataFrame(res.get("unmatched_transactions", []))
        st.dataframe(df, use_container_width=True, height=350)
    with tabs[2]:
        df = pd.DataFrame(res.get("unmatched_settlements", []))
        st.dataframe(df, use_container_width=True, height=350)
    with tabs[3]:
        st.json(stats.get("inferred_schema", {}))


ex = st.session_state.get("explain_result")
if ex:
    st.subheader("LLM Explanation")
    st.write(ex.get("narrative", ""))

    issues = ex.get("issues", [])
    if issues:
        df = pd.DataFrame(issues)
        st.dataframe(df[["category", "severity", "description"]], use_container_width=True)
        for iss in issues:
            with st.expander(f"{iss.get('category')} ({iss.get('severity', 'info')})"):
                st.write(iss.get("description", ""))
                examples = iss.get("examples", [])
                if examples:
                    st.json(examples)

