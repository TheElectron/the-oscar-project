"""
Ingestion event log.

Appends one JSON line per ingestion run to data/ingest_log.jsonl.
Provides helpers to query the last ingestion time per file and to read
the most recent N entries for the admin history view.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

_LOG_FILE = Path(settings.chroma_persist_dir).parent / "ingest_log.jsonl"


def append_entry(
    filename: str,
    chunks: int,
    strategy: str,
    duration_ms: int,
) -> None:
    """Append one ingestion event to the log."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file": filename,
        "chunks": chunks,
        "strategy": strategy,
        "duration_ms": duration_ms,
    }
    _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def get_last_ingested(filename: str) -> str | None:
    """
    Return the ISO timestamp of the most recent ingestion of this file,
    or None if the file has never been logged.
    """
    if not _LOG_FILE.exists():
        return None
    try:
        lines = _LOG_FILE.read_text(encoding="utf-8").splitlines()
        for line in reversed(lines):
            try:
                entry = json.loads(line)
                if entry.get("file") == filename:
                    return entry.get("timestamp")
            except Exception:
                continue
    except Exception:
        pass
    return None


def get_recent(limit: int = 50) -> list[dict]:
    """Return the most recent `limit` log entries, newest first."""
    if not _LOG_FILE.exists():
        return []
    try:
        lines = _LOG_FILE.read_text(encoding="utf-8").splitlines()
        entries: list[dict] = []
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                entries.append(json.loads(line))
            except Exception:
                continue
            if len(entries) >= limit:
                break
        return entries
    except Exception:
        return []
