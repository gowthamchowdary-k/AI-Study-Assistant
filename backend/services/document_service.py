from __future__ import annotations

import logging
import time
from typing import Any, Dict, List

from config import SUPABASE_BUCKET
from database import (
    count_user_documents,
    finalize_document_deletion,
    get_user_document,
    get_user_documents,
    mark_document_deleting,
)
from supabase_client import get_supabase_client
from utils import clean_filename

LOGGER = logging.getLogger(__name__)


def list_documents(user_id: int) -> List[Dict[str, Any]]:
    """Returns all tracked documents for the authenticated user."""
    return get_user_documents(user_id)


def _delete_storage_with_retry(storage_path: str, max_attempts: int = 3) -> None:
    if not storage_path:
        return

    sb = get_supabase_client()
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            sb.storage.from_(SUPABASE_BUCKET).remove([storage_path])
            return
        except Exception as exc:
            err_text = str(exc).lower()
            if "not found" in err_text or "404" in err_text:
                return
            last_exc = exc
            if attempt + 1 < max_attempts:
                time.sleep(0.25 * (attempt + 1))

    raise RuntimeError("Failed to delete PDF file from storage. Please retry.") from last_exc


def delete_document(filename: str, user_id: int) -> str:
    """
    Deletes a user-owned document safely and idempotently:
    1. Verifies ownership and marks document as 'Deleting' so concurrent indexing/RAG stops immediately.
    2. Removes PDF object from private Supabase Storage with bounded retries.
       If storage deletion fails, preserves the tracking record for safe retry.
    3. Atomically removes chunks/embeddings, active retrieval context, sources, and document row
       while preserving conversation history.
    """
    doc = get_user_document(user_id, filename)
    if not doc:
        sanitized = clean_filename(filename)
        if sanitized and sanitized != filename:
            doc = get_user_document(user_id, sanitized)

    if not doc or int(doc["user_id"]) != int(user_id):
        raise FileNotFoundError("Document not found.")

    target_filename = doc["filename"]
    storage_path = doc.get("storage_path") or ""
    document_id = int(doc["id"])

    if storage_path and (
        not storage_path.startswith(f"users/{int(user_id)}/") or ".." in storage_path
    ):
        raise FileNotFoundError("Document not found.")

    marked = mark_document_deleting(user_id, target_filename)
    if not marked:
        raise FileNotFoundError("Document not found.")

    # 1. Remove physical PDF from Supabase Storage (preserving record if this fails)
    if storage_path:
        try:
            _delete_storage_with_retry(storage_path)
        except RuntimeError as exc:
            LOGGER.warning(
                "Storage deletion failed for user=%s doc_id=%s: %s",
                user_id,
                document_id,
                type(exc).__name__,
            )
            raise

    # 2. Atomically delete chunks, active retrieval context, sources, and document record
    finalize_document_deletion(user_id, document_id)

    LOGGER.info("Deleted document doc_id=%s for user=%s", document_id, user_id)
    return target_filename


def document_exists(filename: str, user_id: int) -> bool:
    """Returns True if the document belongs to user_id."""
    if get_user_document(user_id, filename):
        return True
    sanitized = clean_filename(filename)
    return bool(sanitized and get_user_document(user_id, sanitized))


def total_documents(user_id: int) -> int:
    """Returns the total number of documents owned by user_id."""
    return count_user_documents(user_id)
