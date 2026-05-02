import streamlit as st
import os
from invcopilot.config import settings
from invcopilot.logging import configure_logging
from invcopilot.providers.router import get_provider
from invcopilot.storage.duckdb_cache import DB_PATH, PriceCache

# Ensure cache is initialized
try:
    _ = PriceCache()
except Exception:
    pass

# Configure logging at startup
configure_logging(settings.LOG_LEVEL)

st.set_page_config(
    page_title="Investment Copilot",
    page_icon="📈",
    layout="wide"
)

# --- Security ---
from invcopilot.security.session import init_security, require_login
init_security()
user = require_login()

sidebar = st.sidebar
sidebar.markdown(f"**User**: {user.username}")
sidebar.markdown(f"**Role**: {user.role}")
if sidebar.button("Logout"):
    from invcopilot.security.session import logout_user
    logout_user()
    st.rerun()
# ----------------


st.title("Investment Copilot")
st.markdown("### Production-Grade Investment MVP")

# --- System Status ---
st.header("System Status")
col1, col2, col3 = st.columns(3)

# 1. Provider Status
provider_router = get_provider()
bbg_ok, bbg_err = provider_router.bloomberg.ping()
fs_ok, fs_err = provider_router.factset.ping()

with col1:
    st.subheader("Bloomberg")
    if bbg_ok:
        st.success("Online")
    else:
        st.error("Offline")

with col2:
    st.subheader("FactSet")
    if fs_ok:
        st.success("Online")
    else:
        st.error("Offline")

# 2. Cache Status
cache_exists = os.path.exists(DB_PATH)
with col3:
    st.subheader("Cache (DuckDB)")
    if cache_exists:
        st.success(f"Active ({DB_PATH})")
        # Registry stats
        try:
            conn = duckdb.connect(DB_PATH)
            # Check if tables exist
            tables = [t[0] for t in conn.execute("SHOW TABLES").fetchall()]
            
            u_count = 0
            if "dataset_registry" in tables:
                u_count = conn.execute("SELECT COUNT(*) FROM dataset_registry").fetchone()[0]
                
            st.caption(f"Registered Datasets: {u_count}")
            conn.close()
        except Exception:
            pass
    else:
        st.warning(f"Not initialized ({DB_PATH})")

# --- Diagnostics ---
with st.expander("Diagnostics"):
    st.write("Current Configuration:")
    st.json({
        "APP_ENV": settings.APP_ENV,
        "LOG_LEVEL": settings.LOG_LEVEL,
        "DEFAULT_PROVIDER": settings.DEFAULT_PROVIDER,
        "BLOOMBERG_CONFIGURED": bool(settings.BLOOMBERG_API_KEY),
        "FACTSET_CONFIGURED": bool(settings.FACTSET_USERNAME)
    })
    
    st.write("Last Provider Errors:")
    if not bbg_ok and bbg_err:
        st.warning(f"Bloomberg: {bbg_err.message} - {bbg_err.details}")
    if not fs_ok and fs_err:
        st.warning(f"FactSet: {fs_err.message} - {fs_err.details}")

st.markdown("---")
st.info("Navigate to **Universe** to screen stocks or **Prices** to view history.")
