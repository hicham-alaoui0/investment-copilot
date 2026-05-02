"""Dataset registry management."""
import json
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any
import pandas as pd
import duckdb

from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc

logger = get_logger(__name__)

def _get_conn() -> duckdb.DuckDBPyConnection:
    """Get a connection to the database."""
    return duckdb.connect(DB_PATH)

def register_dataset(
    dataset_type: str,
    source_name: str,
    filename: str,
    row_count: int,
    schema_json: Optional[Dict[str, Any]] = None,
    notes: Optional[str] = None
) -> str:
    """
    Register a new dataset in the registry.
    
    Args:
        dataset_type: Type of dataset (universe, prices, etc.)
        source_name: Source identifier (e.g. factset_upload)
        filename: Name of the uploaded file
        row_count: Number of rows in the dataset
        schema_json: Schema description
        notes: Optional notes
        
    Returns:
        dataset_id: The UUID of the registered dataset
    """
    conn = _get_conn()
    try:
        dataset_id = str(uuid.uuid4())
        uploaded_at = now_utc()
        
        schema_str = json.dumps(schema_json) if schema_json else None
        
        query = """
            INSERT INTO dataset_registry 
            (dataset_id, dataset_type, source_name, filename, uploaded_at_utc, row_count, schema_json, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """
        
        conn.execute(query, [
            dataset_id, 
            dataset_type, 
            source_name, 
            filename, 
            uploaded_at, 
            row_count, 
            schema_str, 
            notes
        ])
        
        logger.info("Registered dataset", id=dataset_id, type=dataset_type, file=filename)
        return dataset_id
        
    except Exception as e:
        logger.error("Failed to register dataset", error=str(e))
        raise
    finally:
        conn.close()

def list_datasets(dataset_type: Optional[str] = None) -> pd.DataFrame:
    """
    List registered datasets, optionally filtered by type.
    """
    conn = _get_conn()
    try:
        query = "SELECT * FROM dataset_registry"
        params = []
        
        if dataset_type:
            query += " WHERE dataset_type = ?"
            params.append(dataset_type)
            
        query += " ORDER BY uploaded_at_utc DESC"
        
        return conn.execute(query, params).fetch_df()
    finally:
        conn.close()

def latest_dataset(dataset_type: str) -> Optional[Dict[str, Any]]:
    """
    Get the metadata for the most recently uploaded dataset of a given type.
    """
    conn = _get_conn()
    try:
        query = """
            SELECT * FROM dataset_registry 
            WHERE dataset_type = ? 
            ORDER BY uploaded_at_utc DESC 
            LIMIT 1
        """
        result = conn.execute(query, [dataset_type]).fetch_df()
        
        if result.empty:
            return None
            
        # Convert first row to dict
        row = result.iloc[0].to_dict()
        
        # Parse schema if present
        if row.get("schema_json"):
            try:
                row["schema_json"] = json.loads(row["schema_json"])
            except:
                pass
                
        return row
    finally:
        conn.close()
