"""
Logging configuration.

Three outputs:
  - Console (stdout)        : human-readable, ANSI color-coded by level, request-ID aware
  - logs/oscar_project.log  : JSON lines (full DEBUG+) — grep/jq friendly
  - logs/oscar_errors.log   : ERROR+ only — quick incident triage

Request tracing
  Each HTTP request is assigned a short hex ID stored in a ContextVar.
  Every log record emitted during that request automatically carries it.
  Background tasks inherit the trigger request's ID.

Usage
  from app.core.logging import get_logger, set_request_id, new_request_id
"""

import json
import logging
import os
import sys
import uuid
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ── Request-ID context ─────────────────────────────────────────────────────────

_request_id: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    return _request_id.get()


def set_request_id(rid: str) -> None:
    _request_id.set(rid)


def new_request_id() -> str:
    """8-char hex — compact enough to copy-paste, unique enough to be useful."""
    return uuid.uuid4().hex[:8]


# ── ANSI palette ───────────────────────────────────────────────────────────────

_RESET = "\033[0m"
_BOLD  = "\033[1m"
_DIM   = "\033[2m"

_LEVEL_STYLE = {
    "DEBUG":    "\033[36m",       # cyan
    "INFO":     "\033[32m",       # green
    "WARNING":  "\033[33;1m",     # bold yellow
    "ERROR":    "\033[31;1m",     # bold red
    "CRITICAL": "\033[41;1m",     # white on red background
}
_COMP_STYLE = "\033[34m"          # blue  — component name
_RID_STYLE  = "\033[35m"          # magenta — request ID
_TS_STYLE   = "\033[2m"           # dim — timestamp


# ── Formatters ─────────────────────────────────────────────────────────────────

class ConsoleFormatter(logging.Formatter):
    """
    Color-coded, request-ID-aware console output.

    Layout (fixed-width columns for easy eye-scanning):
      HH:MM:SS.mmm │ LEVEL    │ component           │ [req_id] message
                                                       ^─ omitted when no active request
    """

    def format(self, record: logging.LogRecord) -> str:
        import time

        level  = record.levelname
        lcolor = _LEVEL_STYLE.get(level, "")

        # ── Timestamp ──────────────────────────────────────────────────────────
        ts  = time.strftime("%H:%M:%S", time.localtime(record.created))
        ms  = int(record.msecs)
        ts_str = f"{_TS_STYLE}{ts}.{ms:03d}{_RESET}"

        # ── Level ──────────────────────────────────────────────────────────────
        lvl_str = f"{lcolor}{_BOLD}{level:<8}{_RESET}"

        # ── Component — strip "oscar." prefix, cap at 20 chars ────────────────
        name = record.name
        if name.startswith("oscar."):
            name = name[6:]
        comp_str = f"{_COMP_STYLE}{name:<20}{_RESET}"

        # ── Request ID ────────────────────────────────────────────────────────
        rid = _request_id.get()
        rid_str = f"{_RID_STYLE}[{rid}]{_RESET} " if rid != "-" else ""

        # ── Message ───────────────────────────────────────────────────────────
        msg = record.getMessage()
        msg_str = f"{lcolor}{msg}{_RESET}" if lcolor else msg

        line = f"{ts_str} │ {lvl_str} │ {comp_str} │ {rid_str}{msg_str}"

        # ── Exception block ───────────────────────────────────────────────────
        if record.exc_info and not record.exc_text:
            record.exc_text = self.formatException(record.exc_info)
        if record.exc_text:
            # Indent exception under the message
            exc_lines = record.exc_text.splitlines()
            indented  = "\n".join(f"  {_DIM}{ln}{_RESET}" for ln in exc_lines)
            line += f"\n{indented}"

        return line


class JSONFormatter(logging.Formatter):
    """
    One JSON object per line — suitable for log aggregators and CLI tools.

      cat oscar_project.log | jq 'select(.level == "ERROR")'
      cat oscar_project.log | jq 'select(.req_id == "a1b2c3d4")'
      cat oscar_project.log | jq 'select(.component | startswith("oscar.chain"))'
    """

    def format(self, record: logging.LogRecord) -> str:
        import time

        obj: dict = {
            "ts":        time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created)),
            "ms":        int(record.msecs),
            "level":     record.levelname,
            "component": record.name,
            "req_id":    _request_id.get(),
            "msg":       record.getMessage(),
        }
        if record.exc_info:
            obj["exc"] = self.formatException(record.exc_info)
        return json.dumps(obj, ensure_ascii=False)


# ── Setup ──────────────────────────────────────────────────────────────────────

LOG_DIR = Path(__file__).resolve().parents[2] / "logs"


def setup_logging() -> None:
    """
    Configures the root logger. Safe to call multiple times (idempotent).

    Console level: controlled by LOG_LEVEL env var (default INFO).
    File level:    always DEBUG — full pipeline traces land on disk.
    """
    root = logging.getLogger()

    if root.handlers:
        return  # already configured (e.g. uvicorn reload)

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    console_level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    console_level      = getattr(logging, console_level_name, logging.INFO)

    root.setLevel(logging.DEBUG)  # handlers filter individually

    # ── Console ────────────────────────────────────────────────────────────────
    console_h = logging.StreamHandler(sys.stdout)
    console_h.setLevel(console_level)
    console_h.setFormatter(ConsoleFormatter())
    root.addHandler(console_h)

    # ── Full log (JSON, DEBUG+, 10 MB × 5) ────────────────────────────────────
    full_h = RotatingFileHandler(
        LOG_DIR / "oscar_project.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    full_h.setLevel(logging.DEBUG)
    full_h.setFormatter(JSONFormatter())
    root.addHandler(full_h)

    # ── Error-only log (JSON, ERROR+, 5 MB × 3) ───────────────────────────────
    error_h = RotatingFileHandler(
        LOG_DIR / "oscar_errors.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    error_h.setLevel(logging.ERROR)
    error_h.setFormatter(JSONFormatter())
    root.addHandler(error_h)

    # ── Silence noisy third-party loggers ─────────────────────────────────────
    for noisy in (
        "httpx", "httpcore", "chromadb", "urllib3",
        "watchfiles", "uvicorn.access", "multipart",
    ):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Uvicorn's own error logger is useful — keep it at INFO
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
