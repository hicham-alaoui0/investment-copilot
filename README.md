# Investment Copilot

> AI-powered investment research platform combining Bloomberg/FactSet market data, a conversational LangChain agent, multi-factor stock scoring, and Interactive Brokers paper trading — all in a single Streamlit app.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.30+-FF4B4B?logo=streamlit&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-0.3+-1C3C3C?logo=langchain&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![CI](https://github.com/hicham-alaoui0/investment-copilot/actions/workflows/ci.yml/badge.svg)

---

## What it does

Investment Copilot is a research-grade tool for quantitative analysts and portfolio managers. It connects to professional data sources (Bloomberg Terminal, FactSet), runs a local AI agent that can answer questions and automate workflows, and executes paper trades through Interactive Brokers — all from a browser-based UI.

| Module | Description |
|---|---|
| **AI Agent** | LangChain ReAct agent with 20+ tools — ask questions in plain English, get ranked stock lists, live prices, factor scores |
| **Stock Picker** | Multi-factor scoring (value, quality, momentum, low-vol) with cvxpy portfolio optimization |
| **Market Data** | Historical prices, intraday bars/ticks, live streaming via Bloomberg BLP API |
| **Paper Trading** | Draft → Admin Approve → Submit workflow wired to IB Gateway (paper mode) |
| **Reports** | Daily market briefs and PDF portfolio reports (ReportLab) |
| **Security** | JWT sessions, role-based access control (Admin / Trader / Analyst), full audit log |

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                  Streamlit UI (14 pages)             │
└────────────┬──────────────────────────┬─────────────┘
             │                          │
    ┌────────▼────────┐        ┌────────▼────────┐
    │  LangChain Agent│        │  Alpha Engine   │
    │  (ReAct + Tools)│        │  Factor Scoring │
    └────────┬────────┘        └────────┬────────┘
             │                          │
    ┌────────▼──────────────────────────▼────────┐
    │              Provider Router               │
    │     Bloomberg (primary) → FactSet (fallback)│
    └────────────────────┬───────────────────────┘
                         │
              ┌──────────▼──────────┐
              │   DuckDB Cache      │
              │   (prices.duckdb)   │
              └─────────────────────┘

    Paper Trading:
    Alpha → Order Drafts → Admin Approval → IB Gateway
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| UI | [Streamlit](https://streamlit.io) |
| AI / Agent | [LangChain](https://langchain.com) + [LangGraph](https://langchain-ai.github.io/langgraph/) + [Ollama](https://ollama.com) |
| Market Data | Bloomberg BLP API, FactSet |
| Broker | [Interactive Brokers](https://www.interactivebrokers.com) via [ib_insync](https://github.com/erdewit/ib_insync) |
| Local Storage | [DuckDB](https://duckdb.org) |
| Data Processing | [Polars](https://pola.rs), [Pandas](https://pandas.pydata.org) |
| Optimization | [cvxpy](https://www.cvxpy.org) |
| Reports | [ReportLab](https://www.reportlab.com) |
| Security | JWT, RBAC, structlog audit trail |

---

## Prerequisites

| Requirement | Notes |
|---|---|
| Python 3.11+ | |
| Bloomberg Terminal | Running locally with BLP API enabled (port 8194) |
| Ollama | Local LLM runtime — [ollama.com](https://ollama.com) |
| IB Gateway (optional) | Paper trading only — port 4002 |
| FactSet (optional) | Upload CSV/Parquet files or configure API credentials |

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/hicham-alaoui0/investment-copilot.git
cd investment-copilot

conda create -n trading python=3.11
conda activate trading
pip install -e ".[dev]"
```

### 2. Configure

```bash
cp .env.example .env
```

Edit `.env` and set your values. For production, generate a secure `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### 3. Start the Local LLM

```bash
ollama pull qwen2.5:7b-instruct
ollama serve
```

### 4. Run

```bash
streamlit run app/Home.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

---

## Paper Trading Setup (IB Gateway)

1. Download and install [IB Gateway](https://www.interactivebrokers.com/en/trading/ibgateway-stable.php)
2. Log in with your **Paper Trading** credentials
3. Enable the API: **Configure → Settings → API → Settings → Enable ActiveX and Socket Clients**
4. Uncheck **Read-Only API** to allow order submission

| Platform | Mode | Port |
|---|---|---|
| IB Gateway | Paper | **4002** |
| IB Gateway | Live | 4001 |
| TWS | Paper | 7497 |
| TWS | Live | 7496 |

Set in `.env`:
```ini
IBKR_PORT=4002
IBKR_CLIENT_ID=7
```

Verify:
```bash
python scripts/ibkr_smoke_test.py
```

**Troubleshooting**
- **Connection Refused** — IB Gateway must be running and logged in; check port matches `.env`
- **Client ID Conflict** — change `IBKR_CLIENT_ID` to a unique number (e.g., 8 or 9)
- **Order Rejected** — uncheck Read-Only API in Gateway settings

---

## Project Structure

```
investment-copilot/
├── app/                    Streamlit pages (Home + 14 sub-pages)
├── src/invcopilot/
│   ├── agent/              LangChain ReAct agent + tool implementations
│   ├── alpha/              Factor scoring and portfolio optimization
│   ├── bloomberg/          Bloomberg BLP API wrappers
│   ├── brokers/ibkr/       Interactive Brokers client
│   ├── data/               Price fetch, universe loading, quality checks
│   ├── execution/          Alpha → IBKR order draft conversion
│   ├── providers/          Abstract data provider + Bloomberg/FactSet
│   ├── reports/            PDF and daily brief generation
│   ├── security/           JWT, RBAC, audit logging
│   ├── storage/            DuckDB schema and queries
│   └── config.py           Pydantic settings (reads .env)
├── scripts/                Smoke tests and debug utilities
├── tests/                  pytest unit tests
├── .env.example            Environment variable template
└── CLAUDE.md               Architecture guide for AI assistants
```

---

## Development

```bash
# Run tests
pytest

# Lint
ruff check src/ tests/

# Type check
mypy src/invcopilot
```

CI runs automatically on every push and pull request via GitHub Actions.

---

## Configuration Reference

See [`.env.example`](.env.example) for all available options with inline documentation.

Key variables:

| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `development` | `development` or `production` |
| `SECRET_KEY` | — | **Required in production** — JWT signing key |
| `DEFAULT_PROVIDER` | `BLOOMBERG` | `BLOOMBERG` or `FACTSET` |
| `OLLAMA_MODEL` | `qwen2.5:7b-instruct` | Any model available in your Ollama instance |
| `IBKR_MODE` | `paper` | `paper` or `live` |
| `SMTP_MOCK_MODE` | `True` | Set to `False` to send real emails |

---

## License

[MIT](LICENSE) — © 2025 Hicham Alaoui
