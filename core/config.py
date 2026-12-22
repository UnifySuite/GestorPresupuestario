"""
Application configuration settings.
"""
import os
import secrets
import sys
from pathlib import Path


def get_base_dir() -> Path:
    """Return the application directory, taking PyInstaller bundles into account."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


_APP_DIR = get_base_dir()
_DEFAULT_DATA_DIR = _APP_DIR / "data"
_DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
_DEFAULT_DB_PATH = _DEFAULT_DATA_DIR / "budget.db"
_DEFAULT_SESSION_PATH = _DEFAULT_DATA_DIR / "session.json"
_DEFAULT_THEME_PATH = _DEFAULT_DATA_DIR / "theme.json"
_DEFAULT_KEY_PATH = _DEFAULT_DATA_DIR / ".fernet.key"


class Settings:
    """Global application settings."""

    # Branding (centralized display name)
    APP_DISPLAY_NAME: str = "Gestor Presupuestario"

    # Paths
    APP_DIR: Path = _APP_DIR
    DATA_DIR: Path = _DEFAULT_DATA_DIR
    DB_PATH: Path = _DEFAULT_DB_PATH
    SESSION_FILE: Path = _DEFAULT_SESSION_PATH
    THEME_FILE: Path = _DEFAULT_THEME_PATH
    KEY_FILE: Path = _DEFAULT_KEY_PATH

    # Product limits
    MAX_EMAIL_ACCOUNTS: int = 10
    MAX_CATEGORIES_PER_TRANSACTION: int = 3

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{_DEFAULT_DB_PATH.as_posix()}"
    )

    # JWT Auth (retained for local session token helpers)
    SECRET_KEY: str = os.getenv("SECRET_KEY", secrets.token_urlsafe(32))
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 30  # 30 days


settings = Settings()
