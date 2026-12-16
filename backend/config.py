"""Paths and environment configuration."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR") or BACKEND / "data")
DB_PATH = DATA_DIR / "placement.db"
UPLOAD_DIR = DATA_DIR / "uploads"
MODELS_DIR = ROOT / "models"
ML_DIR = ROOT / "ml"
SEED_DIR = BACKEND / "seed"

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL") or "admin@placement.local"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or "Admin@12345"
PORT = int(os.getenv("PORT") or 5001)
MAX_UPLOAD_MB = 5


def secret_key() -> str:
    """JWT secret: from .env, else generated once and kept in the (git-ignored) data dir."""
    env = os.getenv("JWT_SECRET")
    if env:
        return env
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / ".jwt_secret"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()
