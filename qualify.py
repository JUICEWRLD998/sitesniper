"""Qualification + lead scoring — the heart of the product.

A token becomes a lead only if it is:
  - websiteless across BOTH Birdeye and Dexscreener (kills false positives),
  - reachable (has a Twitter or Telegram handle from either source),
  - and clears the quality gates (liquidity / volume / holders / age).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import config


@dataclass
class Lead:
    address: str
    name: str
    symbol: str
    twitter: str | None
    telegram: str | None
    liquidity: float
    volume_24h: float
    holders: int
    age_hours: float | None
    score: int
    sources: list[str] = field(default_factory=list)  # which sources confirmed "no website"
    pitch: str = ""

    @property
    def birdeye_url(self) -> str:
        return f"https://birdeye.so/token/{self.address}?chain={config.CHAIN}"

    @property
    def dexscreener_url(self) -> str:
        return f"https://dexscreener.com/{config.CHAIN}/{self.address}"


@dataclass
class QualifyResult:
    lead: Lead | None
    rejected_reason: str | None = None


def _f(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _first_nonempty(*vals: Any) -> str | None:
    for v in vals:
        if v:
            return str(v)
    return None


def _age_hours(listing: dict, dex: dict) -> float | None:
    """Best-effort token age in hours from Birdeye listing time or Dexscreener pair creation."""
    now = datetime.now(timezone.utc)

    # Birdeye new_listing: `liquidityAddedAt` (ISO string) or a unix timestamp.
    raw = listing.get("liquidityAddedAt") or listing.get("createdAt")
    if raw:
        dt = _parse_time(raw)
        if dt:
            return (now - dt).total_seconds() / 3600.0

    created_ms = dex.get("pair_created_at")
    if created_ms:
        try:
            dt = datetime.fromtimestamp(float(created_ms) / 1000.0, tz=timezone.utc)
            return (now - dt).total_seconds() / 3600.0
        except (TypeError, ValueError, OSError):
            pass
    return None


def _parse_time(raw: Any) -> datetime | None:
    # Numeric unix seconds.
    try:
        return datetime.fromtimestamp(float(raw), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        pass
    # ISO 8601 string.
    try:
        s = str(raw).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _score(liquidity: float, volume: float, holders: float, age_hours: float | None) -> int:
    def norm(v: float, ceiling: float) -> float:
        return min(max(v, 0.0) / ceiling, 1.0) if ceiling > 0 else 0.0

    liq = norm(liquidity, config.NORM_LIQUIDITY)
    vol = norm(volume, config.NORM_VOLUME)
    hold = norm(holders, config.NORM_HOLDERS)
    if age_hours is None:
        fresh = 0.5  # unknown age — neutral
    else:
        fresh = max(0.0, 1.0 - (age_hours / config.MAX_AGE_HOURS)) if config.MAX_AGE_HOURS > 0 else 0.0

    raw = (
        config.W_LIQUIDITY * liq
        + config.W_VOLUME * vol
        + config.W_HOLDERS * hold
        + config.W_FRESHNESS * fresh
    )
    total_w = config.W_LIQUIDITY + config.W_VOLUME + config.W_HOLDERS + config.W_FRESHNESS
    return round(100 * raw / total_w) if total_w else 0


def qualify(listing: dict, overview: dict, dex: dict) -> QualifyResult:
    """Decide whether a token is a lead. `dex` may be an empty-ish dict if Dexscreener had nothing."""
    address = listing.get("address") or overview.get("address") or ""
    ext = overview.get("extensions") or {}

    # --- Website check across BOTH sources ---
    be_site = (ext.get("website") or "").strip()
    dex_sites = dex.get("websites") or []
    if be_site:
        return QualifyResult(None, "has website (birdeye)")
    if dex_sites:
        return QualifyResult(None, "has website (dexscreener)")

    sources = ["birdeye"]
    if dex.get("found"):
        sources.append("dexscreener")

    # --- Reachability: need a Twitter or Telegram from either source ---
    twitter = _first_nonempty(ext.get("twitter"), dex.get("twitter"))
    telegram = _first_nonempty(ext.get("telegram"), dex.get("telegram"))
    if not (twitter or telegram):
        return QualifyResult(None, "no reachable socials")

    # --- Metrics (prefer Birdeye, fall back to Dexscreener) ---
    liquidity = _f(overview.get("liquidity")) or _f(dex.get("liquidity_usd"))
    volume_24h = _f(overview.get("v24hUSD")) or _f(dex.get("volume_24h"))
    holders = int(_f(overview.get("holder")))
    age_hours = _age_hours(listing, dex)

    # --- Quality gates ---
    if liquidity < config.MIN_LIQUIDITY:
        return QualifyResult(None, f"liquidity ${liquidity:,.0f} < ${config.MIN_LIQUIDITY:,.0f}")
    if volume_24h < config.MIN_VOLUME_24H:
        return QualifyResult(None, f"volume ${volume_24h:,.0f} < ${config.MIN_VOLUME_24H:,.0f}")
    if holders < config.MIN_HOLDERS:
        return QualifyResult(None, f"holders {holders} < {config.MIN_HOLDERS}")
    if age_hours is not None and age_hours > config.MAX_AGE_HOURS:
        return QualifyResult(None, f"age {age_hours:.1f}h > {config.MAX_AGE_HOURS:.0f}h")

    lead = Lead(
        address=address,
        name=overview.get("name") or listing.get("name") or "?",
        symbol=overview.get("symbol") or listing.get("symbol") or "?",
        twitter=twitter,
        telegram=telegram,
        liquidity=liquidity,
        volume_24h=volume_24h,
        holders=holders,
        age_hours=age_hours,
        score=_score(liquidity, volume_24h, holders, age_hours),
        sources=sources,
    )
    return QualifyResult(lead)
