"""Bloomberg Intraday Data Service."""
import pandas as pd
from datetime import datetime
from typing import Optional, List, Any, Dict
from invcopilot.logging import get_logger
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.bloomberg.session import BlpSessionManager

logger = get_logger(__name__)

class IntradayService:
    """Service for fetching Intraday Bars and Ticks."""

    def __init__(self, session_manager: BlpSessionManager):
        self._manager = session_manager
        self._service_name = "//blp/refdata"

    def get_intraday_bars(
        self, 
        security: str, 
        event_type: str, 
        interval_min: int, 
        start_dt_utc: datetime, 
        end_dt_utc: datetime
    ) -> ProviderResult[pd.DataFrame]:
        """
        Fetch intraday bars (OHLCV).
        event_type: TRADE, BID, ASK, BID_BEST, ASK_BEST, etc.
        """
        # Validation
        valid_events = ["TRADE", "BID", "ASK", "BID_BEST", "ASK_BEST", "BEST_BID", "BEST_ASK"]
        if event_type.upper() not in valid_events:
             return ProviderResult(ok=False, error=ProviderError("BLOOMBERG_INTRADAY", "get_intraday_bars", f"Invalid event_type: {event_type}"))

        ok, err = self._manager.open_service(self._service_name)
        if not ok: return ProviderResult(ok=False, error=err)

        try:
            service = self._manager.get_service(self._service_name)
            request = service.createRequest("IntradayBarRequest")
            
            request.set("security", security)
            request.set("eventType", event_type.upper())
            request.set("interval", interval_min)
            
            # Format: YYYY-MM-DDTHH:MM:SS
            request.set("startDateTime", start_dt_utc.strftime("%Y-%m-%dT%H:%M:%S"))
            request.set("endDateTime", end_dt_utc.strftime("%Y-%m-%dT%H:%M:%S"))
            
            logger.info("Requesting Intraday Bars", security=security, interval=interval_min)
            
            events, req_err = self._manager.send_request(request)
            if req_err: return ProviderResult(ok=False, error=req_err)
            
            df = self._parse_bars(events)
            if df.empty:
                 return ProviderResult(
                    ok=False, 
                    error=ProviderError("BLOOMBERG_INTRADAY", "get_intraday_bars", "No data returned")
                )
            
            return ProviderResult(ok=True, data=df)

        except Exception as e:
            return ProviderResult(ok=False, error=ProviderError("BLOOMBERG_INTRADAY", "get_intraday_bars", str(e)))

    def get_intraday_ticks(
        self, 
        security: str, 
        event_types: List[str], 
        start_dt_utc: datetime, 
        end_dt_utc: datetime
    ) -> ProviderResult[pd.DataFrame]:
        """
        Fetch intraday ticks.
        event_types: List of [TRADE, AT_TRADE, BEST_BID, BEST_ASK, etc.]
        """
        ok, err = self._manager.open_service(self._service_name)
        if not ok: return ProviderResult(ok=False, error=err)

        try:
            service = self._manager.get_service(self._service_name)
            request = service.createRequest("IntradayTickRequest")
            
            request.set("security", security)
            for et in event_types:
                request.getElement("eventTypes").appendValue(et.upper())
                
            request.set("includeConditionCodes", True)
            
            request.set("startDateTime", start_dt_utc.strftime("%Y-%m-%dT%H:%M:%S"))
            request.set("endDateTime", end_dt_utc.strftime("%Y-%m-%dT%H:%M:%S"))
            
            logger.info("Requesting Intraday Ticks", security=security, events=event_types)
            
            events, req_err = self._manager.send_request(request)
            if req_err: return ProviderResult(ok=False, error=req_err)
            
            df = self._parse_ticks(events)
            if df.empty:
                 return ProviderResult(
                    ok=False, 
                    error=ProviderError("BLOOMBERG_INTRADAY", "get_intraday_ticks", "No data returned")
                )
            
            return ProviderResult(ok=True, data=df)
            
        except Exception as e:
            return ProviderResult(ok=False, error=ProviderError("BLOOMBERG_INTRADAY", "get_intraday_ticks", str(e)))

    def _parse_bars(self, events: List[Any]) -> pd.DataFrame:
        data = []
        for ev in events:
            for msg in ev:
                if msg.asElement().hasElement("barData"):
                    bar_data = msg.getElement("barData")
                    bar_tick_data = bar_data.getElement("barTickData")
                    for i in range(bar_tick_data.numValues()):
                        bar = bar_tick_data.getValue(i)
                        row = {
                            "time": bar.getElementAsDatetime("time"),
                            "open": bar.getElementAsFloat("open"),
                            "high": bar.getElementAsFloat("high"),
                            "low": bar.getElementAsFloat("low"),
                            "close": bar.getElementAsFloat("close"),
                            "volume": bar.getElementAsInteger("volume"),
                            "numEvents": bar.getElementAsInteger("numEvents")
                        }
                        data.append(row)
        if not data: return pd.DataFrame()
        return pd.DataFrame(data).set_index("time")

    def _parse_ticks(self, events: List[Any]) -> pd.DataFrame:
        data = []
        for ev in events:
            for msg in ev:
                if msg.asElement().hasElement("tickData"):
                    tick_data = msg.getElement("tickData")
                    tick_data_array = tick_data.getElement("tickData")
                    for i in range(tick_data_array.numValues()):
                        tick = tick_data_array.getValue(i)
                        row = {
                            "time": tick.getElementAsDatetime("time"),
                            "type": tick.getElementAsString("type"),
                            "value": tick.getElementAsFloat("value"),
                            "size": tick.getElementAsInteger("size")
                        }
                        if tick.hasElement("conditionCodes"):
                            row["conditionCodes"] = tick.getElementAsString("conditionCodes")
                        data.append(row)
        if not data: return pd.DataFrame()
        return pd.DataFrame(data).set_index("time")
