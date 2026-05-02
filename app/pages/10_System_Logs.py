import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
import json
import os
from datetime import datetime

st.set_page_config(page_title="System Logs", layout="wide")
st.title("System Logs 📋")

LOG_FILE = "logs/app.log"

@st.cache_data(ttl=5) # Cache for 5 seconds to reduce IO on reload loop
def load_logs(limit=1000):
    if not os.path.exists(LOG_FILE):
        return pd.DataFrame()
        
    data = []
    # Read from end of file would be better for huge logs, 
    # but for simple implementations, reading lines is okay.
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
            
        # Parse last N lines
        for line in reversed(lines[-limit:]):
            try:
                if not line.strip(): continue
                entry = json.loads(line)
                
                # Flatten some structlog fields for display
                row = {
                    "timestamp": entry.get("timestamp", ""),
                    "level": entry.get("level", "").upper(),
                    "logger": entry.get("logger", ""),
                    "event": entry.get("event", ""),
                }
                
                # Extract extra fields into 'details'
                standard_keys = {"timestamp", "level", "logger", "event", "filename", "lineno"}
                details = {k: v for k, v in entry.items() if k not in standard_keys}
                if details:
                    row["details"] = json.dumps(details)
                else:
                    row["details"] = ""
                    
                data.append(row)
            except:
                pass
                
    except Exception as e:
        st.error(f"Error reading log file: {e}")
        return pd.DataFrame()
        
    return pd.DataFrame(data)

# Controls
col1, col2, col3 = st.columns([1, 1, 2])
with col1:
    if st.button("Refresh Logs"):
        st.cache_data.clear()
        
with col2:
    limit = st.selectbox("Rows to fetch", [100, 500, 1000, 5000], index=1, key="logs_limit")
    
# Main Table
df = load_logs(limit)

if not df.empty:
    # Color coding logic if possible, or just strict table
    
    # Filter
    filter_txt = st.text_input("Search Logs", placeholder="Filter by event text...", key="logs_filter")
    if filter_txt:
        mask = df.astype(str).apply(lambda x: x.str.contains(filter_txt, case=False)).any(axis=1)
        df = df[mask]
        
    st.dataframe(
        df, 
        use_container_width=True,
        column_config={
            "timestamp": st.column_config.DatetimeColumn("Time", format="HH:mm:ss.SSS"),
            "level": st.column_config.TextColumn("Level", width="small"),
            "event": st.column_config.TextColumn("Message", width="large"),
            "details": st.column_config.TextColumn("Details", width="medium"),
        }
    )
else:
    st.info("No logs found yet. Start using the system to generate events!")

st.caption(f"Log Path: {os.path.abspath(LOG_FILE)}")
