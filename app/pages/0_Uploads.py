import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
import duckdb
import os
from datetime import date
from io import BytesIO

from invcopilot.config import settings
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.storage.datasets import register_dataset, list_datasets
from invcopilot.logging import get_logger

logger = get_logger(__name__)

st.set_page_config(page_title="Data Uploads - Investment Copilot")
st.title("Data Uploads (FactSet)")

st.info(f"Target Directory: `{settings.FACTSET_UPLOAD_DIR}`")
os.makedirs(settings.FACTSET_UPLOAD_DIR, exist_ok=True)

tab1, tab2, tab3 = st.tabs(["Upload Universe", "Upload Prices", "Dataset Registry"])

def get_conn():
    return duckdb.connect(DB_PATH)

# --- Tab 1: Universe ---
with tab1:
    st.header("Ingest Universe Data")
    st.markdown("Expected columns: `ticker` (required), `price`, `adv_usd`")
    
    univ_file = st.file_uploader("Universe File", type=["csv", "xlsx", "parquet"], key="univ_all")
    col1, col2 = st.columns(2)
    univ_index_code = col1.text_input("Index Code", "SPX Index")
    univ_as_of = col2.date_input("As Of Date", date.today())
    
    if univ_file and st.button("Ingest Universe"):
        with st.spinner("Ingesting universe..."):
            try:
                # 1. Read File
                if univ_file.name.endswith(".csv"):
                    df = pd.read_csv(univ_file)
                elif univ_file.name.endswith(".xlsx"):
                    df = pd.read_excel(univ_file)
                else: 
                     df = pd.read_parquet(univ_file)
                
                # 2. Validation
                if "ticker" not in df.columns:
                     st.error("Missing required column: 'ticker'")
                     st.stop()
                
                # 3. Add Metadata Columns
                df["index_code"] = univ_index_code
                df["as_of"] = univ_as_of
                
                # Ensure other cols exist lightly
                if "price" not in df.columns: df["price"] = None
                if "adv_usd" not in df.columns: df["adv_usd"] = None

                # 4. Ingest to DuckDB (fs_universe)
                conn = get_conn()
                try:
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS fs_universe (
                            index_code VARCHAR,
                            as_of DATE,
                            ticker VARCHAR,
                            price DOUBLE,
                            adv_usd DOUBLE,
                            ingested_at TIMESTAMP
                        )
                    """)
                    
                    # Delete existing for this index/date to allow overwrite
                    conn.execute("DELETE FROM fs_universe WHERE index_code = ? AND as_of = ?", [univ_index_code, univ_as_of])
                    
                    # Insert
                    # Select specific columns to match schema order or name
                    load_df = df[["index_code", "as_of", "ticker", "price", "adv_usd"]].copy()
                    load_df["ingested_at"] = pd.Timestamp.now()
                    
                    conn.register("univ_load_df", load_df)
                    conn.execute("INSERT INTO fs_universe SELECT * FROM univ_load_df")
                    
                    count = len(load_df)
                    st.success(f"Successfully loaded {count} rows.")
                    
                    # 5. Register Dataset
                    register_dataset(
                        dataset_type="universe",
                        source_name="factset_upload",
                        filename=univ_file.name,
                        row_count=count,
                        notes=f"Index: {univ_index_code}, Date: {univ_as_of}"
                    )
                    
                    # Preview
                    st.dataframe(conn.execute("SELECT * FROM fs_universe WHERE index_code = ? AND as_of = ? LIMIT 20", [univ_index_code, univ_as_of]).fetch_df())

                finally:
                    conn.close()
                    
            except Exception as e:
                st.error(f"Ingestion failed: {e}")
                logger.error("Universe ingestion failed", error=str(e))


# --- Tab 2: Prices ---
with tab2:
    st.header("Ingest Price Data")
    st.markdown("Expected columns: `date` (required), `ticker` (required), `value` (required)")
    
    px_file = st.file_uploader("Prices File", type=["csv", "xlsx", "parquet"], key="px_all")
    px_field = st.text_input("Field Code (e.g. PX_LAST)", "PX_LAST")
    
    if px_file and st.button("Ingest Prices"):
        with st.spinner("Ingesting prices..."):
            try:
                # 1. Read File
                if px_file.name.endswith(".csv"):
                    df = pd.read_csv(px_file)
                elif px_file.name.endswith(".xlsx"):
                    df = pd.read_excel(px_file)
                else: 
                     df = pd.read_parquet(px_file)
                
                # 2. Validation
                req_cols = ["date", "ticker", "value"]
                missing = [c for c in req_cols if c not in df.columns]
                if missing:
                     st.error(f"Missing columns: {missing}")
                     st.stop()
                
                # 3. Add Metadata
                df["field"] = px_field
                
                # 4. Ingest to DuckDB (fs_prices)
                conn = get_conn()
                try:
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS fs_prices (
                            date DATE,
                            ticker VARCHAR,
                            field VARCHAR,
                            value DOUBLE,
                            ingested_at TIMESTAMP
                        )
                    """)
                    
                    # Overwrite policy? Append? 
                    # For bulk loading, typically we might wipe overlap or just append. 
                    # Let's clean intersection based on date/ticker? Too slow.
                    # Just append for MVP.
                    
                    load_df = df[["date", "ticker", "field", "value"]].copy()
                    load_df["date"] = pd.to_datetime(load_df["date"]).dt.date
                    load_df["ingested_at"] = pd.Timestamp.now()
                    
                    conn.register("px_load_df", load_df)
                    conn.execute("INSERT INTO fs_prices SELECT * FROM px_load_df")
                    
                    count = len(load_df)
                    st.success(f"Successfully loaded {count} rows.")
                    
                    # 5. Register Dataset
                    register_dataset(
                        dataset_type="prices",
                        source_name="factset_upload",
                        filename=px_file.name,
                        row_count=count,
                        notes=f"Field: {px_field}"
                    )
                    
                    # Preview some data
                    st.subheader("Data Preview (Wide Format)")
                    # Just show basic select
                    st.dataframe(conn.execute("SELECT * FROM fs_prices ORDER BY ingested_at DESC LIMIT 20").fetch_df())

                finally:
                    conn.close()
            
            except Exception as e:
                st.error(f"Ingestion failed: {e}")
                logger.error("Price ingestion failed", error=str(e))

# --- Tab 3: Registry ---
with tab3:
    st.header("Dataset Registry")
    if st.button("Refresh Registry"):
        st.experimental_rerun()
        
    df_reg = list_datasets()
    if not df_reg.empty:
        st.dataframe(df_reg)
    else:
        st.info("No datasets registered yet.")
