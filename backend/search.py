from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional

import numpy as np

from database import match_document_chunks_rpc
from embeddings import embed_text

LOGGER = logging.getLogger(__name__)


def similarity_from_distance(distance: float | None) -> float:
    """Convert distance (cosine 0..2) into a bounded 0..1 similarity score."""
    if distance is None:
        return 0.0

    similarity = max(0.0, 1.0 - (float(distance) / 2.0))
    return round(similarity, 4)


def search_chunks_pgvector(
    question: str,
    user_id: int,
    retrieve_k: int = 8,
    max_chunks_per_document: int = 4,
    relevance_threshold: Optional[float] = None,
    timeout_seconds: Optional[float] = None,
    diagnostics: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Persistent, user-scoped exact pgvector similarity search via PostgreSQL RPC.
    Applies per-chunk relevance filtering before context construction and records
    non-sensitive distance/timing diagnostics.
    """
    embed_start = time.perf_counter()
    query_embedding = embed_text(question, timeout_seconds=timeout_seconds)
    embed_ms = round((time.perf_counter() - embed_start) * 1000, 1)

    rpc_start = time.perf_counter()
    rows = match_document_chunks_rpc(
        user_id=user_id,
        query_embedding=query_embedding,
        match_count=retrieve_k,
    )
    rpc_ms = round((time.perf_counter() - rpc_start) * 1000, 1)

    raw_distances = [round(float(r.get("distance") or 0.0), 4) for r in rows]

    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    seen = set()
    filtered_out_count = 0

    for row in rows:
        text = str(row.get("content") or "").strip()
        if not text:
            continue

        distance = round(float(row.get("distance") or 0.0), 4)
        if relevance_threshold is not None and distance > relevance_threshold:
            filtered_out_count += 1
            continue

        file_label = str(row.get("original_filename") or row.get("filename") or "document.pdf")
        page = int(row.get("page_number") or 1)
        chunk_index = int(row.get("chunk_index") or 0)

        key = (file_label, page, text)
        if key in seen:
            continue
        seen.add(key)

        grouped[file_label].append({
            "chunk_id": f"{file_label}::p{page}::c{chunk_index + 1}",
            "text": text,
            "file": file_label,
            "page": page,
            "distance": distance,
            "similarity": similarity_from_distance(distance),
        })

    results: List[Dict[str, Any]] = []
    for doc_name in grouped:
        grouped[doc_name].sort(key=lambda x: x["distance"])
        results.extend(grouped[doc_name][:max_chunks_per_document])

    results.sort(key=lambda x: x["distance"])

    if diagnostics is not None:
        diagnostics.update({
            "embed_ms": embed_ms,
            "rpc_ms": rpc_ms,
            "raw_count": len(rows),
            "filtered_out_count": filtered_out_count,
            "kept_count": len(results),
            "best_distance": raw_distances[0] if raw_distances else None,
            "worst_distance": raw_distances[-1] if raw_distances else None,
            "threshold": relevance_threshold,
        })

    LOGGER.info(
        "Vector search user=%s raw=%s kept=%s filtered=%s best_dist=%s threshold=%s embed_ms=%.1f rpc_ms=%.1f",
        user_id,
        len(rows),
        len(results),
        filtered_out_count,
        raw_distances[0] if raw_distances else None,
        relevance_threshold,
        embed_ms,
        rpc_ms,
    )

    return results


def search_chunks(
    question: str,
    index: Any,
    chunks: List[Dict[str, Any]],
    retrieve_k: int = 30,
    max_chunks_per_document: int = 3,
) -> List[Dict[str, Any]]:
    """
    Legacy in-memory vector search retained only for unit test compatibility.
    Production retrieval uses search_chunks_pgvector().
    """
    question_embedding = np.array([embed_text(question)], dtype="float32")
    distances, indices = index.search(question_embedding, retrieve_k)

    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    seen = set()

    for distance, idx in zip(distances[0], indices[0]):
        if idx == -1:
            continue
        chunk = chunks[idx]
        key = (chunk["file"], chunk["page"], chunk["text"])
        if key in seen:
            continue
        seen.add(key)

        grouped[chunk["file"]].append({
            "chunk_id": chunk.get("chunk_id"),
            "text": chunk["text"],
            "file": chunk["file"],
            "page": chunk["page"],
            "distance": round(float(distance), 4),
            "similarity": similarity_from_distance(distance),
            "chapter": chunk.get("chapter"),
            "heading": chunk.get("heading"),
            "keywords": chunk.get("keywords", []),
            "summary": chunk.get("summary"),
        })

    results: List[Dict[str, Any]] = []
    for document in grouped:
        grouped[document].sort(key=lambda x: x["distance"])
        results.extend(grouped[document][:max_chunks_per_document])

    results.sort(key=lambda x: x["distance"])
    return results
