# Birdeye Lead Bot

Finds **newly launched Solana tokens that have no website** but show real traction, then sends
each one to your **Telegram** with a ready-to-send pitch. You do the actual outreach in two taps —
the bot never messages devs itself (that keeps it ban-safe and high-converting).

## How it works

```
Birdeye new_listing ─┐
                     ├─► qualify ─► pitch ─► Telegram (you send)
Dexscreener cross-check ┘
```

A token becomes a lead only if it is:
- **websiteless in BOTH Birdeye and Dexscreener** (cross-checked → no false positives),
- **reachable** (has a Twitter or Telegram handle), and
- **has traction** (liquidity / 24h volume / holders above your thresholds, launched recently).

Leads are scored 0–100 (volume + liquidity + holders + freshness) and pushed best-first.

## Setup

1. **Install** (Python 3.10+):
   ```bash
   pip install -r requirements.txt
   ```
   > On Windows, if `python`/`pip` open the Microsoft Store, use the `py` launcher instead:
   > `py -m pip install -r requirements.txt` and `py bot.py ...`.

2. **Keys** — copy and fill:
   ```bash
   cp .env.example .env
   ```
   - `BIRDEYE_API_KEY` — your Premium Plus key (required).
   - `TELEGRAM_BOT_TOKEN` — create a bot with [@BotFather](https://t.me/BotFather) → `/newbot` (required).
   - `DEXSCREENER_API_KEY` — optional; Dexscreener's core API is free/keyless, leave blank if unsure.
   - `OPENROUTER_API_KEY` — only if you set `PITCH_MODE=llm`.

3. **Find your chat id**: message your new bot anything, then:
   ```bash
   python bot.py --whoami
   ```
   Put the printed `chat_id` into `TELEGRAM_CHAT_ID` in `.env`.

## Run

```bash
python bot.py --test     # one scan: prints leads + pushes them to Telegram. Use this first.
python bot.py            # starts the bot: polls every POLL_INTERVAL, pushes leads, handles buttons.
```

In Telegram, each lead has buttons: **✅ Contacted**, **❌ Skip**, **🔁 Regenerate pitch**.
Commands: `/ping` (scan now), `/status` (counts by status), `/start` (help + chat id).

## Tuning

All thresholds live in `config.py` and are overridable via `.env`:

| Setting | Default | Meaning |
|---|---|---|
| `POLL_INTERVAL` | 300 | seconds between scans |
| `NEW_LISTING_LIMIT` | 20 | listings pulled per scan |
| `MIN_LIQUIDITY` | 5000 | min USD liquidity |
| `MIN_VOLUME_24H` | 10000 | min USD 24h volume |
| `MIN_HOLDERS` | 50 | min holder count |
| `MAX_AGE_HOURS` | 48 | only tokens launched within this window |
| `PITCH_MODE` | template | `template` (free) or `llm` (OpenRouter/Gemini) |

Start strict, then loosen if you see too few leads. Sanity-check the first batch by hand on
birdeye.so to confirm they really lack a website.

## Pitch personalization (optional)

Set `PITCH_MODE=llm` and `OPENROUTER_API_KEY` to have **Gemini** (`google/gemini-2.0-flash` by
default, via OpenRouter) write a personalized message per token. Falls back to the template on any
error, so it's safe to leave on.

## Files

| File | Role |
|---|---|
| `config.py` | settings (env-overridable) |
| `birdeye.py` | Birdeye REST client |
| `dexscreener.py` | Dexscreener cross-check + enrichment |
| `qualify.py` | filtering + lead scoring |
| `pitch.py` | pitch template + LLM mode |
| `store.py` | SQLite dedup + lead status |
| `bot.py` | Telegram bot + scan loop (entry point) |

## Notes

- **Verify endpoints on first run.** `--test` exercises the whole pipeline; if Birdeye field names
  differ on your tier, adjust them in `birdeye.py` / `qualify.py`.
- Rejected tokens aren't stored, so a token that gains traction later can still qualify on a
  future scan. Only pushed leads are deduped.
- Future: swap polling for Birdeye's WebSocket new-pair feed (if in your tier) to catch launches
  within seconds — the website pitch is most valuable in the first hours.
```
