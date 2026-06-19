"""Telegram bot runner — entry point.

Usage:
  python bot.py --whoami   Print chat id(s) that have messaged your bot (run once during setup).
  python bot.py --test     Scan once, push any new leads to Telegram + print to console.
  python bot.py            Start the bot: poll on a schedule, push leads, handle buttons.

Pipeline per token: Birdeye new_listing -> overview + Dexscreener cross-check -> qualify -> pitch.
Only websiteless, reachable, traction-having tokens become leads. Dedup via SQLite.
"""
from __future__ import annotations

import argparse
import asyncio
import html
import sys

# Windows consoles default to cp1252, which can't encode the emoji we print. Force UTF-8
# (replace anything unprintable) so console output never crashes the scan.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

import config
from birdeye import BirdeyeClient, BirdeyeError
from dexscreener import DexscreenerClient
from pitch import _fmt_usd, make_pitch
from qualify import Lead, qualify
from store import Store


# --------------------------------------------------------------------------- #
# Core scan (blocking; run in a thread from async contexts)
# --------------------------------------------------------------------------- #
def scan(limit: int | None = None, verbose: bool = False) -> list[Lead]:
    """Pull new listings, qualify the unseen ones, persist + return fresh leads (best first)."""
    config.require_birdeye_key()
    fresh: list[Lead] = []
    store = Store()
    try:
        with BirdeyeClient() as be, DexscreenerClient() as dex:
            listings = be.get_new_listings(limit)
            if verbose:
                print(f"Pulled {len(listings)} new listings.")
            for item in listings:
                addr = item.get("address")
                if not addr or store.is_seen(addr):
                    continue
                try:
                    overview = be.get_token_overview(addr)
                except BirdeyeError as e:
                    if verbose:
                        print(f"  ! overview failed for {addr[:6]}…: {e}")
                    continue
                dexdata = dex.get_token(addr)
                result = qualify(item, overview, dexdata)
                if result.lead:
                    result.lead.pitch = make_pitch(result.lead)
                    store.save_lead(result.lead)
                    fresh.append(result.lead)
                    if verbose:
                        print(f"  ✓ LEAD ${result.lead.symbol} score={result.lead.score}")
                elif verbose:
                    sym = item.get("symbol") or addr[:6]
                    print(f"  · skip ${sym}: {result.rejected_reason}")
    finally:
        store.close()
    fresh.sort(key=lambda l: l.score, reverse=True)
    return fresh


# --------------------------------------------------------------------------- #
# Telegram message formatting
# --------------------------------------------------------------------------- #
def _lead_text(lead: Lead) -> str:
    age = f"{lead.age_hours:.1f}h" if lead.age_hours is not None else "?"
    socials = []
    if lead.twitter:
        socials.append(f'<a href="{html.escape(lead.twitter)}">Twitter</a>')
    if lead.telegram:
        socials.append(f'<a href="{html.escape(lead.telegram)}">Telegram</a>')
    social_line = " · ".join(socials) if socials else "—"

    return (
        f"🆕 <b>{html.escape(lead.name)}</b> (${html.escape(lead.symbol)})  ·  "
        f"score <b>{lead.score}</b>\n"
        f"\n"
        f"💧 Liquidity: {_fmt_usd(lead.liquidity)}\n"
        f"📊 24h Volume: {_fmt_usd(lead.volume_24h)}\n"
        f"👥 Holders: {lead.holders}\n"
        f"🕒 Age: {age}   ·   verified: {', '.join(lead.sources)}\n"
        f"📨 Reach: {social_line}\n"
        f'🔗 <a href="{lead.birdeye_url}">Birdeye</a> · '
        f'<a href="{lead.dexscreener_url}">Dexscreener</a>\n'
        f"\n"
        f"<i>Drafted pitch (tap to copy):</i>\n"
        f"<pre>{html.escape(lead.pitch)}</pre>"
    )


def _lead_keyboard(address: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Contacted", callback_data=f"contacted:{address}"),
                InlineKeyboardButton("❌ Skip", callback_data=f"skip:{address}"),
            ],
            [InlineKeyboardButton("🔁 Regenerate pitch", callback_data=f"regen:{address}")],
        ]
    )


async def _send_lead(bot, chat_id: str | int, lead: Lead) -> None:
    await bot.send_message(
        chat_id=chat_id,
        text=_lead_text(lead),
        parse_mode=ParseMode.HTML,
        reply_markup=_lead_keyboard(lead.address),
        disable_web_page_preview=True,
    )


def _lead_from_row(row) -> Lead:
    return Lead(
        address=row["address"],
        name=row["name"],
        symbol=row["symbol"],
        twitter=row["twitter"],
        telegram=row["telegram"],
        liquidity=row["liquidity"] or 0.0,
        volume_24h=row["volume_24h"] or 0.0,
        holders=row["holders"] or 0,
        age_hours=None,
        score=row["score"] or 0,
        pitch=row["pitch"] or "",
    )


# --------------------------------------------------------------------------- #
# Telegram handlers
# --------------------------------------------------------------------------- #
def _fmt_interval(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        h = seconds // 3600
        return f"{h} hour" + ("s" if h != 1 else "")
    if seconds >= 60:
        m = seconds // 60
        return f"{m} min"
    return f"{seconds}s"


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🎯 <b>SiteSniper</b> is live.\n"
        "\n"
        "I hunt freshly launched Solana tokens that have <b>no website yet</b> but are "
        "already gaining traction — then hand each one to you with a ready-to-send pitch "
        "so you can land the web-design job.\n"
        "\n"
        "<b>What you'll receive</b>\n"
        "Each qualifying token lands here with its liquidity, 24h volume, holders, age, "
        "socials, and a drafted outreach message. Then just tap:\n"
        "• ✅ <b>Contacted</b> — you've reached out\n"
        "• ❌ <b>Skip</b> — not worth it\n"
        "• 🔁 <b>Regenerate pitch</b> — draft a fresh message\n"
        "\n"
        "<b>Commands</b>\n"
        "/ping — scan right now\n"
        "/status — see lead counts by status\n"
        "\n"
        f"⏱ Auto-scanning every <b>{_fmt_interval(config.POLL_INTERVAL)}</b>.",
        parse_mode=ParseMode.HTML,
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    store = Store()
    try:
        counts = store.status_counts()
    finally:
        store.close()
    if not counts:
        await update.message.reply_text("No leads stored yet.")
        return
    lines = [f"• {k}: {v}" for k, v in sorted(counts.items())]
    await update.message.reply_text("📋 Leads by status:\n" + "\n".join(lines))


async def cmd_ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("🔎 Scanning now…")
    leads = await asyncio.to_thread(scan)
    if not leads:
        await update.message.reply_text("No new leads this scan.")
        return
    for lead in leads:
        await _send_lead(context.bot, update.effective_chat.id, lead)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    try:
        action, address = query.data.split(":", 1)
    except ValueError:
        return

    store = Store()
    try:
        if action == "contacted":
            store.set_status(address, "contacted")
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text("✅ Marked as contacted.")
        elif action == "skip":
            store.set_status(address, "skipped")
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text("❌ Skipped.")
        elif action == "regen":
            row = store.get(address)
            if not row:
                await query.message.reply_text("Lead not found in store.")
                return
            lead = _lead_from_row(row)
            lead.pitch = await asyncio.to_thread(make_pitch, lead)
            store.update_pitch(address, lead.pitch)
            await query.edit_message_text(
                text=_lead_text(lead),
                parse_mode=ParseMode.HTML,
                reply_markup=_lead_keyboard(address),
                disable_web_page_preview=True,
            )
    finally:
        store.close()


async def poll_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    if not config.TELEGRAM_CHAT_ID:
        return
    leads = await asyncio.to_thread(scan)
    for lead in leads:
        await _send_lead(context.bot, config.TELEGRAM_CHAT_ID, lead)


# --------------------------------------------------------------------------- #
# CLI entry points
# --------------------------------------------------------------------------- #
def whoami() -> None:
    config.require_telegram()
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/getUpdates"
    data = httpx.get(url, timeout=20.0).json()
    results = data.get("result", [])
    if not results:
        print("No updates. Send a message to your bot first, then re-run --whoami.")
        return
    seen = set()
    for upd in results:
        msg = upd.get("message") or upd.get("edited_message") or {}
        chat = msg.get("chat") or {}
        cid = chat.get("id")
        if cid is None or cid in seen:
            continue
        seen.add(cid)
        name = chat.get("username") or chat.get("title") or chat.get("first_name") or ""
        print(f"chat_id={cid}  type={chat.get('type')}  {name}")


def run_test() -> None:
    leads = scan(verbose=True)
    print("\n" + "=" * 60)
    print(f"{len(leads)} new lead(s):")
    for lead in leads:
        print(
            f"\n[{lead.score:>3}] ${lead.symbol} — {lead.name}\n"
            f"      liq={_fmt_usd(lead.liquidity)} vol={_fmt_usd(lead.volume_24h)} "
            f"holders={lead.holders}\n"
            f"      tw={lead.twitter or '-'}  tg={lead.telegram or '-'}\n"
            f"      pitch: {lead.pitch}"
        )
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID and leads:
        async def _push():
            from telegram import Bot

            bot = Bot(config.TELEGRAM_BOT_TOKEN)
            async with bot:
                for lead in leads:
                    await _send_lead(bot, config.TELEGRAM_CHAT_ID, lead)

        asyncio.run(_push())
        print(f"\nPushed {len(leads)} lead(s) to Telegram.")


def run_bot() -> None:
    config.require_birdeye_key()
    config.require_telegram()
    app = Application.builder().token(config.TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CallbackQueryHandler(on_button))
    app.job_queue.run_repeating(poll_job, interval=config.POLL_INTERVAL, first=5)
    print(
        f"🎯 SiteSniper started. Auto-scanning every {_fmt_interval(config.POLL_INTERVAL)}. "
        "Ctrl+C to stop."
    )
    app.run_polling(allowed_updates=Update.ALL_TYPES)


def main() -> None:
    parser = argparse.ArgumentParser(description="SiteSniper — websiteless Solana launch lead bot")
    parser.add_argument("--whoami", action="store_true", help="print Telegram chat id(s)")
    parser.add_argument("--test", action="store_true", help="scan once, push + print leads")
    args = parser.parse_args()

    if args.whoami:
        whoami()
    elif args.test:
        run_test()
    else:
        run_bot()


if __name__ == "__main__":
    main()
