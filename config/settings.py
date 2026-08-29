"""
DataPilot :: Central configuration.

All configuration comes from environment variables (loaded from a local
.env file via python-dotenv for dev convenience). No secrets live in code.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _int(name: str, default: int) -> int:
    val = os.getenv(name)
    return int(val) if val not in (None, "") else default


@dataclass(frozen=True)
class DBConfig:
    host: str = os.getenv("DB_HOST", "localhost")
    port: int = _int("DB_PORT", 5432)
    name: str = os.getenv("DB_NAME", "datapilot")

    app_user: str = os.getenv("DB_APP_USER", "datapilot_app")
    app_password: str = os.getenv("DB_APP_PASSWORD", "")

    readonly_user: str = os.getenv("DB_READONLY_USER", "datapilot_readonly")
    readonly_password: str = os.getenv("DB_READONLY_PASSWORD", "")

    statement_timeout_ms: int = _int("DB_STATEMENT_TIMEOUT_MS", 10_000)
    max_rows_returned: int = _int("DB_MAX_ROWS_RETURNED", 5_000)
    default_query_limit: int = _int("DB_DEFAULT_QUERY_LIMIT", 1_000)
    # "prefer" works for both a local/Docker Postgres with no SSL configured
    # (falls back to plaintext) AND hosted providers that require it (Neon,
    # Supabase, RDS, etc. all negotiate SSL under "prefer") — but hosted
    # providers are safest with "require" set explicitly so a
    # misconfigured network path can't silently downgrade to plaintext.
    sslmode: str = os.getenv("DB_SSLMODE", "prefer")

    def dsn(self, readonly: bool = True) -> str:
        user = self.readonly_user if readonly else self.app_user
        pwd = self.readonly_password if readonly else self.app_password
        # Usernames/passwords must be percent-encoded before being embedded
        # in a connection URL — an unescaped reserved character (most
        # commonly '@', but also ':', '/', '%', '?', '#') otherwise gets
        # misparsed as a URL delimiter (e.g. splitting the host at the
        # wrong '@'), producing a confusing "could not translate host
        # name" error that looks like a DNS problem but is actually this.
        user_enc = quote_plus(user)
        pwd_enc = quote_plus(pwd)
        return f"postgresql+psycopg2://{user_enc}:{pwd_enc}@{self.host}:{self.port}/{self.name}?sslmode={self.sslmode}"


@dataclass(frozen=True)
class LLMConfig:
    provider: str = os.getenv("LLM_PROVIDER", "anthropic")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    max_tokens: int = _int("LLM_MAX_TOKENS", 1500)
    temperature: float = float(os.getenv("LLM_TEMPERATURE", "0"))


LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
SQL_MAX_RETRIES = _int("SQL_MAX_RETRIES", 2)

DB = DBConfig()
LLM = LLMConfig()

# Where the extracted schema/metadata JSON (built in Phase 1, consumed in
# Phase 2's metadata-retrieval step) is cached on disk.
METADATA_PATH = PROJECT_ROOT / "data" / "processed" / "schema_metadata.json"
DATA_QUALITY_REPORT_PATH = PROJECT_ROOT / "data" / "processed" / "data_quality_report.json"
