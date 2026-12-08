from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, List, Tuple

from chatbot import ask_ai
from config import (
    CHAT_EXECUTION_BUDGET_SECONDS,
    MAX_CONTEXT_CHARS_QA,
    MAX_CONTEXT_CHARS_STUDY,
    RAG_EXPLICIT_ACTION_THRESHOLD,
    RAG_RELEVANCE_THRESHOLD,
)
from context_builder import ContextBuilder
from database import get_user_documents
from formatter.response_formatter import ResponseFormatter
from intent.intent_router import IntentRouter
from memory import (
    clear_retrieval_context,
    get_context,
    get_context_with_doc,
    get_sources,
    save_context,
)
from providers.base_provider import ProviderTimeoutError
from search import search_chunks_pgvector
from utils import is_conversational_smalltalk, is_follow_up, is_greeting

_DOC_REFERENCE_RE = re.compile(
    r"\b(pdf|document|file|uploaded|notes|summary|summarize|chapter|page|pages|quiz|mcq|mcqs|flashcards|formula|syllabus|textbook|paper|resume|cv)\b",
    re.IGNORECASE,
)

INTENT_ROUTER = IntentRouter()
FORMATTER = ResponseFormatter()
QA_CONTEXT_BUILDER = ContextBuilder(max_chunks=4, max_chars=MAX_CONTEXT_CHARS_QA)
STUDY_CONTEXT_BUILDER = ContextBuilder(max_chunks=6, max_chars=MAX_CONTEXT_CHARS_STUDY)
LOGGER = logging.getLogger(__name__)


def build_context(
    results: List[Dict[str, Any]],
    builder: ContextBuilder | None = None,
) -> Tuple[str, List[str], List[int], int]:
    """Assembles a clean, deduplicated prompt context and returns chunk count."""
    active_builder = builder or QA_CONTEXT_BUILDER
    context, sources, pages, chunk_ids = active_builder.build(results)
    LOGGER.info("Built prompt context from %s retrieved chunks", len(chunk_ids))
    return context, sources, pages, len(chunk_ids)


def estimate_confidence(
    best_distance: float | None,
    retrieved_count: int = 0,
    context_length: int = 0,
) -> float:
    """Converts retrieval cosine distance (0..2) into a bounded confidence score."""
    if best_distance is None:
        return 0.0

    similarity_component = max(0.0, 1.0 - (float(best_distance) / 2.0))
    count_component = min(1.0, retrieved_count / 5.0)
    completeness_component = min(1.0, context_length / 3000.0)
    score = (similarity_component * 0.55) + (count_component * 0.20) + (completeness_component * 0.25)
    return round(min(0.99, score), 2)


def _count_context_chunks(context: str) -> int:
    if not context:
        return 0
    count = context.count("Chunk ID:")
    return count if count > 0 else 1


def _remaining_budget(start_time: float) -> float:
    return CHAT_EXECUTION_BUDGET_SECONDS - (time.perf_counter() - start_time)


def process_chat(
    question: str,
    action_id: str | None = None,
    *,
    user_id: int,
) -> Dict[str, Any]:
    """
    User-isolated RAG chat pipeline backed by persistent Supabase PostgreSQL & pgvector.
    Requires explicit authenticated user_id (no unsafe defaults).
    """
    if user_id is None or isinstance(user_id, bool) or int(user_id) <= 0:
        raise ValueError("Authenticated user_id is required.")

    user_id = int(user_id)
    req_start = time.perf_counter()
    timings: Dict[str, Any] = {}

    question = (question or "").strip()
    if not question:
        raise ValueError("Question is required.")

    action = action_id or INTENT_ROUTER.classify(question)

    if is_greeting(question):
        return {
            "answer": "Hello! 👋 How can I help you today?",
            "sources": [],
            "chunksRetrieved": 0,
            "action": action,
            "title": "Welcome",
            "answerSource": "greeting",
        }

    if is_conversational_smalltalk(question):
        return {
            "answer": "I'm your AI Study Assistant! Upload a PDF to ask document questions, generate summaries, notes, or quizzes, or ask any study question.",
            "sources": [],
            "chunksRetrieved": 0,
            "action": "general",
            "title": "Assistant",
            "answerSource": "greeting",
        }

    db_start = time.perf_counter()
    docs = get_user_documents(user_id)
    timings["db_docs_ms"] = round((time.perf_counter() - db_start) * 1000, 1)

    in_progress_docs = [
        d for d in docs if d.get("status") in ("Uploading", "Uploaded", "Staging", "Processing", "Indexing")
    ]
    failed_docs = [d for d in docs if d.get("status") == "Failed"]
    indexed_docs = [d for d in docs if d.get("status") in ("Indexed", "Ready")]

    if in_progress_docs and not indexed_docs:
        answer = "Your document is still being indexed. Please wait until indexing completes before asking questions."
        return {
            "answer": answer,
            "sources": [],
            "chunksRetrieved": 0,
            "action": action,
            "title": action.replace("_", " ").title(),
            "summary": answer,
            "confidence": 0.0,
            "pages": [],
            "answerSource": "system",
        }

    if failed_docs and not indexed_docs:
        answer = "Document indexing failed. Please retry indexing or delete and re-upload your PDF."
        return {
            "answer": answer,
            "sources": [],
            "chunksRetrieved": 0,
            "action": action,
            "title": action.replace("_", " ").title(),
            "summary": answer,
            "confidence": 0.0,
            "pages": [],
            "answerSource": "system",
        }

    is_explicit_doc_action = INTENT_ROUTER.is_explicit_document_action(question, action_id=action_id)

    # Case A: No indexed PDF uploaded for this user
    if not indexed_docs:
        if is_explicit_doc_action or _DOC_REFERENCE_RE.search(question):
            answer = "No document context available. Please upload study materials before asking questions."
            return {
                "answer": answer,
                "sources": [],
                "chunksRetrieved": 0,
                "action": action,
                "title": action.replace("_", " ").title(),
                "summary": answer,
                "confidence": 0.0,
                "pages": [],
                "answerSource": "system",
            }

        remaining = _remaining_budget(req_start)
        if remaining <= 4.0:
            raise ProviderTimeoutError("Request exceeded execution budget.")

        answer = ask_ai(
            question,
            "",
            user_id,
            action=action,
            has_document=False,
            timeout_seconds=remaining,
            metrics=timings,
        )
        timings["total_ms"] = round((time.perf_counter() - req_start) * 1000, 1)
        LOGGER.info(
            "Chat metrics user=%s action=%s source=general_knowledge chunks=0 db_ms=%s gen_ms=%s persist_ms=%s total_ms=%s",
            user_id,
            action,
            timings.get("db_docs_ms"),
            timings.get("generation_ms"),
            timings.get("persist_ms"),
            timings["total_ms"],
        )

        structured = FORMATTER.format(
            title="General Knowledge",
            answer=answer,
            sources=[],
            confidence=0.0,
            pages=[],
            follow_up_questions=["Upload a PDF to ask document-specific questions."],
            study_tips=[],
        )
        structured.update({
            "answer": answer,
            "sources": [],
            "chunksRetrieved": 0,
            "action": action,
            "answerSource": "general_knowledge",
        })
        return structured

    # Case B: User has an indexed PDF
    active_doc = indexed_docs[0]
    active_doc_id = int(active_doc["id"]) if active_doc.get("id") is not None else None
    active_doc_ids = {int(d["id"]) for d in indexed_docs if d.get("id") is not None}
    indexed_names = {
        d.get("original_filename") or d.get("filename")
        for d in indexed_docs
    } | {d.get("filename") for d in indexed_docs}

    ctx_db_start = time.perf_counter()
    cached_context = get_context(user_id)
    cached_doc_id = get_context_with_doc(user_id)[1] if cached_context else None
    cached_sources = [s for s in get_sources(user_id) if s in indexed_names]
    timings["db_ctx_ms"] = round((time.perf_counter() - ctx_db_start) * 1000, 1)

    # Invalidate cached retrieval context if it came from a replaced/deleted document
    if cached_doc_id is not None and cached_doc_id not in active_doc_ids:
        clear_retrieval_context(user_id)
        cached_context = ""
        cached_sources = []

    if is_follow_up(question) and cached_context and cached_sources and not is_explicit_doc_action:
        context = cached_context
        sources = cached_sources
        pages: List[int] = []
        chunks_retrieved = _count_context_chunks(context)
        confidence = 0.75
        answer_source = "document"
    else:
        if is_explicit_doc_action and action in INTENT_ROUTER.BROAD_DOCUMENT_ACTIONS:
            retrieve_k = 10
            max_chunks_per_doc = 6
            threshold = RAG_EXPLICIT_ACTION_THRESHOLD
            active_builder = STUDY_CONTEXT_BUILDER
        else:
            retrieve_k = 6
            max_chunks_per_doc = 4
            threshold = RAG_RELEVANCE_THRESHOLD
            active_builder = QA_CONTEXT_BUILDER

        remaining = _remaining_budget(req_start)
        if remaining <= 6.0:
            raise ProviderTimeoutError("Request exceeded execution budget before retrieval.")

        search_diag: Dict[str, Any] = {}
        results = search_chunks_pgvector(
            question=question,
            user_id=user_id,
            retrieve_k=retrieve_k,
            max_chunks_per_document=max_chunks_per_doc,
            relevance_threshold=threshold,
            timeout_seconds=min(10.0, remaining - 4.0),
            diagnostics=search_diag,
        )
        timings.update(search_diag)

        # If user clicked an explicit whole-document learning button (e.g. Summarize PDF)
        # and generic phrasing caused distance > threshold, retry without threshold cap once
        if not results and is_explicit_doc_action and search_diag.get("raw_count", 0) > 0:
            results = search_chunks_pgvector(
                question=question,
                user_id=user_id,
                retrieve_k=retrieve_k,
                max_chunks_per_document=max_chunks_per_doc,
                relevance_threshold=None,
                timeout_seconds=min(10.0, max(4.0, _remaining_budget(req_start) - 4.0)),
                diagnostics=search_diag,
            )

        if not results:
            # No relevant chunks matched: prevent stale document context from leaking
            # into follow-up questions and answer clearly as General Knowledge.
            clear_retrieval_context(user_id)
            context = ""
            sources = []
            pages = []
            chunks_retrieved = 0
            confidence = 0.0
            answer_source = "general_knowledge"
        else:
            ctx_build_start = time.perf_counter()
            context, sources, pages, chunks_retrieved = build_context(results, builder=active_builder)
            timings["context_ms"] = round((time.perf_counter() - ctx_build_start) * 1000, 1)

            best_distance = float(results[0]["distance"])
            confidence = estimate_confidence(
                best_distance,
                retrieved_count=chunks_retrieved,
                context_length=len(context),
            )
            save_context(context, user_id, sources, document_id=active_doc_id)
            answer_source = "document"

    remaining = _remaining_budget(req_start)
    if remaining <= 4.0:
        raise ProviderTimeoutError("Request exceeded execution budget before AI generation.")

    answer = ask_ai(
        question,
        context,
        user_id,
        action=action,
        has_document=True,
        timeout_seconds=remaining,
        metrics=timings,
    )

    timings["total_ms"] = round((time.perf_counter() - req_start) * 1000, 1)
    LOGGER.info(
        "Chat metrics user=%s action=%s source=%s chunks=%s best_dist=%s db_ms=%s embed_ms=%s rpc_ms=%s ctx_ms=%s gen_ms=%s persist_ms=%s total_ms=%s",
        user_id,
        action,
        answer_source,
        chunks_retrieved,
        timings.get("best_distance"),
        timings.get("db_docs_ms"),
        timings.get("embed_ms"),
        timings.get("rpc_ms"),
        timings.get("context_ms"),
        timings.get("generation_ms"),
        timings.get("persist_ms"),
        timings["total_ms"],
    )

    structured = FORMATTER.format(
        title=action.replace("_", " ").title() if sources else "General Knowledge",
        answer=answer,
        sources=sources,
        confidence=confidence,
        pages=pages,
        follow_up_questions=["What would you like to study next?"],
        study_tips=["Review the relevant pages and test the concept with a follow-up question."]
        if sources
        else [],
    )

    structured.update({
        "answer": answer,
        "sources": sources,
        "chunksRetrieved": chunks_retrieved,
        "action": action,
        "answerSource": answer_source,
    })
    return structured
