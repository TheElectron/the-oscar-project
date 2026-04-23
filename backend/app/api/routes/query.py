from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.rag.chain import stream_chain

router = APIRouter()


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    use_rag: bool = True
    session_id: str | None = None  # enables conversation memory when provided


@router.post("/query")
async def query(request: QueryRequest):
    """
    Accepts a question and returns a streaming SSE response.

    Event types:
      - event: sources  — JSON array of retrieved source chunks (empty array when use_rag=false)
      - data: <token>   — answer tokens streamed one by one
      - data: [DONE]    — signals end of stream

    Set use_rag=false to bypass retrieval and get a direct LLM response.
    Pass session_id to enable multi-turn conversation memory.
    """
    return StreamingResponse(
        stream_chain(request.question, use_rag=request.use_rag, session_id=request.session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
