# Investment Copilot — Codebase Guide

## What it does
A Streamlit investment research platform with Bloomberg/FactSet data, a LangChain AI agent, multi-factor stock scoring, and Interactive Brokers paper trading.

## Project layout

```
app/                  Streamlit UI (Home.py + pages/ 00–99)
src/invcopilot/
  agent/              LangChain ReAct agent + tool implementations
  alpha/              Factor scoring, portfolio optimization (cvxpy)
  bloomberg/          Bloomberg BLP API wrappers
  brokers/ibkr/       Interactive Brokers (ib_insync)
  data/               Price fetch, universe loading, quality checks
  decision/           Stock ranking & scoring
  execution/          Alpha → IBKR order drafts
  providers/          Abstract data provider + Bloomberg/FactSet impls
  reports/            PDF report generation (ReportLab)
  security/           JWT tokens, RBAC, audit logging
  storage/            DuckDB cache schema and queries
  viz/                Altair charting helpers
  config.py           Pydantic settings (reads .env)
  logging.py          structlog setup
scripts/              Smoke tests and debug utilities
tests/                pytest unit tests
```

## Key data flows

**Prices**: `data/prices.py` → `storage/duckdb_cache.py` (read-through) → `providers/router.py` → Bloomberg or FactSet

**Agent**: `app/pages/8_Agent_Chat.py` → `agent/langchain_runtime.py` (LangGraph ReAct) → tools in `agent/tools_*.py`

**Stock Picker**: `alpha/features.py` → `alpha/scoring.py` → `alpha/optimizer.py` → `execution/alpha_to_drafts.py` → IBKR

**Auth**: Login page → `security/auth.py` → JWT signed by `security/context.py` → `security/rbac.py` per page

## Running locally

```bash
# Install
conda create -n trading python=3.11 && conda activate trading
pip install -e ".[dev]"

# Configure
cp .env.example .env   # fill in your values

# Start Ollama LLM
ollama pull qwen2.5:7b-instruct && ollama serve

# Run
streamlit run app/Home.py
```

## Running tests

```bash
pytest
```

## Environment variables
See `.env.example` for all options. Required in production: `SECRET_KEY`.

## External dependencies
- **Bloomberg Terminal** must be running locally (port 8194) for Bloomberg features
- **IB Gateway** in Paper mode on port 4002 for paper trading
- **Ollama** on port 11434 for the AI agent

## DuckDB schema
`prices.duckdb` holds: `prices`, `refdata`, `universes`, `order_drafts`, `order_executions`, `dataset_registry`, `ticker_map`. Schema managed in `storage/duckdb_cache.py`.

## Agent tools
All LangChain tools are in `agent/tools_*.py`. Adding a new tool: implement the function, decorate with `@tool`, register in `agent/langchain_runtime.py`.
