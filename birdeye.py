"""Thin Birdeye REST client.

Endpoints used (Premium Plus):
  - GET /defi/v2/tokens/new_listing   -> recently listed tokens
  - GET /defi/token_overview          -> per-token metrics + `extensions` (website/socials)

Docs: https://docs.birdeye.so/  (header: X-API-KEY, x-chain)
"""
from __future__ import annotations

import time
from typing import Any

import httpx

import config


class BirdeyeError(RuntimeError):
    pass


class BirdeyeClient:
    def __init__(self, api_key: str | None = None, chain: str | None = None) -> None:
        self.api_key = api_key or config.BIRDEYE_API_KEY
        self.chain = chain or config.CHAIN
        self._client = httpx.Client(
            base_url=config.BIRDEYE_BASE_URL,
            headers={
                "X-API-KEY": self.api_key,
                "x-chain": self.chain,
                "accept": "application/json",
            },
            timeout=20.0,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "BirdeyeClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _get(self, path: str, params: dict[str, Any] | None = None, *, retries: int = 4) -> dict:
        """GET with exponential backoff on 429/5xx. Returns the `data` payload."""
        delay = 1.0
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                resp = self._client.get(path, params=params)
            except httpx.HTTPError as e:  # network-level
                last_err = e
                time.sleep(delay)
                delay *= 2
                continue

            if resp.status_code == 429 or resp.status_code >= 500:
                last_err = BirdeyeError(f"{resp.status_code} on {path}: {resp.text[:200]}")
                # Honor Retry-After when present.
                retry_after = resp.headers.get("Retry-After")
                time.sleep(float(retry_after) if retry_after else delay)
                delay *= 2
                continue

            if resp.status_code != 200:
                raise BirdeyeError(f"{resp.status_code} on {path}: {resp.text[:300]}")

            body = resp.json()
            if not body.get("success", True):
                raise BirdeyeError(f"Birdeye returned success=false on {path}: {body}")
            return body.get("data", body)

        raise BirdeyeError(f"Failed after {retries} retries on {path}: {last_err}")

    def get_new_listings(self, limit: int | None = None) -> list[dict]:
        """Return recently listed tokens (most recent first)."""
        limit = limit or config.NEW_LISTING_LIMIT
        data = self._get(
            "/defi/v2/tokens/new_listing",
            params={"limit": limit, "meme_platform_enabled": "true"},
        )
        items = data.get("items") or data.get("tokens") or []
        return items if isinstance(items, list) else []

    def get_token_overview(self, address: str) -> dict:
        """Return overview for a token: metrics + `extensions` (website/twitter/telegram)."""
        time.sleep(config.REQUEST_DELAY)  # be gentle with rate limits
        return self._get("/defi/token_overview", params={"address": address})
