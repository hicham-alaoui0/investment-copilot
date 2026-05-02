"""Pydantic models for Structured Agent Responses."""
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional, Literal

class TableBlock(BaseModel):
    """Represents a data table in the response."""
    title: str
    description: Optional[str] = ""
    columns: List[str]
    rows: List[Dict[str, Any]]
    data_ref: Optional[str] = None # DuckDB table name or query

class ChartBlock(BaseModel):
    """Represents a chart configuration."""
    title: str
    kind: Literal["line", "bar", "area", "scatter"]
    x: str
    y: str
    series: Optional[str] = None # Column for color/grouping
    data_ref: str # DuckDB table name or SQL query
    options: Dict[str, Any] = {}

class ChatResponse(BaseModel):
    """Top-level structured response from the Agent."""
    ok: bool
    title: str = "Assistant Response"
    summary_md: str
    warnings: List[str] = []
    tables: List[TableBlock] = []
    charts: List[ChartBlock] = []
    tool_trace: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}
