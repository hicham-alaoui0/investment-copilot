"""
Admin Dashboard.
User Management and Audit Logs.
"""
import streamlit as st
import pandas as pd
import duckdb
import datetime

from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.security.session import require_login, get_current_user
from invcopilot.security.rbac import ROLE_ADMIN
from invcopilot.security.auth import create_user

# 1. Require Login & Admin Role
user = require_login()
if user.role != ROLE_ADMIN:
    st.error("Access Denied. Admin permissions required.")
    st.stop()

st.set_page_config(page_title="Admin Panel", layout="wide")
st.title("🛡️ Admin Panel")
st.caption(f"Logged in as: {user.username} ({user.role})")

tab_users, tab_audit, tab_drafts = st.tabs(["User Management", "Audit Logs", "Approvals"])

# --- User Management ---
with tab_users:
    st.subheader("Create New User")
    with st.form("create_user"):
        col1, col2, col3 = st.columns(3)
        new_user = col1.text_input("Username")
        new_pass = col2.text_input("Password", type="password")
        new_role = col3.selectbox("Role", ["user", "admin"])
        
        if st.form_submit_button("Create User"):
            if create_user(new_user, new_pass, new_role):
                st.success(f"User {new_user} created.")
            else:
                st.error("Failed to create user (username likely exists).")

    st.subheader("Existing Users")
    conn = duckdb.connect(DB_PATH)
    users_df = conn.execute("SELECT user_id, username, role, is_active, last_login_utc FROM users").df()
    conn.close()
    st.dataframe(users_df, use_container_width=True)

# --- Audit Logs ---
with tab_audit:
    st.subheader("Security Audit Logs")
    
    conn = duckdb.connect(DB_PATH)
    # Action Logs
    st.markdown("**Action Audit**")
    logs_df = conn.execute("SELECT * FROM action_audit ORDER BY ts_utc DESC LIMIT 100").df()
    st.dataframe(logs_df, use_container_width=True)
    
    # Auth Logs
    st.markdown("**Auth Events**")
    auth_df = conn.execute("SELECT * FROM auth_audit ORDER BY ts_utc DESC LIMIT 100").df()
    st.dataframe(auth_df, use_container_width=True)
    conn.close()

# --- Approvals (Drafts) ---
with tab_drafts:
    st.subheader("Order Approvals")
    
    conn = duckdb.connect(DB_PATH)
    drafts_df = conn.execute("""
        SELECT draft_id, created_at_utc, symbol, action, quantity, status, created_by_username
        FROM order_drafts 
        WHERE status = 'DRAFT'
        ORDER BY created_at_utc DESC
    """).df()
    conn.close()
    
    if drafts_df.empty:
        st.info("No pending drafts.")
    else:
        st.dataframe(drafts_df)
        
        # Approval Action
        st.divider()
        st.markdown("#### Review Draft")
        
        col_d, col_act, col_reas = st.columns([2, 1, 2])
        target_id = col_d.text_input("Draft ID (copy from above)")
        decision = col_act.selectbox("Decision", ["Approve", "Reject"])
        reason = col_reas.text_input("Reason / Note")
        
        if st.button("Submit Decision"):
            if not target_id:
                st.error("Enter Draft ID")
            else:
                # We can call the tool logic directly or duplicate meaningful logic here?
                # Better to use the tool function or duplicate specific logic to keep UI clean.
                # Let's import the tool implementation for consistency?
                # Or just update DB directly since we are Admin UI.
                
                new_status = 'APPROVED' if decision == 'Approve' else 'REJECTED'
                conn = duckdb.connect(DB_PATH)
                conn.execute("""
                    UPDATE order_drafts 
                    SET status = ?, approved_by_user_id = ?, approved_at_utc = ?, reject_reason = ?
                    WHERE draft_id = ?
                """, (new_status, user.user_id, datetime.datetime.utcnow(), reason, target_id))
                conn.close()
                st.success(f"Draft {target_id} marked as {new_status}")
                st.rerun()
