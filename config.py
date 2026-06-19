"""Central configuration. Everything is overridable via environment variables (.env)."""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def _get(name: str, default: str) -> str:
    val = os.getenv(name)
    return val if val not in (None, "") else default


def _get_float(name: str, default: float) -> float:
    try:
        return float(_get(name, str(default)))
    except ValueError:
        return default


def _get_int(name: str, default: int) -> int:
    try:
        return int(float(_get(name, str(default))))
    except ValueError:
        return default


# --- API keys ---
BIRDEYE_API_KEY = os.getenv("BIRDEYE_API_KEY", "")
DEXSCREENER_API_KEY = os.getenv("DEXSCREENER_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")

# --- Telegram ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# --- Chain / endpoints ---
CHAIN = _get("CHAIN", "solana")
BIRDEYE_BASE_URL = _get("BIRDEYE_BASE_URL", "https://public-api.birdeye.so")
DEXSCREENER_BASE_URL = _get("DEXSCREENER_BASE_URL", "https://api.dexscreener.com")

# --- Polling ---
POLL_INTERVAL = _get_int("POLL_INTERVAL", 300)          # seconds between polls
NEW_LISTING_LIMIT = _get_int("NEW_LISTING_LIMIT", 20)   # listings pulled per poll
REQUEST_DELAY = _get_float("REQUEST_DELAY", 1.0)        # seconds between Birdeye calls (rate limit)

# --- Qualification thresholds ---
MAX_AGE_HOURS = _get_float("MAX_AGE_HOURS", 48.0)
MIN_LIQUIDITY = _get_float("MIN_LIQUIDITY", 5000.0)
MIN_VOLUME_24H = _get_float("MIN_VOLUME_24H", 10000.0)
MIN_HOLDERS = _get_int("MIN_HOLDERS", 50)

# --- Lead scoring weights (0..1, need not sum to 1) ---
W_LIQUIDITY = _get_float("W_LIQUIDITY", 0.30)
W_VOLUME = _get_float("W_VOLUME", 0.35)
W_HOLDERS = _get_float("W_HOLDERS", 0.20)
W_FRESHNESS = _get_float("W_FRESHNESS", 0.15)

# Normalization ceilings — a value at/above the ceiling scores full marks on that axis.
NORM_LIQUIDITY = _get_float("NORM_LIQUIDITY", 100000.0)
NORM_VOLUME = _get_float("NORM_VOLUME", 250000.0)
NORM_HOLDERS = _get_float("NORM_HOLDERS", 1000.0)

# --- Pitch ---
PITCH_MODE = _get("PITCH_MODE", "template")             # template | llm
OPENROUTER_BASE_URL = _get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_MODEL = _get("OPENROUTER_MODEL", "google/gemini-2.0-flash")

# --- Storage ---
DB_PATH = _get("DB_PATH", "leads.db")


def require_birdeye_key() -> None:
    if not BIRDEYE_API_KEY:
        raise SystemExit(
            "BIRDEYE_API_KEY is not set. Copy .env.example to .env and add your key."
        )


def require_telegram() -> None:
    if not TELEGRAM_BOT_TOKEN:
        raise SystemExit(
            "TELEGRAM_BOT_TOKEN is not set. Create a bot via @BotFather and add the token to .env."
        )
