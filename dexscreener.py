"""Dexscreener client — free second source.

Roles:
  1. Cross-verify the "no website" signal (its `info.websites` / `info.socials` are widely populated).
  2. Enrich metrics for free (liquidity / volume / fdv) without spending Birdeye CU.
  3. Optional secondary discovery via /token-profiles/latest/v1.

The core endpoints are free and historically keyless; a key is sent as a header if provided.
"""
from __future__ import annotations

from typing import Any

import httpx

import config


class DexscreenerClient:
    def __init__(self, api_key: str | None = None) -> None:
        headers = {"accept": "application/json"}
        key = api_key if api_key is not None else config.DEXSCREENER_API_KEY
        if key:
            headers["X-API-KEY"] = key
        self._client = httpx.Client(
            base_url=config.DEXSCREENER_BASE_URL,
            headers=headers,
            timeout=20.0,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "DexscreenerClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _get(self, path: str) -> Any:
        try:
            resp = self._client.get(path)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError:
            return None

    def get_token(self, address: str) -> dict:
        """Return a normalized summary for a token address.

        Picks the most liquid pair and extracts websites/socials/metrics. On any failure
        returns a benign empty dict so qualification can fall back to Birdeye alone.
        """
        data = self._get(f"/latest/dex/tokens/{address}")
        pairs = (data or {}).get("pairs") or []
        if not pairs:
            return {"found": False, "websites": [], "socials": [], "liquidity_usd": None,
                    "volume_24h": None, "fdv": None}

        # Most liquid pair is the most representative.
        def liq(p: dict) -> float:
            return float((p.get("liquidity") or {}).get("usd") or 0)

        best = max(pairs, key=liq)
        info = best.get("info") or {}
        websites = [w.get("url") for w in (info.get("websites") or []) if w.get("url")]
        socials = info.get("socials") or []  # [{type: 'twitter'|'telegram'|..., url: ...}]

        return {
            "found": True,
            "websites": websites,
            "socials": socials,
            "twitter": _social(socials, "twitter"),
            "telegram": _social(socials, "telegram"),
            "liquidity_usd": (best.get("liquidity") or {}).get("usd"),
            "volume_24h": (best.get("volume") or {}).get("h24"),
            "fdv": best.get("fdv"),
            "pair_created_at": best.get("pairCreatedAt"),  # ms epoch
            "url": best.get("url"),
        }

    def latest_profiles(self) -> list[dict]:
        """Optional secondary discovery feed of recently created token profiles."""
        data = self._get("/token-profiles/latest/v1")
        return data if isinstance(data, list) else []


def _social(socials: list[dict], kind: str) -> str | None:
    for s in socials:
        if (s.get("type") or "").lower() == kind:
            return s.get("url")
    return None
