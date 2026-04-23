"""
Conversation memory buffer.

Holds the last N (human, assistant) turns per session_id in memory.
No persistence — history resets on server restart (by design: simple, private).
"""
from collections import deque
from threading import Lock

# session_id → deque of (human, assistant) tuples
_buffers: dict[str, deque] = {}
_lock = Lock()


def get_history(session_id: str, max_turns: int) -> list[tuple[str, str]]:
    """Returns up to `max_turns` most recent (human, assistant) pairs."""
    if max_turns <= 0:
        return []
    with _lock:
        buf = _buffers.get(session_id)
        if not buf:
            return []
        return list(buf)[-max_turns:]


def append_turn(session_id: str, human: str, assistant: str) -> None:
    """Appends a completed turn to the session buffer (no size cap — deque handles it)."""
    with _lock:
        if session_id not in _buffers:
            # maxlen prevents unbounded growth; 20 turns is generous
            _buffers[session_id] = deque(maxlen=20)
        _buffers[session_id].append((human, assistant))


def clear_session(session_id: str) -> None:
    """Removes all history for a session."""
    with _lock:
        _buffers.pop(session_id, None)
