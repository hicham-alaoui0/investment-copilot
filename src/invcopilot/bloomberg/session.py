"""Bloomberg API Session Manager."""
from typing import Optional, List, Any, Tuple
from invcopilot.logging import get_logger
from invcopilot.utils.errors import ProviderError

logger = get_logger(__name__)

# Safe Import of blpapi
try:
    import blpapi
    _SDK_AVAILABLE = True
except ImportError:
    import sys
    from unittest.mock import MagicMock
    blpapi = MagicMock()
    # Mock constants to prevent AttributeErrors if code tries to access them
    blpapi.Event.PARTIAL_RESPONSE = "PARTIAL_RESPONSE"
    blpapi.Event.RESPONSE = "RESPONSE"
    blpapi.Event.SESSION_STATUS = "SESSION_STATUS"
    blpapi.Event.SERVICE_STATUS = "SERVICE_STATUS"
    _SDK_AVAILABLE = False


class BlpSessionManager:
    """
    Manages a single Bloomberg Session sharing multiple services.
    """

    def __init__(self, host: str = "localhost", port: int = 8194):
        self.host = host
        self.port = port
        self.session: Optional[Any] = None
        self._open_services: set[str] = set()

    def start(self) -> Tuple[bool, Optional[ProviderError]]:
        """
        Start the session. 
        Does NOT open services automatically (use open_service).
        """
        if not _SDK_AVAILABLE:
            return False, ProviderError(
                provider="BLOOMBERG_SESSION",
                operation="start",
                message="Bloomberg SDK missing",
                details="The 'blpapi' package is not installed."
            )

        if self.session:
            return True, None

        try:
            options = blpapi.SessionOptions()
            options.setServerHost(self.host)
            options.setServerPort(self.port)
            
            logger.info("Starting Bloomberg Session", host=self.host, port=self.port)
            self.session = blpapi.Session(options)
            
            if not self.session.start():
                self.session = None
                return False, ProviderError(
                    provider="BLOOMBERG_SESSION",
                    operation="start",
                    message="Session start failed",
                    details="blpapi.Session.start() returned False"
                )
                
            return True, None
            
        except Exception as e:
            logger.error("Error starting BLP session", error=str(e))
            self.session = None
            return False, ProviderError(
                provider="BLOOMBERG_SESSION",
                operation="start",
                message="Session exception",
                details=str(e)
            )

    def stop(self):
        """Stop session and clear state."""
        if self.session:
            try:
                self.session.stop()
            except Exception as e:
                logger.warning("Error stopping session", error=str(e))
            finally:
                self.session = None
                self._open_services.clear()

    def open_service(self, service_name: str) -> Tuple[bool, Optional[ProviderError]]:
        """
        Open a service if not already open.
        Example: //blp/refdata
        """
        if not self.session:
            # Try auto-start?
            ok, err = self.start()
            if not ok:
                return False, err

        if service_name in self._open_services:
            return True, None

        try:
            logger.info("Opening Bloomberg Service", service=service_name)
            if not self.session.openService(service_name):
                return False, ProviderError(
                    provider="BLOOMBERG_SESSION",
                    operation="open_service",
                    message="Failed to open service",
                    details=f"Service: {service_name}"
                )
            
            self._open_services.add(service_name)
            return True, None
            
        except Exception as e:
            return False, ProviderError(
                    provider="BLOOMBERG_SESSION",
                    operation="open_service",
                    message="Open service exception",
                    details=f"Service: {service_name} | Error: {str(e)}"
                )

    def get_service(self, service_name: str) -> Optional[Any]:
        """Get the service object. Must call open_service first."""
        if not self.session:
            return None
        if service_name not in self._open_services:
            return None
            
        try:
            return self.session.getService(service_name)
        except Exception:
            return None

    def send_request(self, request: Any) -> Tuple[List[Any], Optional[ProviderError]]:
        """
        Send request and collect all response events.
        Blocking call.
        """
        if not self.session:
             return [], ProviderError(provider="BLOOMBERG_SESSION", operation="send_request", message="Session not active")

        try:
            self.session.sendRequest(request)
            results = []
            
            while True:
                ev = self.session.nextEvent()
                try:
                    ev_type = ev.eventType()
                except Exception:
                     # If mock or error
                     break
                     
                # Catch partial and full responses
                if ev_type in [blpapi.Event.PARTIAL_RESPONSE, blpapi.Event.RESPONSE]:
                    results.append(ev)
                
                if ev_type == blpapi.Event.RESPONSE:
                    break
                
                # Check for session/service status errors? 
                # For simplicity, we just loop until RESPONSE or timeout loop break needed (not implemented here)
                
            return results, None
            
        except Exception as e:
             return [], ProviderError(
                provider="BLOOMBERG_SESSION",
                operation="send_request",
                message="Request exception",
                details=str(e)
            )
