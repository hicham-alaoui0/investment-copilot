"""Bloomberg Realtime Streaming Service."""
import time
import threading
import pandas as pd
from typing import Optional, List, Any, Dict, Set
from datetime import datetime

from invcopilot.logging import get_logger
from invcopilot.providers.base import ProviderError
from invcopilot.bloomberg.session import BlpSessionManager, _SDK_AVAILABLE

# Import blpapi safely
try:
    import blpapi
except ImportError:
    from unittest.mock import MagicMock
    blpapi = MagicMock()

logger = get_logger(__name__)

class RealtimeStreamer:
    """
    Background streamer for Bloomberg Market Data.
    Uses a dedicated session to avoid blocking other requests.
    """
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(RealtimeStreamer, cls).__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
            
        self._manager = BlpSessionManager() # Dedicated session
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._subscriptions: Dict[str, List[str]] = {} # Ticker -> Fields
        self._cache: Dict[str, Dict[str, Any]] = {}   # Ticker -> {Field: Val, Timestamp: ...}
        self._data_lock = threading.Lock()
        
        self._initialized = True

    def start_stream(self, ticker_fields_map: Dict[str, List[str]]) -> Optional[ProviderError]:
        """
        Start streaming for the given tickers and fields.
        Overwrites existing subscriptions.
        """
        if not _SDK_AVAILABLE:
            return ProviderError("REALTIME", "start", "SDK Missing")

        # Update config
        with self._data_lock:
            self._subscriptions = ticker_fields_map
            # Initialize cache
            for t in self._subscriptions:
                if t not in self._cache:
                    self._cache[t] = {}

        if self._running:
            # If already running, we might need to Resubscribe.
            # For simplicity in this MVP, we restart the session or update list.
            # Updating list dynamically is better.
            self._update_subscriptions()
            return None

        # Start Session
        ok, err = self._manager.start()
        if not ok:
            return err
            
        if not self._manager.open_service("//blp/mktdata")[0]:
             return ProviderError("REALTIME", "start", "Could not open //blp/mktdata")

        # Start Thread
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        
        # Subscribe
        self._update_subscriptions()
        
        return None

    def stop_stream(self):
        """Stop streaming thread and session."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        
        self._manager.stop()

    def get_snapshot(self) -> pd.DataFrame:
        """Get processed snapshot of current values."""
        with self._data_lock:
            # Deep copy or construct list
            data = []
            for ticker, values in self._cache.items():
                row = {"ticker": ticker, **values}
                data.append(row)
        
        if not data:
            return pd.DataFrame()
        return pd.DataFrame(data).set_index("ticker")

    def _update_subscriptions(self):
        """Send SubscriptionList to session."""
        if not self._manager.session:
            return

        subs = blpapi.SubscriptionList()
        with self._data_lock:
            for ticker, fields in self._subscriptions.items():
                # correlation ID could be ticker name for easy lookup
                correlation_id = blpapi.CorrelationId(ticker)
                subs.add(ticker, fields, correlationId=correlation_id)
        
        try:
            self._manager.session.subscribe(subs)
            logger.info("Subscribed to Market Data", count=len(self._subscriptions))
        except Exception as e:
            logger.error("Subscription failed", error=str(e))

    def _run_loop(self):
        """Main Event Loop."""
        logger.info("Realtime Streamer Thread Started")
        
        session = self._manager.session
        if not session:
            self._running = False
            return

        while self._running:
            try:
                # 1000ms timeout to allow checking self._running
                event = session.nextEvent(500)
                
                if event.eventType() == blpapi.Event.SUBSCRIPTION_DATA:
                    self._process_data_event(event)
                elif event.eventType() == blpapi.Event.SESSION_STATUS:
                    # Log status
                    pass
            except Exception as e:
                logger.error("Stream Loop Error", error=str(e))
                time.sleep(1)

        logger.info("Realtime Streamer Thread Stopped")

    def _process_data_event(self, event):
        """Parse Subscription Data."""
        for msg in event:
            try:
                ticker = msg.correlationIds()[0].value()
                
                updates = {}
                # Iterate all fields in message
                # Note: blpapi Message is not dict-like, need iteration or getElement
                # We can iterate elements
                num_elements = msg.asElement().numElements()
                for i in range(num_elements):
                    el = msg.asElement().getElement(i)
                    name = str(el.name())

                    # Skip problematic fields that cause SDK warnings
                    if name == "LAST_UPDATE_ALL_SESSIONS_RT":
                        continue
                    
                    # exclude standard wrapper fields if any, generally flat
                    try:
                        # Attempt float, then string
                        val = None
                        if el.isNull():
                            continue
                        
                        try:
                            val = el.getValueAsFloat()
                        except:
                            val = el.getValueAsString()
                        
                        updates[name] = val
                    except:
                        pass
                
                if updates:
                    updates["_last_update"] = datetime.now()
                    with self._data_lock:
                        if ticker in self._cache:
                            self._cache[ticker].update(updates)
                        else:
                            self._cache[ticker] = updates

            except Exception as e:
                # Correlation ID might be missing or wrong type
                pass
