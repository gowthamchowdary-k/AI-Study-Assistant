from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from supabase_client import get_supabase_client


class DuplicateRecordError(Exception):
    """Raised when inserting a record violates a uniqueness constraint."""


class SingleDocumentConflictError(Exception):
    """Raised when a user attempts to upload more than one PDF document."""


class DocumentDeletingError(FileNotFoundError):
    """Raised when an operation targets a document currently being deleted."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_unique_violation(exc: Exception) -> bool:
    text = str(exc).lower()
    return "23505" in text or "duplicate key" in text or "already exists" in text


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

def create_user(email: str, password_hash: str) -> Dict[str, Any]:
    """Creates a new user in Supabase PostgreSQL and returns the created row."""
    sb = get_supabase_client()
    try:
        response = (
            sb.table("users")
            .insert({"email": email, "password_hash": password_hash})
            .execute()
        )
    except Exception as exc:
        if _is_unique_violation(exc):
            raise DuplicateRecordError("A user with this email already exists.") from exc
        raise

    if not response.data:
        raise RuntimeError("Failed to create user record.")
    return response.data[0]


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Retrieves a user by normalized email address."""
    sb = get_supabase_client()
    response = (
        sb.table("users")
        .select("id, email, password_hash, created_at")
        .eq("email", email)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    """Retrieves a user's safe profile fields by primary ID."""
    sb = get_supabase_client()
    response = (
        sb.table("users")
        .select("id, email, created_at")
        .eq("id", int(user_id))
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------

_DOCUMENT_SELECT_COLUMNS = (
    "id, user_id, filename, original_filename, storage_path, status, "
    "error_message, file_size, total_chunks, indexed_chunks, page_count, "
    "upload_token_expires_at, processing_started_at, processing_owner, "
    "delete_requested_at, created_at, updated_at"
)


def get_user_documents(user_id: int) -> List[Dict[str, Any]]:
    """Retrieves all document records belonging to user_id ordered newest first."""
    sb = get_supabase_client()
    response = (
        sb.table("documents")
        .select(_DOCUMENT_SELECT_COLUMNS)
        .eq("user_id", int(user_id))
        .order("created_at", desc=True)
        .execute()
    )
    return list(response.data or [])


def get_user_document(user_id: int, filename: str) -> Optional[Dict[str, Any]]:
    """Retrieves a single document owned by user_id matching filename."""
    sb = get_supabase_client()
    response = (
        sb.table("documents")
        .select(_DOCUMENT_SELECT_COLUMNS)
        .eq("user_id", int(user_id))
        .eq("filename", filename)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_user_document_by_id(user_id: int, document_id: int) -> Optional[Dict[str, Any]]:
    """Retrieves a single document owned by user_id matching document_id."""
    sb = get_supabase_client()
    response = (
        sb.table("documents")
        .select(_DOCUMENT_SELECT_COLUMNS)
        .eq("user_id", int(user_id))
        .eq("id", int(document_id))
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def count_user_documents(user_id: int) -> int:
    """Returns the number of documents owned by user_id."""
    return len(get_user_documents(user_id))


def add_document_record(
    user_id: int,
    filename: str,
    original_filename: str,
    status: str,
    storage_path: str = "",
    file_size: Optional[int] = None,
    upload_token_expires_at: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Creates a new document tracking record for user_id.
    Enforces the single-PDF-per-user constraint cleanly.
    """
    sb = get_supabase_client()
    existing = get_user_documents(user_id)
    if existing:
        raise SingleDocumentConflictError(
            "A PDF is already uploaded. Please remove the existing PDF before uploading another."
        )

    payload: Dict[str, Any] = {
        "user_id": int(user_id),
        "filename": filename,
        "original_filename": original_filename,
        "storage_path": storage_path,
        "status": status,
        "error_message": None,
        "total_chunks": 0,
        "indexed_chunks": 0,
        "page_count": 0,
        "updated_at": _utc_now_iso(),
    }
    if file_size is not None:
        payload["file_size"] = int(file_size)
    if upload_token_expires_at is not None:
        payload["upload_token_expires_at"] = upload_token_expires_at

    try:
        response = sb.table("documents").insert(payload).execute()
    except Exception as exc:
        if _is_unique_violation(exc):
            raise SingleDocumentConflictError(
                "A PDF is already uploaded. Please remove the existing PDF before uploading another."
            ) from exc
        raise

    if not response.data:
        raise RuntimeError("Failed to create document record.")
    return response.data[0]


def reserve_document_upload(
    user_id: int,
    filename: str,
    original_filename: str,
    storage_path: str,
    file_size: int,
    stale_seconds: int = 300,
    token_ttl_seconds: int = 7200,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """
    Atomically reserves a single-PDF-per-user upload slot in PostgreSQL via RPC,
    cleaning up expired abandoned 'Uploading' records if present.
    Returns (created_document, stale_storage_path_to_cleanup).
    """
    sb = get_supabase_client()
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=int(token_ttl_seconds))).isoformat()

    try:
        response = sb.rpc(
            "reserve_document_upload",
            {
                "p_user_id": int(user_id),
                "p_filename": filename,
                "p_original_filename": original_filename,
                "p_storage_path": storage_path,
                "p_file_size": int(file_size),
                "p_stale_seconds": int(stale_seconds),
                "p_upload_token_expires_at": expires_at,
            },
        ).execute()
    except Exception as exc:
        if _is_unique_violation(exc):
            raise SingleDocumentConflictError(
                "A PDF is already uploaded. Please remove the existing PDF before uploading another."
            ) from exc
        raise

    rows = list(response.data or [])
    if not rows:
        raise RuntimeError("Failed to reserve document upload slot.")

    row = rows[0]
    if row.get("conflict"):
        raise SingleDocumentConflictError(
            "A PDF is already uploaded. Please remove the existing PDF before uploading another."
        )

    stale_storage_path = row.get("stale_storage_path") or None
    doc = get_user_document_by_id(user_id, int(row["document_id"]))
    if not doc:
        raise RuntimeError("Failed to retrieve reserved document record.")
    return doc, stale_storage_path


def claim_document_processing(
    user_id: int,
    filename: str,
    expected_statuses: List[str],
    new_status: str,
    lease_owner: str,
    lease_seconds: int = 180,
) -> Dict[str, Any]:
    """
    Atomically claims an exclusive processing lease for a document row.
    Returns dict with keys: claimed (bool), reason (str), document (dict|None).
    """
    sb = get_supabase_client()
    response = sb.rpc(
        "claim_document_processing",
        {
            "p_user_id": int(user_id),
            "p_filename": filename,
            "p_expected_statuses": list(expected_statuses),
            "p_new_status": new_status,
            "p_lease_owner": lease_owner,
            "p_lease_seconds": int(lease_seconds),
        },
    ).execute()
    rows = list(response.data or [])
    if not rows:
        return {"claimed": False, "reason": "not_found", "document": None}

    row = rows[0]
    doc_id = row.get("document_id")
    doc = get_user_document_by_id(user_id, int(doc_id)) if doc_id else None
    return {
        "claimed": bool(row.get("claimed")),
        "reason": str(row.get("reason") or "unknown"),
        "document": doc,
    }


def finish_document_step(
    user_id: int,
    document_id: int,
    lease_owner: Optional[str],
    status: str,
    error_message: Optional[str] = None,
    file_size: Optional[int] = None,
    total_chunks: Optional[int] = None,
    indexed_chunks: Optional[int] = None,
    page_count: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Atomically updates document status and releases the processing lease ONLY if the
    document is not marked for deletion and still matches the active lease owner.
    """
    sb = get_supabase_client()
    response = sb.rpc(
        "finish_document_step",
        {
            "p_user_id": int(user_id),
            "p_document_id": int(document_id),
            "p_lease_owner": lease_owner,
            "p_status": status,
            "p_error_message": error_message,
            "p_file_size": int(file_size) if file_size is not None else None,
            "p_total_chunks": int(total_chunks) if total_chunks is not None else None,
            "p_indexed_chunks": int(indexed_chunks) if indexed_chunks is not None else None,
            "p_page_count": int(page_count) if page_count is not None else None,
        },
    ).execute()
    rows = list(response.data or [])
    if not rows:
        return None
    row = rows[0]
    if not row.get("updated"):
        return None
    return get_user_document_by_id(user_id, int(document_id))


def mark_document_deleting(
    user_id: int,
    filename: str,
) -> Optional[Dict[str, Any]]:
    """
    Atomically marks a user-owned document as 'Deleting' so concurrent upload
    completion, indexing, or RAG retrieval immediately treats it as unavailable.
    """
    sb = get_supabase_client()
    response = sb.rpc(
        "mark_document_deleting",
        {
            "p_user_id": int(user_id),
            "p_filename": filename,
        },
    ).execute()
    rows = list(response.data or [])
    if not rows:
        return None
    doc_id = rows[0].get("document_id")
    if not doc_id:
        return None
    return get_user_document_by_id(user_id, int(doc_id))


def finalize_document_deletion(user_id: int, document_id: int) -> bool:
    """
    Atomically removes document_chunks, active retrieval context, sources, and the
    documents row inside a single PostgreSQL transaction while preserving chat history.
    """
    sb = get_supabase_client()
    response = sb.rpc(
        "finalize_document_deletion",
        {
            "p_user_id": int(user_id),
            "p_document_id": int(document_id),
        },
    ).execute()
    rows = list(response.data or [])
    return bool(rows and rows[0].get("deleted"))


def update_document_status(
    user_id: int,
    filename: str,
    status: str,
    error_message: Optional[str] = None,
    **extra_fields: Any,
) -> Optional[Dict[str, Any]]:
    """Updates status and optional progress fields for a user-owned document."""
    sb = get_supabase_client()
    payload: Dict[str, Any] = {
        "status": status,
        "error_message": error_message,
        "updated_at": _utc_now_iso(),
        **extra_fields,
    }
    response = (
        sb.table("documents")
        .update(payload)
        .eq("user_id", int(user_id))
        .eq("filename", filename)
        .execute()
    )
    return response.data[0] if response.data else None


def delete_document_record(user_id: int, filename: str) -> Optional[Dict[str, Any]]:
    """Deletes a document record scoped to user_id and returns the deleted row if found."""
    sb = get_supabase_client()
    response = (
        sb.table("documents")
        .delete()
        .eq("user_id", int(user_id))
        .eq("filename", filename)
        .execute()
    )
    return response.data[0] if response.data else None


# ---------------------------------------------------------------------------
# Document Chunks & Embeddings (pgvector)
# ---------------------------------------------------------------------------

def upsert_document_chunks(document_id: int, chunks: List[Dict[str, Any]]) -> int:
    """
    Idempotently stages extracted text chunks for a document with NULL embeddings.
    Processes in bounded batches of 100 rows.
    """
    if not chunks:
        return 0

    sb = get_supabase_client()
    batch_size = 100
    total_inserted = 0

    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        rows = [
            {
                "document_id": int(document_id),
                "chunk_index": int(item["chunk_index"]),
                "content": item["text"],
                "page_number": int(item.get("page", 1)),
            }
            for item in batch
        ]
        sb.table("document_chunks").upsert(
            rows,
            on_conflict="document_id,chunk_index",
        ).execute()
        total_inserted += len(rows)

    return total_inserted


def is_document_active(user_id: int, document_id: int) -> bool:
    """Returns True if document exists, belongs to user_id, and is not being deleted."""
    doc = get_user_document_by_id(user_id, document_id)
    if not doc:
        return False
    if doc.get("status") == "Deleting" or doc.get("delete_requested_at") is not None:
        return False
    return True


def get_pending_chunks(document_id: int, limit: int = 35) -> List[Dict[str, Any]]:
    """Fetches the next bounded batch of chunks without stored embeddings."""
    sb = get_supabase_client()
    response = (
        sb.table("document_chunks")
        .select("id, document_id, chunk_index, content, page_number")
        .eq("document_id", int(document_id))
        .is_("embedding", "null")
        .order("chunk_index", desc=False)
        .limit(int(limit))
        .execute()
    )
    return list(response.data or [])


def update_chunk_embedding(chunk_id: int, document_id: int, embedding: List[float]) -> None:
    """Stores the 3072-dimension embedding vector for a specific chunk."""
    sb = get_supabase_client()
    sb.table("document_chunks").update({"embedding": embedding}).eq("id", int(chunk_id)).eq(
        "document_id", int(document_id)
    ).execute()


def upsert_chunk_embeddings(document_id: int, chunk_records: List[Dict[str, Any]]) -> None:
    """
    Stores embeddings for a batch of chunks in a single database round-trip.
    Each item must contain chunk_index, content, page_number, and embedding.
    """
    if not chunk_records:
        return

    sb = get_supabase_client()
    rows = [
        {
            "document_id": int(document_id),
            "chunk_index": int(item["chunk_index"]),
            "content": item["content"],
            "page_number": int(item.get("page_number") or 1),
            "embedding": item["embedding"],
        }
        for item in chunk_records
    ]
    sb.table("document_chunks").upsert(rows, on_conflict="document_id,chunk_index").execute()


def count_document_chunks(document_id: int) -> Tuple[int, int]:
    """Returns (total_chunks, indexed_chunks) for the given document_id."""
    sb = get_supabase_client()
    total_resp = (
        sb.table("document_chunks")
        .select("id", count="exact")
        .eq("document_id", int(document_id))
        .limit(1)
        .execute()
    )
    indexed_resp = (
        sb.table("document_chunks")
        .select("id", count="exact")
        .eq("document_id", int(document_id))
        .not_.is_("embedding", "null")
        .limit(1)
        .execute()
    )
    total = int(total_resp.count) if total_resp.count is not None else len(total_resp.data or [])
    indexed = (
        int(indexed_resp.count) if indexed_resp.count is not None else len(indexed_resp.data or [])
    )
    return total, indexed


def delete_document_chunks(document_id: int) -> None:
    """Removes all chunks and embeddings associated with document_id."""
    sb = get_supabase_client()
    sb.table("document_chunks").delete().eq("document_id", int(document_id)).execute()


def match_document_chunks_rpc(
    user_id: int,
    query_embedding: List[float],
    match_count: int = 12,
) -> List[Dict[str, Any]]:
    """
    Executes exact user-scoped pgvector cosine similarity search via the
    match_document_chunks PostgreSQL RPC function.
    """
    sb = get_supabase_client()
    response = sb.rpc(
        "match_document_chunks",
        {
            "p_user_id": int(user_id),
            "p_query_embedding": query_embedding,
            "p_match_count": int(match_count),
        },
    ).execute()
    return list(response.data or [])
