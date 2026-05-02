"""Tool execution audit logging."""
import json
import uuid
import duckdb
from datetime import datetime
from typing import Any, Dict, Optional
from invcopilot.logging import get_logger

logger = get_logger(__name__)

class ToolAuditLogger:
    """Logs tool usage to DuckDB."""
    
    def __init__(self, db_path: str = "prices.duckdb"):
        self.db_path = db_path
        self._init_table()

    def _init_table(self):
        try:
            conn = duckdb.connect(self.db_path)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tool_audit (
                    run_id VARCHAR,
                    timestamp TIMESTAMP,
                    tool_name VARCHAR,
                    args_json VARCHAR,
                    result_ok BOOLEAN,
                    result_preview VARCHAR,
                    error_msg VARCHAR
                )
            """)
            conn.close()
        except Exception as e:
            logger.error("Failed to init tool_audit table", error=str(e))

    def log(
        self, 
        tool_name: str, 
        args: Dict[str, Any], 
        result: Dict[str, Any]
    ) -> str:
        """
        Log execution and return run_id.
        Result is the final JSON dict returned by tool.
        """
        run_id = str(uuid.uuid4())
        timestamp = datetime.now()
        
        args_json = json.dumps(args, default=str)
        result_ok = result.get("ok", False)
        
        preview = result.get("preview_md", "")
        if not preview and "data" in result:
             # If raw data was returned (shouldn't be for LLM, but just in case)
             preview = str(result["data"])[:200]
             
        error_msg = str(result.get("error", ""))
        
        try:
            conn = duckdb.connect(self.db_path)
            conn.execute("""
                INSERT INTO tool_audit 
                (run_id, timestamp, tool_name, args_json, result_ok, result_preview, error_msg)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (run_id, timestamp, tool_name, args_json, result_ok, preview, error_msg))
            conn.close()
            logger.info(f"Audited tool: {tool_name}", run_id=run_id, ok=result_ok)
        except Exception as e:
            logger.error("Failed to write audit log", error=str(e))
            
        return run_id
