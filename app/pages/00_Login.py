"""
Login Page.
Entry point for authentication.
"""
import streamlit as st
import time
from invcopilot.security.session import login_user, init_security

# Hide sidebar on login page
st.set_page_config(page_title="InvCopilot Login", layout="centered", initial_sidebar_state="collapsed")

# Init security (bootstrap admin if needed)
init_security()

# If already logged in, redirect home
if st.session_state.get("auth_token"):
    st.switch_page("Home.py")

st.title("🔐 Investment Copilot")
st.markdown("Please log in to continue.")

with st.form("login_form"):
    username = st.text_input("Username").strip()
    password = st.text_input("Password", type="password")
    
    submit = st.form_submit_button("Log In", use_container_width=True)
    
    if submit:
        if not username or not password:
            st.error("Please enter credentials.")
        else:
            if login_user(username, password):
                st.success("Login successful!")
                time.sleep(0.5)
                st.switch_page("Home.py")
            else:
                st.error("Invalid username or password.")

st.markdown("---")
st.caption("Secure System | Authorized Access Only")
