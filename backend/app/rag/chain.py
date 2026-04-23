import asyncio
import json
import time
from typing import AsyncIterator

import httpx
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama

from app.core.config import settings
from app.core.logging import get_logger
from app.core.runtime import runtime
from app.rag.store import get_vector_store

logger = get_logger("oscar.chain")

# ── Cross-encoder singleton ───────────────────────────────────────────────────

_cross_encoder = None


def _get_cross_encoder():
    global _cross_encoder
    if _cross_encoder is None:
        from sentence_transformers import CrossEncoder  # type: ignore
        _cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    return _cross_encoder


# ── LLM ───────────────────────────────────────────────────────────────────────

def get_llm(temperature: float = 0.2) -> ChatOllama:
    return ChatOllama(
        base_url=settings.ollama_base_url,
        model=runtime.llm_model,
        temperature=temperature,
    )


# ── Prompt builders (dynamic — loaded fresh from prompts.json each call) ──────

def _summarizer_prompt() -> ChatPromptTemplate:
    from app.core.prompts import get_prompts
    return ChatPromptTemplate.from_messages([
        ("system", get_prompts()["summarizer"]),
        ("human", "Retrieved chunks:\n\n{context}\n\nSummarize the above into a concise factual context."),
    ])


def _main_prompt() -> ChatPromptTemplate:
    from app.core.prompts import get_prompts
    return ChatPromptTemplate.from_messages([
        ("system", get_prompts()["main"]),
        ("human", "Context:\n{summarized_context}\n\n{history}Question: {question}"),
    ])


def _direct_prompt() -> ChatPromptTemplate:
    from app.core.prompts import get_prompts
    return ChatPromptTemplate.from_messages([
        ("system", get_prompts()["direct"]),
        ("human", "{history}{question}"),
    ])


# ── Conversation history formatter ────────────────────────────────────────────

def _format_history(turns: list[tuple[str, str]]) -> str:
    if not turns:
        return ""
    lines = ["Previous conversation:"]
    for human, assistant in turns:
        lines.append(f"Human: {human}")
        lines.append(f"Assistant: {assistant}")
    return "\n".join(lines) + "\n\n"


# ── Retrieval helpers ─────────────────────────────────────────────────────────

def _vector_retrieve(question: str, k: int) -> list[Document]:
    store = get_vector_store()
    return store.similarity_search(question, k=k)


def _hybrid_retrieve(question: str, k: int, semantic_weight: float, keyword_weight: float) -> list[Document]:
    """
    Reciprocal Rank Fusion of vector search and BM25 keyword search.
    Fetches 3× top_k from each source, merges by RRF score, returns top k.
    """
    from rank_bm25 import BM25Okapi  # type: ignore

    store = get_vector_store()
    fetch_k = k * 3

    # 1. Vector search
    vector_docs = store.similarity_search(question, k=fetch_k)

    # 2. BM25 over all stored documents
    all_data = store.get(include=["documents", "metadatas"])
    all_texts: list[str] = all_data.get("documents") or []
    all_metas: list[dict] = all_data.get("metadatas") or []

    if not all_texts:
        return vector_docs[:k]

    tokenized = [t.lower().split() for t in all_texts]
    bm25 = BM25Okapi(tokenized)
    bm25_scores = bm25.get_scores(question.lower().split())

    top_bm25_idx = sorted(range(len(bm25_scores)), key=lambda i: bm25_scores[i], reverse=True)[:fetch_k]
    bm25_docs = [
        Document(page_content=all_texts[i], metadata=all_metas[i])
        for i in top_bm25_idx
    ]

    # 3. Reciprocal Rank Fusion (k=60 is standard)
    K_RRF = 60

    def doc_key(d: Document) -> str:
        return f"{d.metadata.get('source_file', '')}::{d.metadata.get('chunk_index', '')}"

    scores: dict[str, float] = {}
    doc_map: dict[str, Document] = {}

    for rank, d in enumerate(vector_docs):
        key = doc_key(d)
        scores[key] = scores.get(key, 0.0) + semantic_weight / (K_RRF + rank + 1)
        doc_map[key] = d

    for rank, d in enumerate(bm25_docs):
        key = doc_key(d)
        scores[key] = scores.get(key, 0.0) + keyword_weight / (K_RRF + rank + 1)
        if key not in doc_map:
            doc_map[key] = d

    sorted_keys = sorted(scores, key=lambda kk: scores[kk], reverse=True)
    return [doc_map[kk] for kk in sorted_keys[:k]]


def _rerank(question: str, docs: list[Document], top_r: int) -> list[Document]:
    """Re-scores docs using a cross-encoder, returns top_r by score."""
    try:
        model = _get_cross_encoder()
        pairs = [(question, d.page_content) for d in docs]
        scores = model.predict(pairs)
        ranked = sorted(zip(scores, docs), key=lambda x: x[0], reverse=True)
        result = [d for _, d in ranked[:top_r]]
        logger.debug(
            "Reranker: %d → %d docs  top scores: %s",
            len(docs), len(result),
            [f"{s:.3f}" for s, _ in sorted(zip(scores, docs), key=lambda x: x[0], reverse=True)[:top_r]],
        )
        return result
    except Exception as e:
        logger.warning("Reranking skipped — falling back to top-%d: %s", top_r, e, exc_info=True)
        return docs[:top_r]


def _retrieve_with_sources(question: str) -> tuple[str, list[dict]]:
    """Retrieves documents using current RagConfig (hybrid/reranking/top_k)."""
    import time as _time
    from app.core.rag_config import load_rag_config
    config = load_rag_config()

    logger.debug(
        "Retrieval config: top_k=%d  hybrid=%s  reranking=%s  score_threshold=%s",
        config.top_k, config.hybrid_search, config.reranking_enabled, config.score_threshold,
    )

    t_ret = _time.perf_counter()
    if config.hybrid_search:
        docs = _hybrid_retrieve(
            question, config.top_k,
            config.semantic_weight, config.keyword_weight,
        )
    else:
        docs = _vector_retrieve(question, config.top_k)
    ret_ms = int((_time.perf_counter() - t_ret) * 1000)

    if config.reranking_enabled and docs:
        docs = _rerank(question, docs, config.reranker_top_r)

    # Log which source files contributed
    source_files = sorted({doc.metadata.get("source_file", "unknown") for doc in docs})
    logger.info(
        "Retrieved %d doc%s in %dms · sources: %s",
        len(docs), "s" if len(docs) != 1 else "",
        ret_ms,
        ", ".join(source_files) if source_files else "none",
    )

    context = "\n\n---\n\n".join(doc.page_content for doc in docs)
    sources = [
        {
            "source_file": doc.metadata.get("source_file", "unknown"),
            "chunk_index": doc.metadata.get("chunk_index", -1),
        }
        for doc in docs
    ]
    return context, sources


# ── Chain (non-streaming, for tests) ─────────────────────────────────────────

def build_chain():
    llm = get_llm()
    parser = StrOutputParser()

    def full_chain(inputs: dict) -> dict:
        question = inputs["question"]
        context, sources = _retrieve_with_sources(question)
        summarizer_chain = _summarizer_prompt() | llm | parser
        summarized = summarizer_chain.invoke({"context": context})
        main_chain = _main_prompt() | llm | parser
        answer = main_chain.invoke({
            "summarized_context": summarized,
            "question": question,
            "history": "",
        })
        return {"answer": answer, "sources": sources}

    return full_chain


# ── SSE helpers ───────────────────────────────────────────────────────────────

def _sse_error(message: str) -> str:
    return f"event: error\ndata: {json.dumps({'message': message})}\n\n"


async def _check_ollama() -> bool:
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"{settings.ollama_base_url}/api/tags")
            return resp.status_code == 200
    except Exception:
        return False


# ── Streaming chain ───────────────────────────────────────────────────────────

async def stream_chain(
    question: str,
    use_rag: bool = True,
    session_id: str | None = None,
) -> AsyncIterator[str]:
    """
    Streams an answer token by token as SSE.

    use_rag=True  (default): retrieval → summarization → generation
    use_rag=False           : direct LLM generation, no retrieval
    session_id              : when provided, last N turns are prepended to the prompt
    """
    from app.core.rag_config import load_rag_config
    from app.core.conversation import get_history, append_turn

    t0 = time.perf_counter()
    mode = "rag" if use_rag else "direct"

    # ── Ollama reachability ────────────────────────────────────────────────────
    logger.debug("Checking Ollama at %s", settings.ollama_base_url)
    if not await _check_ollama():
        logger.error(
            "Ollama unreachable at %s — query aborted: %.60s",
            settings.ollama_base_url, question,
        )
        yield _sse_error("Ollama is not reachable. Make sure it is running on localhost:11434.")
        yield "data: [DONE]\n\n"
        return

    if not question or not question.strip():
        yield _sse_error("Question cannot be empty.")
        yield "data: [DONE]\n\n"
        return

    question = question.strip()
    logger.info("Query [%s] · \"%.80s\"", mode, question)

    config = load_rag_config()

    # ── Conversation history ───────────────────────────────────────────────────
    history_text = ""
    if session_id:
        turns = get_history(session_id, config.memory_turns)
        if turns:
            history_text = _format_history(turns)
            logger.debug("Memory: %d turn(s) prepended for session %s", len(turns), session_id)

    llm = get_llm()
    parser = StrOutputParser()

    if use_rag:
        # ── Retrieval ──────────────────────────────────────────────────────────
        try:
            context, sources = _retrieve_with_sources(question)
        except Exception as e:
            logger.error("Retrieval failed: %s", e, exc_info=True)
            yield _sse_error(f"Retrieval failed: {e}")
            yield "data: [DONE]\n\n"
            return

        if not sources:
            logger.warning("No documents found for query: %.80s", question)
            yield _sse_error(
                "No relevant documents found. Try uploading and ingesting more Oscar data via the admin panel."
            )
            yield "data: [DONE]\n\n"
            return

        # ── Summarization ──────────────────────────────────────────────────────
        # invoke() is a blocking call that can take 30–60 s on slow hardware.
        # Run it in a thread executor and emit SSE heartbeat comments every 5 s
        # so the Cloudflare tunnel (and any other proxy) never sees an idle stream.
        t_sum = time.perf_counter()
        try:
            summarizer_chain = _summarizer_prompt() | llm | parser
            loop = asyncio.get_event_loop()
            summarize_future = loop.run_in_executor(
                None,
                lambda: summarizer_chain.invoke({"context": context}),
            )
            # Yield `: heartbeat` SSE comments while waiting.
            # asyncio.shield prevents wait_for from cancelling the future on timeout.
            while True:
                try:
                    summarized = await asyncio.wait_for(
                        asyncio.shield(summarize_future), timeout=5.0
                    )
                    break
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"

            sum_ms = int((time.perf_counter() - t_sum) * 1000)
            logger.info("Summarized context · %dms", sum_ms)
        except Exception as e:
            logger.error(
                "Summarization failed (model=%s): %s", runtime.llm_model, e, exc_info=True,
            )
            yield _sse_error(f"Summarization failed: {e}")
            yield "data: [DONE]\n\n"
            return

        yield f"event: sources\ndata: {json.dumps(sources)}\n\n"
        stream_input = {
            "summarized_context": summarized,
            "question": question,
            "history": history_text,
        }
        answer_chain = _main_prompt() | llm | parser

    else:
        yield "event: sources\ndata: []\n\n"
        stream_input = {"question": question, "history": history_text}
        answer_chain = _direct_prompt() | llm | parser

    # ── Generation (streaming) ─────────────────────────────────────────────────
    t_gen = time.perf_counter()
    full_answer = ""
    token_count = 0
    try:
        async for token in answer_chain.astream(stream_input):
            full_answer += token
            token_count += 1
            yield f"data: {token}\n\n"
        gen_ms = int((time.perf_counter() - t_gen) * 1000)
        logger.info("Generated · %dms · ~%d tokens", gen_ms, token_count)
    except Exception as e:
        logger.error(
            "Generation failed [%s] (model=%s): %s", mode, runtime.llm_model, e, exc_info=True,
        )
        yield _sse_error(f"Generation failed: {e}")

    # ── Store turn ─────────────────────────────────────────────────────────────
    if session_id and full_answer:
        append_turn(session_id, question, full_answer)

    elapsed = int((time.perf_counter() - t0) * 1000)
    logger.info("Query done [%s] · total %dms · \"%.60s\"", mode, elapsed, question)
    yield "data: [DONE]\n\n"
