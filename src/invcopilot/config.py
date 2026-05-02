"""Application configuration."""
from enum import Enum
from pydantic_settings import BaseSettings, SettingsConfigDict

class AppEnv(str, Enum):
    DEVELOPMENT = "development"
    PRODUCTION = "production"

class ProviderType(str, Enum):
    BLOOMBERG = "BLOOMBERG"
    FACTSET = "FACTSET"

class Settings(BaseSettings):
    """Global application settings."""
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_ENV: AppEnv = AppEnv.DEVELOPMENT
    LOG_LEVEL: str = "INFO"
    
    DEFAULT_PROVIDER: ProviderType = ProviderType.BLOOMBERG

    # Bloomberg
    BLOOMBERG_API_KEY: str | None = None
    BLOOMBERG_API_URL: str | None = None

    # FactSet
    FACTSET_USERNAME: str | None = None
    FACTSET_API_KEY: str | None = None
    FACTSET_UPLOAD_DIR: str = "data/factset_uploads/"
    FACTSET_ALLOWED_EXTENSIONS: list[str] = ["csv", "xlsx", "parquet"]
    FACTSET_MODE: str = "upload" # allowed: "upload", "api", "off"

    # Ollama / Agent
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:7b-instruct"
    OLLAMA_TEMPERATURE: float = 0.0
    AGENT_MAX_TOOL_CALLS: int = 6
    AGENT_TOOL_GATE: bool = True
    EXPLAIN_MAX_TICKERS: int = 20

    # Email / Reporting
    SMTP_SERVER: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_MOCK_MODE: bool = True # If True, logs email instead of sending

    # IBKR
    IBKR_MODE: str = "paper"
    IBKR_HOST: str = "127.0.0.1"
    IBKR_PORT: int = 4002 # Gateway Paper default
    IBKR_CLIENT_ID: int = 7
    IBKR_CAPTURE_INTERVAL_SEC: int = 60
    IBKR_CAPTURE_ENABLED: bool = False

settings = Settings()
