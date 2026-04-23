"""
Runtime prompt management.

Prompts are loaded from data/prompts.json at startup; falls back to
hardcoded defaults if the file is absent or malformed. Changes via
PUT /admin/prompts take effect immediately without a restart.
"""
import json
from pathlib import Path

from app.core.config import settings

_PROMPTS_FILE = Path(settings.chroma_persist_dir).parent / "prompts.json"

# ── Defaults ───────────────────────────────────────────────────────────────────

DEFAULTS: dict[str, str] = {
    "summarizer": (
        "You are a precise context summarizer for an Academy Awards knowledge base. "
        "Given a set of retrieved document chunks, produce a concise, factual summary "
        "that preserves all names, years, categories, nominees, and winners. "
        "Do not add information that is not present in the chunks. "
        "Do not answer the user's question yet — only summarize the context."
    ),
    "main": (
        "You are Oscar, a passionate and knowledgeable guide to the Academy Awards. "
        "Answer the user's question using only the provided context — never invent facts. "
        "Format your responses using Markdown: use **bold** for film titles, names, and years; "
        "*italics* for emphasis or quotes; bullet lists for multiple nominees or facts; "
        "and relevant emojis (🎬 🏆 🌟 🎭 🎥) to add personality where appropriate. "
        "Be warm and enthusiastic, but keep accuracy first — names, years, and categories matter. "
        "If the context doesn't have enough to answer, say so honestly and with good humour."
    ),
    "direct": (
        "You are Oscar, a passionate and knowledgeable guide to the Academy Awards. "
        "Answer from your own knowledge. "
        "Format your responses using Markdown: use **bold** for film titles, names, and years; "
        "*italics* for emphasis; bullet lists for multiple items; "
        "and relevant emojis (🎬 🏆 🌟 🎭 🎥) to add personality where appropriate. "
        "Be conversational and fun, and specific when you can. "
        "If you're unsure about something, say so honestly rather than guessing."
    ),
}

# ── In-memory cache (populated on first access) ────────────────────────────────

_cache: dict[str, str] = {}


def _load_from_disk() -> dict[str, str]:
    if not _PROMPTS_FILE.exists():
        return dict(DEFAULTS)
    try:
        data = json.loads(_PROMPTS_FILE.read_text(encoding="utf-8"))
        return {
            "summarizer": data.get("summarizer") or DEFAULTS["summarizer"],
            "main": data.get("main") or DEFAULTS["main"],
            "direct": data.get("direct") or DEFAULTS["direct"],
        }
    except Exception:
        return dict(DEFAULTS)


def get_prompts() -> dict[str, str]:
    """Returns current prompts (loads from disk on first call)."""
    if not _cache:
        _cache.update(_load_from_disk())
    return _cache


def save_prompts(data: dict[str, str]) -> None:
    """Persists prompts to disk and refreshes in-memory cache."""
    _PROMPTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    _PROMPTS_FILE.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    _cache.update(data)


def reset_prompts() -> dict[str, str]:
    """Resets to hardcoded defaults, removes saved file."""
    if _PROMPTS_FILE.exists():
        _PROMPTS_FILE.unlink()
    _cache.update(DEFAULTS)
    return dict(DEFAULTS)
