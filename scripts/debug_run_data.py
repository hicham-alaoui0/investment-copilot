import duckdb
import pandas as pd
import json
from invcopilot.storage.duckdb_cache import DB_PATH

conn = duckdb.connect(DB_PATH)
try:
    res = conn.execute("SELECT top_data_json FROM alpha_pipeline_runs ORDER BY created_at DESC LIMIT 1").fetchone()
    if res:
        data = json.loads(res[0])
        print("KEYS:", data[0].keys() if data else "EMPTY LIST")
        print("SAMPLE:", data[0] if data else "EMPTY")
    else:
        print("NO RUNS FOUND")
finally:
    conn.close()
