"""Pitch drafting.

Default: a fast, free template. Optional `PITCH_MODE=llm` personalizes via OpenRouter + Gemini
(OpenAI-compatible API). The LLM path degrades gracefully to the template on any error.
"""
from __future__ import annotations

import config
from qualify import Lead


def _fmt_usd(v: float) -> str:
    if v >= 1_000_000:
        return f"${v/1_000_000:.1f}M"
    if v >= 1_000:
        return f"${v/1_000:.0f}k"
    return f"${v:,.0f}"


def template_pitch(lead: Lead) -> str:
    bits = []
    if lead.liquidity:
        bits.append(f"{_fmt_usd(lead.liquidity)} liquidity")
    if lead.holders:
        bits.append(f"{lead.holders} holders")
    traction = " and ".join(bits) if bits else "early traction"
    return (
        f"Hey! Saw ${lead.symbol} launch and it's already pulling {traction} — "
        f"but there's no website yet. I build clean, fast token sites (24–48h turnaround). "
        f"Happy to put together a free mockup so you can see the vibe before deciding. Interested?"
    )


def llm_pitch(lead: Lead) -> str:
    """Personalize via OpenRouter/Gemini. Falls back to the template on any failure."""
    if not config.OPENROUTER_API_KEY:
        return template_pitch(lead)
    try:
        from openai import OpenAI

        client = OpenAI(
            base_url=config.OPENROUTER_BASE_URL,
            api_key=config.OPENROUTER_API_KEY,
        )
        age_line = f"Age (hours): {lead.age_hours:.1f}\n" if lead.age_hours is not None else ""
        prompt = (
            "You are a freelance web developer doing friendly, low-pressure cold outreach to "
            "the team behind a newly launched Solana token that has NO website yet.\n"
            "Write a SHORT direct message (max ~55 words), casual and human, no emoji spam, "
            "no hard sell. Mention one concrete on-chain detail to show it's not a mass blast, "
            "and offer a free mockup.\n\n"
            f"Token: {lead.name} (${lead.symbol})\n"
            f"Liquidity: {_fmt_usd(lead.liquidity)}\n"
            f"24h volume: {_fmt_usd(lead.volume_24h)}\n"
            f"Holders: {lead.holders}\n"
            f"{age_line}"
        )
        resp = client.chat.completions.create(
            model=config.OPENROUTER_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=160,
            temperature=0.8,
        )
        text = (resp.choices[0].message.content or "").strip()
        return text or template_pitch(lead)
    except Exception:
        return template_pitch(lead)


def make_pitch(lead: Lead) -> str:
    if config.PITCH_MODE == "llm":
        return llm_pitch(lead)
    return template_pitch(lead)
