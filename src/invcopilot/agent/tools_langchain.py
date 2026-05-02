"""LangChain Tools for Bloomberg."""
from typing import Optional, List, Dict, Any, Union
from datetime import date, datetime, time
import pandas as pd
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.agent.tool_audit import ToolAuditLogger
from invcopilot.bloomberg.session import BlpSessionManager
from invcopilot.bloomberg.instruments import InstrumentLookup
from invcopilot.bloomberg.fields import FieldSearch
from invcopilot.bloomberg.intraday import IntradayService
from invcopilot.providers.bloomberg import BloombergProvider
from langchain_ollama import ChatOllama
from invcopilot.config import settings

def get_llm(model_name: Optional[str] = None, structured: bool = False):
    """
    Get LLM instance. Defaults to Ollama.
    """
    model = model_name or settings.OLLAMA_MODEL or "llama3"
    temperature = settings.OLLAMA_TEMPERATURE or 0.1
    
    llm = ChatOllama(
        model=model,
        temperature=temperature,
        base_url=settings.OLLAMA_BASE_URL or "http://localhost:11434"
    )
    
    if structured:
        # For Ollama, we can use format="json"
        llm = llm.bind(format="json")
        
    return llm

logger = get_logger(__name__)
audit = ToolAuditLogger()

def _format_result(
    tool_name: str, 
    args: dict, 
    ok: bool, 
    data: Optional[pd.DataFrame] = None, 
    error: Any = None,
    meta: Optional[dict] = None
) -> dict:
    """Standardize tool output."""
    
    preview_md = ""
    if ok and data is not None and not data.empty:
        # Check if Index is important (Datetime or Named)
        display_df = data.copy()
        if isinstance(data.index, pd.DatetimeIndex) or data.index.name:
            display_df = display_df.reset_index()
            
        # Create Markdown Preview (First 10 rows for better context)
        preview_md = display_df.head(10).to_markdown(index=False)
        if len(display_df) > 10:
            preview_md += f"\n\n*(... {len(display_df)-10} more rows)*"
    elif not ok:
        preview_md = f"Data not available: {str(error)}"
    else:
        preview_md = "No data found."

    # In a real system we might save data to DB and return a ref
    # For MVP we return preview_md as the primary info for LLM
    
    res = {
        "ok": ok,
        "preview_md": preview_md,
        "data_ref": None, # Could be DuckDB table path
        "error": str(error) if error else None,
        "meta": meta or {}
    }
    
    # Audit
    audit.log(tool_name, args, res)
    return res

# --- TOOLS ---

@tool
def bbg_instrument_search(query: str, max_results: int = 20) -> dict:
    """
    Search for a Bloomberg Instrument/Ticker by name.
    Useful when you don't know the ticker (e.g. 'Apple' -> 'AAPL US Equity').
    """
    args = {"query": query, "max_results": max_results}
    try:
        session = BlpSessionManager()
        svc = InstrumentLookup(session)
        result = svc.search(query, max_results)
        return _format_result("bbg_instrument_search", args, result.ok, result.data, result.error)
    except Exception as e:
        return _format_result("bbg_instrument_search", args, False, error=str(e))

@tool
def bbg_field_search(search: str, max_results: int = 50) -> dict:
    """
    Search for Bloomberg Data Fields.
    Useful to find field codes (e.g. 'Price' -> 'PX_LAST').
    """
    args = {"search": search, "max_results": max_results}
    try:
        session = BlpSessionManager()
        svc = FieldSearch(session)
        result = svc.search(search, max_results)
        return _format_result("bbg_field_search", args, result.ok, result.data, result.error)
    except Exception as e:
        return _format_result("bbg_field_search", args, False, error=str(e))

@tool
def bbg_refdata(securities: List[str], fields: List[str]) -> dict:
    """
    Get Reference Data for securities.
    Example: securities=['AAPL US Equity'], fields=['SECURITY_NAME', 'GICS_SECTOR_NAME']
    """
    args = {"securities": securities, "fields": fields}
    try:
        provider = BloombergProvider() # Uses BlpSessionManager internally
        result = provider.get_ref_data(securities, fields)
        return _format_result("bbg_refdata", args, result.ok, result.data, result.error, result.meta)
    except Exception as e:
        return _format_result("bbg_refdata", args, False, error=str(e))

@tool
def bbg_history(
    securities: List[str], 
    field: str, 
    start: str, 
    end: str, 
    periodicity: str = "DAILY"
) -> dict:
    """
    Get Historical Data (Daily).
    start/end format: YYYY-MM-DD
    """
    args = {"securities": securities, "field": field, "start": start, "end": end, "periodicity": periodicity}
    try:
        provider = BloombergProvider()
        # Parse dates
        start_d = datetime.strptime(start, "%Y-%m-%d").date()
        end_d = datetime.strptime(end, "%Y-%m-%d").date()
        
        # Currently provider only supports Daily via get_history_px, passes interval='1d'
        # If periodicity != DAILY, we might need other logic, but for now map to 1d
        
        result = provider.get_history_px(securities, field, start_d, end_d, interval="1d")
        return _format_result("bbg_history", args, result.ok, result.data, result.error, result.meta)
    except Exception as e:
        return _format_result("bbg_history", args, False, error=str(e))

@tool
def bbg_intraday_bars(
    security: str, 
    event_type: str, 
    interval_min: int, 
    start_dt_utc: str, 
    end_dt_utc: str
) -> dict:
    """
    Get Intraday Bars.
    event_type: TRADE, BID, ASK
    start_dt_utc/end_dt_utc format: YYYY-MM-DDTHH:MM:SS
    """
    args = {"security": security, "event_type": event_type, "interval_min": interval_min, "start": start_dt_utc, "end": end_dt_utc}
    try:
        session = BlpSessionManager()
        svc = IntradayService(session)
        
        s = datetime.strptime(start_dt_utc, "%Y-%m-%dT%H:%M:%S")
        e = datetime.strptime(end_dt_utc, "%Y-%m-%dT%H:%M:%S")
        
        result = svc.get_intraday_bars(security, event_type, interval_min, s, e)
        return _format_result("bbg_intraday_bars", args, result.ok, result.data, result.error)
    except Exception as e:
        return _format_result("bbg_intraday_bars", args, False, error=str(e))

@tool
def bbg_intraday_ticks(
    security: str, 
    event_types: List[str], 
    start_dt_utc: str, 
    end_dt_utc: str
) -> dict:
    """
    Get Intraday Ticks (Raw).
    event_types: ['TRADE', 'BID', 'ASK']
    """
    args = {"security": security, "event_types": event_types, "start": start_dt_utc, "end": end_dt_utc}
    try:
        session = BlpSessionManager()
        svc = IntradayService(session)
        
        s = datetime.strptime(start_dt_utc, "%Y-%m-%dT%H:%M:%S")
        e = datetime.strptime(end_dt_utc, "%Y-%m-%dT%H:%M:%S")
        
        result = svc.get_intraday_ticks(security, event_types, s, e)
        return _format_result("bbg_intraday_ticks", args, result.ok, result.data, result.error)
    except Exception as e:
        return _format_result("bbg_intraday_ticks", args, False, error=str(e))
