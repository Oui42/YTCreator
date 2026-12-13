"""Application settings, read from environment variables (prefix YTC_) and backend/.env."""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Packaged program (PyInstaller): bundled files live in sys._MEIPASS, laid out like backend/.
FROZEN = bool(getattr(sys, "frozen", False))
BACKEND_DIR = Path(getattr(sys, "_MEIPASS", "")) if FROZEN else Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "YTCreator"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="YTC_", env_file=BACKEND_DIR / ".env", extra="ignore")

    data_dir: Path = Field(default_factory=_default_data_dir)
    host: str = "127.0.0.1"
    port: int = 8765
    ollama_url: str = "http://127.0.0.1:11434"
    youtube_api_key: str | None = None  # optional; can also be set in Settings → YouTube API
    desktop_mode: bool = False  # set by the desktop shell (app.desktop)
    frontend_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def resolved_data_dir(self) -> Path:
        path = self.data_dir
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def db_url(self) -> str:
        return f"sqlite:///{(self.resolved_data_dir / 'ytcreator.db').as_posix()}"

    @property
    def frontend_dist(self) -> Path:
        return BACKEND_DIR / "frontend_dist" if FROZEN else REPO_DIR / "frontend" / "dist"


@lru_cache
def get_settings() -> Settings:
    return Settings()
