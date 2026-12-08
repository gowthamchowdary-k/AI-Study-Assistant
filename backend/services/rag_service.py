from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict

from config import (
    INDEX_BATCH_SIZE,
    INDEX_MAX_BATCH_BUDGET_SECONDS,
    UPLOAD_PROCESSING_STALE_SECONDS,
)
from database import (
    claim_document_processing,
    count_document_chunks,
    finish_document_step,
    get_pending_chunks,
    get_user_document,
    is_document_active,
    upsert_chunk_embeddings,
)
from embeddings import create_embeddings
from memory import clear_retrieval_context
from providers.base_provider import ProviderRateLimitError

LOGGER = logging.getLogger(__name__)


def process_indexing_batch(
    user_id: int,
    filename: str,
    batch_size: int = INDEX_BATCH_SIZE,
) -> Dict[str, Any]:
    """
    Bounded, idempotent, concurrency-safe resumable indexing worker for a user-owned document.

    - Acquires a short-lived processing lease in PostgreSQL to prevent duplicate embedding calls.
    - Processes at most `batch_size` unembedded chunks per invocation within execution budget.
    - Aborts safely if the document is concurrently marked for deletion.
    - Transitions status to 'Indexed' only after all chunks have verified embeddings.
    """
    effective_batch_size = max(1, min(int(batch_size), 35))
    lease_owner = f"index-{uuid.uuid4().hex}"
    claim = claim_document_processing(
        user_id=user_id,
        filename=filename,
        expected_statuses=["Uploaded", "Processing", "Indexing", "Failed"],
        new_status="Processing",
        lease_owner=lease_owner,
        lease_seconds=UPLOAD_PROCESSING_STALE_SECONDS,
    )

    reason = claim["reason"]
    doc = claim["document"]
    if reason in ("not_found", "deleting") or not doc:
        raise FileNotFoundError("Document not found.")

    if reason == "already_indexed":
        return doc

    if reason == "in_progress":
        return doc

    if reason == "invalid_status" or not claim["claimed"]:
        if doc.get("status") == "Uploading":
            raise ValueError("Document upload has not completed yet.")
        raise ValueError(f"Document cannot be indexed from status '{doc.get('status')}'.")

    document_id = int(doc["id"])
    batch_start = time.monotonic()

    try:
        pending = get_pending_chunks(document_id, limit=effective_batch_size)
        if pending:
            remaining_budget = max(
                5.0,
                INDEX_MAX_BATCH_BUDGET_SECONDS - (time.monotonic() - batch_start),
            )
            embeddings = create_embeddings(
                [{"text": row["content"]} for row in pending],
                timeout_seconds=remaining_budget,
            )

            # Abort without persisting if document deletion was requested during embedding
            if not is_document_active(user_id, document_id):
                raise FileNotFoundError("Document was deleted during indexing.")

            chunk_records = []
            for row, emb in zip(pending, embeddings):
                chunk_records.append({
                    "chunk_index": row["chunk_index"],
                    "content": row["content"],
                    "page_number": row.get("page_number") or 1,
                    "embedding": emb.tolist(),
                })
            upsert_chunk_embeddings(document_id, chunk_records)

        if not is_document_active(user_id, document_id):
            raise FileNotFoundError("Document was deleted during indexing.")

        total_chunks, indexed_chunks = count_document_chunks(document_id)
        if total_chunks <= 0:
            raise ValueError("No text chunks exist for this document.")

        remaining_pending = get_pending_chunks(document_id, limit=1)
        if not remaining_pending and indexed_chunks >= total_chunks:
            clear_retrieval_context(user_id)
            updated = finish_document_step(
                user_id=user_id,
                document_id=document_id,
                lease_owner=lease_owner,
                status="Indexed",
                error_message=None,
                total_chunks=total_chunks,
                indexed_chunks=indexed_chunks,
            )
            LOGGER.info("Document indexing completed for user=%s doc_id=%s", user_id, document_id)
        else:
            updated = finish_document_step(
                user_id=user_id,
                document_id=document_id,
                lease_owner=lease_owner,
                status="Processing",
                error_message=None,
                total_chunks=total_chunks,
                indexed_chunks=indexed_chunks,
            )
            LOGGER.info(
                "Document indexing progress user=%s doc_id=%s (%s/%s)",
                user_id,
                document_id,
                indexed_chunks,
                total_chunks,
            )

        if not updated:
            raise FileNotFoundError("Document was deleted during indexing.")
        return updated

    except FileNotFoundError:
        raise
    except ProviderRateLimitError as exc:
        safe_msg = str(exc).strip() or "Embedding rate limit reached."
        if len(safe_msg) > 250:
            safe_msg = safe_msg[:247] + "..."
        LOGGER.warning("Indexing batch rate-limited for user=%s doc_id=%s", user_id, document_id)
        finish_document_step(
            user_id=user_id,
            document_id=document_id,
            lease_owner=lease_owner,
            status="Failed",
            error_message=safe_msg,
        )
        raise
    except Exception as exc:
        safe_msg = str(exc).strip() or "Embedding generation failed."
        if len(safe_msg) > 250:
            safe_msg = safe_msg[:247] + "..."
        LOGGER.warning("Indexing batch failed for user=%s doc_id=%s: %s", user_id, document_id, type(exc).__name__)
        finish_document_step(
            user_id=user_id,
            document_id=document_id,
            lease_owner=lease_owner,
            status="Failed",
            error_message=safe_msg,
        )
        raise RuntimeError(safe_msg) from exc
