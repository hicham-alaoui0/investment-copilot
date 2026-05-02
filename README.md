# Investment Copilot

A production-grade investment research and portfolio management platform built with Streamlit, LangChain, and local LLMs.

## Features

- **Market Data** — Historical prices and intraday bars/ticks via Bloomberg and FactSet
- **AI Agent** — LangChain ReAct agent with 20+ tools for conversational analysis and automation
- **Stock Picker** — Multi-factor scoring (value, quality, momentum, volatility) with portfolio optimization
- **Paper Trading** — Interactive Brokers integration with an admin approval workflow before execution
- **Realtime Watchlist** — Live Bloomberg streaming for selected instruments
- **Reports** — Daily market briefs and PDF report generation
- **Security** — JWT sessions, role-based access control (Admin / Trader / Analyst), audit logging

## Setup

### 1. Install

```bash
conda create -n trading python=3.11
conda activate trading
pip install -e ".[dev]"
```

### 2. Configure

```bash
cp .env.example .env
```

Edit `.env` and fill in your values. At minimum set `SECRET_KEY` for production:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### 3. Start the Local LLM (Ollama)

```bash
# Install from https://ollama.com, then:
ollama pull qwen2.5:7b-instruct
ollama serve
```

### 4. Run

```bash
streamlit run app/Home.py
```

## IB Gateway Paper Trading Setup

1. Download & install [IB Gateway](https://www.interactivebrokers.com/en/trading/ibgateway-stable.php)
2. Log in with your **Paper Trading** credentials
3. Enable the API: **Configure → Settings → API → Settings → Enable ActiveX and Socket Clients**
4. Uncheck **Read-Only API** to allow order submission

| Platform | Mode | Port |
|---|---|---|
| IB Gateway | Paper | **4002** |
| IB Gateway | Live | 4001 |
| TWS | Paper | 7497 |
| TWS | Live | 7496 |

Update `.env`:
```ini
IBKR_PORT=4002
IBKR_CLIENT_ID=7
```

Verify connectivity:
```bash
python scripts/ibkr_smoke_test.py
```

**Troubleshooting**
- **Connection Refused** — IB Gateway must be running and logged in; check port matches
- **Client ID Conflict** — change `IBKR_CLIENT_ID` to a unique number (e.g., 8)
- **Order Rejected** — uncheck Read-Only API in Gateway settings

## Running Tests

```bash
pytest
```

## Project Structure

See [CLAUDE.md](CLAUDE.md) for a full architecture overview.

## License

[MIT](LICENSE)
