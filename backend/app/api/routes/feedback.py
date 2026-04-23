import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.logging import get_logger

router = APIRouter()
logger = get_logger("oscar.feedback")

FEEDBACK_FILE = Path(__file__).resolve().parents[3] / "data" / "feedback.jsonl"
FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)


class FeedbackRequest(BaseModel):
    message_id: int
    rating: Literal["up", "down"]
    question: str
    answer: str


@router.post("/feedback", status_code=201)
async def submit_feedback(body: FeedbackRequest):
    """Stores a thumbs-up / thumbs-down rating for an AI response."""
    entry = {
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "message_id": body.message_id,
        "rating": body.rating,
        "question": body.question,
        "answer_preview": body.answer[:200],
    }
    with FEEDBACK_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

    logger.info("Feedback %s for message %d | Q: %.60s", body.rating, body.message_id, body.question)
    return {"status": "recorded", "rating": body.rating}


@router.get("/feedback")
async def get_feedback():
    """Returns all stored feedback entries (for analysis)."""
    if not FEEDBACK_FILE.exists():
        return {"entries": [], "total": 0}

    entries = []
    with FEEDBACK_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(json.loads(line))

    up = sum(1 for e in entries if e["rating"] == "up")
    down = sum(1 for e in entries if e["rating"] == "down")

    return {"entries": entries, "total": len(entries), "up": up, "down": down}
