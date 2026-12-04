from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env", ".env"), env_prefix="VISWISE_", extra="ignore")

    env: str = "development"
    database_url: str = f"sqlite:///{ROOT / 'data' / 'viswise.db'}"
    data_dir: Path = ROOT / "data"
    secret_key: str = ""
    session_days: int = 14
    cookie_secure: bool = False
    embedded_worker: bool = True
    worker_concurrency: int = 6
    nebius_api_key: str = ""
    nebius_base_url: str = "https://api.tokenfactory.nebius.com/v1/"
    request_timeout_s: float = 90.0
    allow_private_endpoints: bool = True  # lets owners connect self-hosted models (Ollama, vLLM) on a local or private network
    max_suite_scenes: int = 200
    frontend_dist: Path = ROOT / "frontend" / "dist"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    public_base_url: str = "http://localhost:8000"
    demo_seed: bool = True
    demo_live: bool = False
    demo_live_models: int = 3

    def ensure(self) -> "Settings":
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "blobs").mkdir(parents=True, exist_ok=True)
        if not self.secret_key:
            key_file = self.data_dir / ".secret_key"
            if key_file.exists():
                self.secret_key = key_file.read_text().strip()
            else:
                self.secret_key = secrets.token_urlsafe(48)
                key_file.write_text(self.secret_key)
                key_file.chmod(0o600)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings().ensure()
