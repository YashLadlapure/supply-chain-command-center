"""Database connection settings, read from .env (never committed; see .env.example)."""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parent.parent


def get_engine():
    load_dotenv(ROOT / ".env")
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise SystemExit("DB_PASSWORD is not set. Copy .env.example to .env and fill it in.")
    user = os.getenv("DB_USER", "postgres")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    name = os.getenv("DB_NAME", "reorder_planner")
    return create_engine(f"postgresql+psycopg2://{user}:{quote_plus(password)}@{host}:{port}/{name}")
