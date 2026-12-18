"""Application settings and environment configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_ROOT / ".env"

PROVIDER_KEY_MAP = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
}


def _load_dotenv_if_present(path: Path = ENV_FILE) -> None:
    """Populate os.environ from backend/.env without overwriting existing vars."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _parse_origins(raw: str) -> list[str]:
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: list[str] = field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    live_csv: str = ""
    llm_provider: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    def resolve_llm(self) -> tuple[bool, str]:
        """Return (llm_configured, provider_name) without leaking secrets."""
        key_lookup = {
            "gemini": self.gemini_api_key,
            "groq": self.groq_api_key,
            "anthropic": self.anthropic_api_key,
            "openai": self.openai_api_key,
        }
        requested = self.llm_provider.strip().lower()
        if requested in key_lookup:
            if key_lookup[requested]:
                return True, requested
            return False, "deterministic_fallback"

        for provider in ("gemini", "groq", "anthropic", "openai"):
            if key_lookup[provider]:
                return True, provider
        return False, "deterministic_fallback"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    _load_dotenv_if_present()
    port_raw = os.getenv("CYBERSENTINEL_PORT", "8000").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 8000

    return Settings(
        host=os.getenv("CYBERSENTINEL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=port,
        cors_origins=_parse_origins(
            os.getenv(
                "CYBERSENTINEL_CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173",
            )
        ),
        live_csv=os.getenv("CYBERSENTINEL_LIVE_CSV", "").strip(),
        llm_provider=os.getenv("CYBERSENTINEL_LLM_PROVIDER", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
    )
