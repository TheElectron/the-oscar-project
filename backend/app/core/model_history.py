"""
Persistent model switch history.

Records which model was last used as LLM or embed, and when.
Stored in data/model_history.json alongside chromadb and uploads.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

_HISTORY_FILE = Path(settings.chroma_persist_dir).parent / "model_history.json"


def record_switch(model_name: str, role: str) -> None:
    """Store a switch event for model_name in the given role."""
    data = _load()
    data[model_name] = {
        "last_switched": datetime.now(timezone.utc).isoformat(),
        "role": role,
    }
    _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    _HISTORY_FILE.write_text(json.dumps(data, indent=2))


def get_history() -> dict[str, dict]:
    """Return the full history dict keyed by model name."""
    return _load()


def _load() -> dict:
    if _HISTORY_FILE.exists():
        try:
            return json.loads(_HISTORY_FILE.read_text())
        except Exception:
            pass
    return {}
