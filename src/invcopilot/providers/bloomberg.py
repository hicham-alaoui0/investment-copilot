"""Bloomberg provider implementation."""
import pandas as pd
from datetime import date, datetime
from typing import Optional, List, Any, Dict

from invcopilot.providers.base import MarketDataProvider, ProviderResult, ProviderError
from invcopilot.config import settings, ProviderType
from invcopilot.logging import get_logger
from invcopilot.bloomberg.session import BlpSessionManager, _SDK_AVAILABLE

logger = get_logger(__name__)

class BloombergProvider(MarketDataProvider):
    """Bloomberg data provider (Real Implementation)."""

    def __init__(self) -> None:
        self.api_url = settings.BLOOMBERG_API_URL or "localhost"
        self.port = 8194
        self.provider_name = ProviderType.BLOOMBERG.value
        # Use valid host parsing
        self._manager = BlpSessionManager(host=string_host(self.api_url), port=self.port)

    def ping(self) -> tuple[bool, Optional[ProviderError]]:
        """Check for configuration and SDK availability."""
        # Ping now tries to start session and open RefData as a health check
        ok, err = self._manager.start()
        if not ok:
            return False, err
            
        # Ensure RefData service is accessible
        service_ok, service_err = self._manager.open_service("//blp/refdata")
        if not service_ok:
            return False, service_err
            
        return True, None

    def get_ref_data(self, tickers: List[str], fields: List[str]) -> ProviderResult[pd.DataFrame]:
        """Fetch reference data from Bloomberg."""
        if not tickers or not fields:
             return ProviderResult(ok=True, data=pd.DataFrame())

        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
        
        try:
            # We know service is open from ping() but good to ensure
            self._manager.open_service("//blp/refdata")
            service = self._manager.get_service("//blp/refdata")
            if not service:
                return ProviderResult(ok=False, error=ProviderError(self.provider_name, "get_ref_data", "Service not available"))

            request = service.createRequest("ReferenceDataRequest")
            
            for t in tickers: request.getElement("securities").appendValue(t)
            for f in fields: request.getElement("fields").appendValue(f)
            
            events, req_err = self._manager.send_request(request)
            if req_err:
                return ProviderResult(ok=False, error=req_err)
                
            data_rows = self._parse_ref_data_events(events, fields)
            
            if not data_rows:
                return ProviderResult(
                    ok=False, 
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_ref_data",
                        message="No data returned"
                    )
                )

            df = pd.DataFrame(data_rows)
            return ProviderResult(ok=True, data=df)

        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider=self.provider_name,
                    operation="get_ref_data",
                    message="Request exception",
                    details=str(e)
                )
            )

    def get_universe(
        self, 
        index_code: str, 
        as_of: date, 
        min_price: Optional[float] = None, 
        min_adv_usd: Optional[float] = None
    ) -> ProviderResult[List[str]]:
        """Fetch universe from Bloomberg."""
        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
        
        try:
            self._manager.open_service("//blp/refdata")
            service = self._manager.get_service("//blp/refdata")
            if not service:
                return ProviderResult(ok=False, error=ProviderError(self.provider_name, "get_universe", "Service not available"))
                
            request = service.createRequest("ReferenceDataRequest")
            request.getElement("securities").appendValue(index_code)
            request.getElement("fields").appendValue("INDX_MEMBERS")
            
            overrides = request.getElement("overrides")
            ovr = overrides.appendElement()
            ovr.setElement("fieldId", "END_DATE_OVERRIDE")
            ovr.setElement("value", as_of.strftime("%Y%m%d"))
            
            events, req_err = self._manager.send_request(request)
            if req_err:
                return ProviderResult(ok=False, error=req_err)
                
            tickers = self._parse_index_members(events)
            
            if not tickers:
                 return ProviderResult(
                    ok=False,
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_universe",
                        message="No members found",
                        details=f"Index: {index_code}, Date: {as_of}"
                    )
                )
            
            return ProviderResult(
                ok=True,
                data=tickers,
                meta={"provider": "BLOOMBERG"}
            )
            
        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider=self.provider_name,
                    operation="get_universe",
                    message="Request exception",
                    details=str(e)
                )
            )

    def get_history_px(
        self, 
        tickers: List[str], 
        field: str, 
        start: date, 
        end: date,
        interval: str = "1d"
    ) -> ProviderResult[pd.DataFrame]:
        """Fetch prices from Bloomberg with Intraday Support."""
        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
        
        try:
            self._manager.open_service("//blp/refdata")
            service = self._manager.get_service("//blp/refdata")
            if not service:
                return ProviderResult(ok=False, error=ProviderError(self.provider_name, "get_history_px", "Service not available"))
            
            # Select Request Type based on interval
            if interval == "1d":
                request = service.createRequest("HistoricalDataRequest")
                request.set("periodicitySelection", "DAILY")
                request.set("periodicityAdjustment", "ACTUAL")
                for t in tickers: request.getElement("securities").appendValue(t)
                request.getElement("fields").appendValue(field)
                
                request.set("startDate", start.strftime("%Y%m%d"))
                request.set("endDate", end.strftime("%Y%m%d"))
                
                events, req_err = self._manager.send_request(request)
                if req_err:
                     return ProviderResult(ok=False, error=req_err)

                df = self._parse_historical_data(events, field)
                
            else:
                # Intraday
                logger.info("Fetching Intraday Bars", interval=interval, count=len(tickers))
                
                interval_map = {"1h": 60, "5m": 5, "1m": 1}
                interval_mins = interval_map.get(interval, 60)
                
                all_dfs = []
                for t in tickers:
                    req_i = service.createRequest("IntradayBarRequest")
                    req_i.set("security", t)
                    req_i.set("eventType", "TRADE") # Default to Trade ticks
                    req_i.set("interval", interval_mins) # Minutes
                    
                    start_dt = datetime.combine(start, datetime.min.time())
                    end_dt = datetime.combine(end, datetime.max.time())
                    
                    req_i.set("startDateTime", start_dt.strftime("%Y-%m-%dT%H:%M:%S"))
                    req_i.set("endDateTime", end_dt.strftime("%Y-%m-%dT%H:%M:%S"))
                    
                    events_i, req_err_i = self._manager.send_request(req_i)
                    if not req_err_i:
                        df_i = self._parse_intraday_data(events_i, t)
                        if not df_i.empty:
                            all_dfs.append(df_i)
                
                if not all_dfs:
                     return ProviderResult(
                        ok=False, 
                        error=ProviderError(provider=self.provider_name, operation="get_history_px", message="No intraday data returned")
                     )
                
                # Merge
                df = pd.concat(all_dfs, axis=1)

            if df.empty:
                 return ProviderResult(
                    ok=False,
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_history_px",
                        message="No data returned"
                    )
                )

            # Check for missing tickers
            found = set(df.columns)
            missing = set(tickers) - found
            if missing:
                logger.warning("Missing tickers in response", missing=missing)

            return ProviderResult(ok=True, data=df, meta={"provider": "BLOOMBERG", "interval": interval})

        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider=self.provider_name,
                    operation="get_history_px",
                    message="Request exception",
                    details=str(e)
                )
            )

    def get_field_search(self, query: str) -> ProviderResult[pd.DataFrame]:
        """
        Search for Bloomberg fields using //blp/apiflds service.
        Returns DataFrame with columns: ID, MNEMONIC, DESCRIPTION.
        """
        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
        
        try:
            service_name = "//blp/apiflds"
            if not self._manager.open_service(service_name):
                 return ProviderResult(ok=False, error=ProviderError(self.provider_name, "get_field_search", "APIFLDS Service not available"))
            
            service = self._manager.get_service(service_name)
            request = service.createRequest("FieldSearchRequest")
            request.set("searchSpec", query)
            request.set("returnFieldDocumentation", True)
            
            events, req_err = self._manager.send_request(request)
            if req_err:
                return ProviderResult(ok=False, error=req_err)
            
            data = []
            for ev in events:
                for msg in ev:
                    # Parse FieldSearchResponse
                    if msg.hasElement("fieldData"):
                        arr = msg.getElement("fieldData")
                        for i in range(arr.numValues()):
                            fld = arr.getValue(i)
                            data.append({
                                "ID": fld.getElementAsString("id"),
                                "MNEMONIC": fld.getElementAsString("mnemonic"),
                                "DESCRIPTION": fld.getElementAsString("description"),
                            })
                            
            df = pd.DataFrame(data)
            return ProviderResult(ok=True, data=df)

        except Exception as e:
            return ProviderResult(
                ok=False, 
                error=ProviderError(self.provider_name, "get_field_search", str(e))
            )

    def get_bulk_ref_data(
        self, 
        tickers: List[str], 
        field: str,
        overrides: Optional[Dict[str, Any]] = None
    ) -> ProviderResult[pd.DataFrame]:
        """
        Fetch bulk reference data (array fields).
        e.g., SEGMENT_REVENUE -> Returns rows per ticker/segment.
        """
        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
        
        try:
            self._manager.open_service("//blp/refdata")
            service = self._manager.get_service("//blp/refdata")
            request = service.createRequest("ReferenceDataRequest")
            
            for t in tickers: request.getElement("securities").appendValue(t)
            request.getElement("fields").appendValue(field)
            
            if overrides:
                ovrs = request.getElement("overrides")
                for k, v in overrides.items():
                    o = ovrs.appendElement()
                    o.setElement("fieldId", k)
                    o.setElement("value", str(v))
            
            events, req_err = self._manager.send_request(request)
            if req_err:
                return ProviderResult(ok=False, error=req_err)
                
            # Parse Bulk Data
            # This logic expects the field to return an ARRAY.
            # We flatten it: Ticker, Field_SubCol1, Field_SubCol2...
            
            data = []
            for ev in events:
                for msg in ev:
                    security_data = msg.getElement("securityData")
                    for i in range(security_data.numValues()):
                        sec = security_data.getValue(i)
                        ticker = sec.getElementAsString("security")
                        field_data = sec.getElement("fieldData")
                        
                        if field_data.hasElement(field):
                            # Usually bulk data is an array
                            val = field_data.getElement(field)
                            if val.isArray():
                                for j in range(val.numValues()):
                                    # Each element is a sequence of sub-fields
                                    row_item = val.getValue(j)
                                    # Convert this Element (Sequence) to dict
                                    row_dict = {"ticker": ticker}
                                    
                                    # iterate elements in the sequence
                                    num_elems = row_item.numElements()
                                    for k in range(num_elems):
                                        elem = row_item.getElement(k)
                                        name = str(elem.name())
                                        # Handle types (simple approximation)
                                        try:
                                            row_dict[name] = elem.getValue()
                                        except:
                                            row_dict[name] = str(elem)
                                    
                                    data.append(row_dict)
                            else:
                                # Not an array? Treat as single value
                                data.append({"ticker": ticker, "value": str(val)})
            
            if not data:
                return ProviderResult(ok=True, data=pd.DataFrame()) # Empty is valid
                
            df = pd.DataFrame(data)
            return ProviderResult(ok=True, data=df)

        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(self.provider_name, "get_bulk_ref_data", str(e))
            )
    def _parse_ref_data_events(self, events: List[Any], fields: List[str]) -> List[Dict]:
        data = []
        for ev in events:
            for msg in ev:
                security_data = msg.getElement("securityData")
                for i in range(security_data.numValues()):
                    sec = security_data.getValue(i)
                    ticker = sec.getElementAsString("security")
                    field_data = sec.getElement("fieldData")
                    
                    row = {"ticker": ticker}
                    for f in fields:
                        if field_data.hasElement(f):
                            try:
                                row[f] = field_data.getElementAsFloat(f)
                            except:
                                try:
                                    row[f] = field_data.getElementAsString(f)
                                except:
                                    pass
                    data.append(row)
        return data

    def _parse_index_members(self, events: List[Any]) -> List[str]:
        members = []
        for ev in events:
            for msg in ev:
                security_data = msg.getElement("securityData")
                for i in range(security_data.numValues()):
                    sec = security_data.getValue(i)
                    field_data = sec.getElement("fieldData")
                    if field_data.hasElement("INDX_MEMBERS"):
                        member_array = field_data.getElement("INDX_MEMBERS")
                        for j in range(member_array.numValues()):
                            mem = member_array.getValue(j)
                            # Try common field name variations
                            member_ticker = None
                            if mem.hasElement("Member Ticker and Exchange Code"):
                                member_ticker = mem.getElementAsString("Member Ticker and Exchange Code")
                            elif mem.hasElement("Member Ticker"):
                                member_ticker = mem.getElementAsString("Member Ticker")
                            
                            if member_ticker:
                                members.append(member_ticker + " Equity")
                            else:
                                # Log structure for debug
                                try:
                                    logger.warning("Unrecognized Index Member Element", element=str(mem))
                                except:
                                    pass
        return members

    def _parse_historical_data(self, events: List[Any], field: str) -> pd.DataFrame:
        all_data = {} 
        for ev in events:
            for msg in ev:
                security_data = msg.getElement("securityData")
                ticker = security_data.getElementAsString("security")
                field_data = security_data.getElement("fieldData")
                
                dates = []
                values = []
                
                for i in range(field_data.numValues()):
                    pt = field_data.getValue(i)
                    if pt.hasElement(field):
                        d_str = pt.getElementAsString("date")
                        val = pt.getElementAsFloat(field)
                        dates.append(pd.to_datetime(d_str))
                        values.append(val)
                
                if dates:
                    all_data[ticker] = pd.Series(values, index=dates)

        if not all_data:
            return pd.DataFrame()
            
        df = pd.DataFrame(all_data)
        df.sort_index(inplace=True)
        return df

    def _parse_intraday_data(self, events: List[Any], ticker: str) -> pd.Series:
        times = []
        values = []
        
        for ev in events:
            for msg in ev:
                bar_data = msg.getElement("barData")
                # IntradayBarResponse has 'barData' -> 'barTickData' array
                # Note: This heavily depends on the exact request type.
                # Standard IntradayBarRequest returns barData element.
                if msg.asElement().hasElement("barData"):
                    bar_data = msg.getElement("barData")
                    bar_tick_data = bar_data.getElement("barTickData")
                    for i in range(bar_tick_data.numValues()):
                        bar = bar_tick_data.getValue(i)
                        t = bar.getElementAsDatetime("time")
                        close = bar.getElementAsFloat("close")
                        times.append(t)
                        values.append(close)
        
        if not times:
            return pd.Series(dtype=float)
            
        return pd.Series(values, index=pd.to_datetime(times), name=ticker)

def string_host(url: str) -> str:
    if "//" in url:
        return url.split("//")[1].split(":")[0]
    return url
