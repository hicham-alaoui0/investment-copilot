"""
Streamlit Session Helpers.
Integrates AuthContext with st.session_state.
"""
import streamlit as st
import time
from typing import Optional

from invcopilot.security.context import AuthContext, sign_token, verify_token, set_execution_context
from invcopilot.security.auth import authenticate, bootstrap_admin_if_empty

SESSION_KEY_TOKEN = "auth_token"

def init_security():
    """Call this at the top of the app."""
    # Ensure bootstrap admin exists
    bootstrap_admin_if_empty()
    
    # Restore context from session
    token = st.session_state.get(SESSION_KEY_TOKEN)
    ctx = verify_token(token)
    
    if ctx:
        # Valid session, set thread context
        set_execution_context(ctx)
        
        # Auto-refresh mechanism?
        # For now, just accept token until expired.
    else:
        # Invalid or logged out
        set_execution_context(None)
        if SESSION_KEY_TOKEN in st.session_state:
            del st.session_state[SESSION_KEY_TOKEN]

def login_user(username, password) -> bool:
    """Attempts login, sets session state."""
    ctx = authenticate(username, password)
    if ctx:
        token = sign_token(ctx)
        st.session_state[SESSION_KEY_TOKEN] = token
        set_execution_context(ctx)
        return True
    return False

def logout_user():
    """Clear session."""
    if SESSION_KEY_TOKEN in st.session_state:
        del st.session_state[SESSION_KEY_TOKEN]
    set_execution_context(None)

def get_current_user() -> Optional[AuthContext]:
    """Gets user from thread context (reliable) or session (UI)."""
    # 1. Thread Context (Best for tools)
    from invcopilot.security.context import get_execution_context
    ctx = get_execution_context()
    if ctx: return ctx
    
    # 2. Session Fallback (UI components)
    token = st.session_state.get(SESSION_KEY_TOKEN)
    return verify_token(token)

def require_login():
    """Streamlit guard: stops script if not logged in."""
    user = get_current_user()
    if not user:
        st.warning("Please log in to access this page.")
        # Minimal login form if we want redirect?
        # Usually redirect to Home/Login
        st.switch_page("pages/00_Login.py")
        st.stop()
    return user
