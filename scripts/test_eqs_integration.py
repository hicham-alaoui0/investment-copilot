import sys
import os
import unittest
from unittest.mock import MagicMock, patch
import pandas as pd
import json
import duckdb

# Add src to path
sys.path.append(os.path.join(os.getcwd(), "src"))

from invcopilot.data.bloomberg_eqs import bb_eqs_screen
from invcopilot.agent.tools_bloomberg_langchain import alpha_eqs_screen
from invcopilot.storage.duckdb_cache import DB_PATH, PriceCache

class TestEQSIntegration(unittest.TestCase):
    
    def setUp(self):
        # Ensure Schema
        PriceCache(DB_PATH) 
        
        # Clean cached entry if exists
        self.screen_name = "TEST_SCREEN_V123"
        conn = duckdb.connect(DB_PATH)
        try:
             conn.execute("DELETE FROM bb_eqs_cache WHERE screen_name = ?", [self.screen_name])
        except:
             pass
        conn.close()

    @patch("invcopilot.data.bloomberg_eqs.BlpSessionManager")
    def test_eqs_flow(self, MockSessionManager):
        # Setup Mock
        mock_instance = MockSessionManager.return_value
        mock_instance.start.return_value = (True, None)
        mock_instance.open_service.return_value = (True, None)
        
        mock_service = MagicMock()
        mock_instance.get_service.return_value = mock_service
        
        mock_request = MagicMock()
        mock_service.createRequest.return_value = mock_request
        
        # Mock Response Events
        # We need to simulate the structure _parse_beqs_response expects
        # List[Event] -> Event -> Message -> securityData -> ...
        
        mock_event = MagicMock()
        mock_msg = MagicMock()
        mock_event.__iter__.return_value = [mock_msg]
        
        mock_msg.hasElement.side_effect = lambda x: x == "securityData"
        
        mock_sec_data = MagicMock()
        mock_msg.getElement.return_value = mock_sec_data # securityData array
        
        mock_sec_data.numValues.return_value = 2
        
        # Row 1
        sec1 = MagicMock()
        sec1.getElementAsString.return_value = "AAPL US Equity" # for security/ticker
        field_data1 = MagicMock()
        sec1.getElement.side_effect = lambda x: field_data1 if x == "fieldData" else None
        
        field_data1.numElements.return_value = 2
        fd1_e1 = MagicMock()
        fd1_e1.name.return_value = "Px Last"
        fd1_e1.getValue.return_value = 150.0
        
        fd1_e2 = MagicMock()
        fd1_e2.name.return_value = "Name"
        fd1_e2.getValue.return_value = "Apple Inc"
        
        field_data1.getElement.side_effect = [fd1_e1, fd1_e2]

        # Row 2
        sec2 = MagicMock()
        sec2.getElementAsString.return_value = "MSFT US Equity"
        field_data2 = MagicMock()
        sec2.getElement.side_effect = lambda x: field_data2 if x == "fieldData" else None
        
        field_data2.numElements.return_value = 2
        fd2_e1 = MagicMock()
        fd2_e1.name.return_value = "Px Last"
        fd2_e1.getValue.return_value = 300.0
        
        fd2_e2 = MagicMock()
        fd2_e2.name.return_value = "Name"
        fd2_e2.getValue.return_value = "Microsoft Corp"
        
        field_data2.getElement.side_effect = [fd2_e1, fd2_e2]

        mock_sec_data.getValue.side_effect = [sec1, sec2]
        
        mock_instance.send_request.return_value = ([mock_event], None)
        
        # 1. Run bb_eqs_screen (Cache Miss)
        print(">>> Testing Fetch (Cache Miss)...")
        res = bb_eqs_screen(self.screen_name)
        
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["universe"]), 2)
        self.assertIn("AAPL US Equity", res["universe"])
        
        # Verify Normalization
        # Px Last -> px_last
        self.assertIn("px_last", res["columns_normalized"])
        
        # 2. Verify Cache Created
        print(">>> Verifying DB Cache...")
        conn = duckdb.connect(DB_PATH)
        row = conn.execute("SELECT * FROM bb_eqs_cache WHERE screen_name = ?", [self.screen_name]).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        
        # 3. Test Tool (Cache Hit)
        print(">>> Testing Tool (Cache Hit)...")
        # Reset mock to ensure it's NOT called again
        mock_instance.start.reset_mock()
        
        res_tool = alpha_eqs_screen.invoke({"screen_name": self.screen_name})
        
        self.assertTrue(res_tool["ok"])
        self.assertEqual(res_tool["row_count"], 2)
        
        # Verify Session was NOT started (Cache Hit)
        mock_instance.start.assert_not_called()
        
        print(">>> Verification Passed!")

if __name__ == "__main__":
    unittest.main()
