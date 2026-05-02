"""Paper Trading Dashboard."""
import streamlit as st
import pandas as pd
import duckdb
from datetime import datetime

from invcopilot.config import settings
from invcopilot.logging import get_logger
from invcopilot.brokers.ibkr.client import IBClient
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.agent.tools_ibkr_langchain import ib_approve_draft, ib_submit_order, ibkr_cancel_order

# --- Security ---
from invcopilot.security.session import init_security, require_login
from invcopilot.security.rbac import ROLE_ADMIN
init_security()
user = require_login()
# ----------------

logger = get_logger(__name__)

st.set_page_config(page_title="Paper Trading Manager", layout="wide")

st.markdown("## 🛡️ Safe Paper Trading Manager")

# 1. Config Status
with st.expander("🔌 Connection Settings", expanded=True):
    cols = st.columns(4)
    cols[0].metric("Mode", settings.IBKR_MODE.upper())
    cols[1].metric("Host", settings.IBKR_HOST)
    if settings.IBKR_MODE.lower() != "paper":
        st.error("⚠️ Application is NOT in PAPER mode. Trading controls are disabled.")
        st.stop()
        
    if st.button("Ping Gateway"):
        try:
            client = IBClient()
            res = client.ping()
            if res.ok:
                st.success(f"Connected! Server Time: {res.meta.get('server_time')}")
            else:
                st.error(f"Ping Failed: {res.error}")
        except Exception as e:
            st.error(f"Error: {e}")

tabs = st.tabs(["1. Pending Drafts", "2. Approved (Ready to Submit)", "3. History & Active"])

# --- TAB 1: DRAFTS (Review) ---
with tabs[0]:
    st.subheader("📝 Pending Drafts")
    st.info("Drafts require ADMIN approval to proceed.")
    
    conn = duckdb.connect(DB_PATH)
    try:
        drafts_df = conn.execute("""
            SELECT * FROM order_drafts 
            WHERE status = 'DRAFT' 
            ORDER BY created_at_utc DESC
        """).fetch_df()
    finally:
        conn.close()
        
    if drafts_df.empty:
        st.write("No pending drafts.")
    else:
        for idx, row in drafts_df.iterrows():
            with st.container(border=True):
                c1, c2, c3 = st.columns([3, 2, 2])
                with c1:
                    price_display = row['limit_price'] if row['limit_price'] and row['limit_price'] > 0 else 'MKT'
                    st.markdown(f"**{row['action']} {row['quantity']} {row['symbol']}** @ {price_display}")
                    st.caption(f"ID: `{row['draft_id']}` | Type: {row['order_type']}")
                with c2:
                    st.caption(f"Created by: {row['created_by_username']} at {row['created_at_utc']}")
                with c3:
                    if user.role == ROLE_ADMIN:
                        # Admin Controls
                        st.write("**Admin Action**")
                        col_app, col_rej = st.columns(2)
                        
                        if col_app.button("Approve", key=f"app_{row['draft_id']}", type="primary"):
                             res = ib_approve_draft.invoke({"draft_id": row['draft_id'], "approved": True})
                             st.success(res)
                             st.rerun()
                             
                        if col_rej.button("Reject", key=f"rej_{row['draft_id']}"):
                             reason = st.text_input("Reason", key=f"reason_{row['draft_id']}")
                             if st.button("Confirm Reject", key=f"conf_rej_{row['draft_id']}"):
                                 res = ib_approve_draft.invoke({"draft_id": row['draft_id'], "approved": False, "reason": reason})
                                 st.success(res)
                                 st.rerun()
                    else:
                        st.warning("Waiting for Admin Approval")

# --- TAB 2: APPROVED (Submit) ---
with tabs[1]:
    st.subheader("🚀 Ready to Submit")
    st.info("Approved orders awaiting execution.")
    
    conn = duckdb.connect(DB_PATH)
    try:
        approved_df = conn.execute("""
            SELECT * FROM order_drafts 
            WHERE status = 'APPROVED' 
            ORDER BY approved_at_utc DESC
        """).fetch_df()
    finally:
        conn.close()

    if approved_df.empty:
        st.write("No approved orders ready for submission.")
    else:
        for idx, row in approved_df.iterrows():
            with st.container(border=True):
                c1, c2, c3 = st.columns([3, 2, 2])
                with c1:
                    st.markdown(f"**{row['action']} {row['quantity']} {row['symbol']}**")
                    st.caption(f"Approved Limit: {row['limit_price']}")
                    st.caption(f"ID: `{row['draft_id']}`")
                with c2:
                    st.write(f"Approved By: {row['approved_by_user_id']}")
                    if row['reject_reason']: # Just in case logic quirk
                        st.caption(f"Note: {row['reject_reason']}")
                with c3:
                    if user.role == ROLE_ADMIN:
                        # Submission Flow
                        confirm_str = f"CONFIRM {row['draft_id']}"
                        st.code(confirm_str, language="text")
                        confirm_text = st.text_input("Confirm", placeholder=confirm_str, key=f"sub_in_{row['draft_id']}")
                        
                        if st.button("🚀 SUBMIT TO IBKR", key=f"btn_sub_{row['draft_id']}", type="primary"):
                             if confirm_text != confirm_str:
                                 st.error("Invalid confirmation string.")
                             else:
                                 with st.spinner("Transmitting..."):
                                     res = ib_submit_order.invoke({
                                         "draft_id": row['draft_id'],
                                         "confirmation": confirm_text
                                     })
                                     st.success(res)
                                     st.rerun()
                    else:
                        st.warning("Only Admins can execute orders.")

# --- TAB 3: HISTORY ---
with tabs[2]:
    st.subheader("Order History")
    if st.button("Refresh"): st.rerun()
    
    conn = duckdb.connect(DB_PATH)
    history = conn.execute("SELECT * FROM order_drafts WHERE status IN ('SUBMITTED', 'REJECTED') ORDER BY created_at_utc DESC LIMIT 50").fetch_df()
    conn.close()
    st.dataframe(history, use_container_width=True)
