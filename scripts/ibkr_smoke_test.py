"""
Smoke test for IBKR Connectivity.
Run from project root: python scripts/ibkr_smoke_test.py
"""
import sys
import os
from pathlib import Path

# Ensure src is in path
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root / "src"))

from invcopilot.brokers.ibkr.client import IBClient
from invcopilot.config import settings

def main():
    print("=== IBKR Connection Smoke Test ===")
    print(f"Config: Host={settings.IBKR_HOST}, Port={settings.IBKR_PORT}, ClientID={settings.IBKR_CLIENT_ID}")
    
    client = IBClient()
    
    # 1. Ping
    print("\n[1/3] Pinging IB Gateway...")
    res = client.ping()
    if not res.ok:
        print(f"❌ Ping Failed: {res.error}")
        sys.exit(1)
    
    print(f"✅ Ping Success! Server Time: {res.meta.get('server_time')}")
    
    # 2. Account Summary
    print("\n[2/3] Fetching Account Summary...")
    res = client.get_account_summary()
    if not res.ok:
        print(f"❌ Summary Failed: {res.error}")
        sys.exit(1)
        
    df = res.data
    if df.empty:
        print("⚠️ Summary Empty (Normal if no data available but connected)")
    else:
        print(f"✅ Summary Row Count: {len(df)}")
        print(df.head(3))
        
    # 3. Connection Status
    print("\n[3/3] Client Status Check...")
    if client.connected: # Note: ping disconnects, so this might be false unless we re-connect or keep alive.
        # IBClient ping() explicitly disconnects.
        # So we expect it to be disconnected unless we hold it.
        # But this test is fine.
        print("ℹ️ Client is connected.")
    else:
        print("ℹ️ Client is disconnected (Expected after ping/one-off calls).")

    print("\n✅ IBKR Smoke Test Passed!")
    sys.exit(0)

if __name__ == "__main__":
    main()
