from __future__ import annotations

import logging
import os
import tempfile
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from config import (
    MAX_PDF_CHUNKS,
    MAX_PDF_SIZE_BYTES,
    SUPABASE_BUCKET,
    UPLOAD_INIT_STALE_SECONDS,
    UPLOAD_PROCESSING_STALE_SECONDS,
    UPLOAD_TOKEN_TTL_SECONDS,
)
from database import (
    claim_document_processing,
    delete_document_chunks,
    delete_document_record,
    finish_document_step,
    get_user_document,
    is_document_active,
    reserve_document_upload,
    upsert_document_chunks,
)
from memory import clear_retrieval_context
from pdf_reader import read_pdf
from providers.base_provider import ProviderRateLimitError, ProviderTimeoutError
from rag.document_processor import DocumentProcessor
from services.rag_service import process_indexing_batch
from splitter import split_text
from supabase_client import get_supabase_client
from utils import is_valid_pdf_bytes, validate_pdf_upload_metadata

LOGGER = logging.getLogger(__name__)


class _StorageNotFoundError(Exception):
    pass


class _StorageTransientError(RuntimeError):
    pass


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


def _is_storage_not_found(exc: Exception) -> bool:
    text = str(exc).lower()
    return (
        "not found" in text
        or "404" in text
        or "object not found" in text
        or "no such key" in text
    )


def _remove_storage_object_with_retry(storage_path: str, max_attempts: int = 3) -> bool:
    """
    Removes an object from private Supabase Storage with bounded retries.
    Returns True if removed or already absent (404), False if cleanup failed.
    """
    if not storage_path:
        return True

    sb = get_supabase_client()
    for attempt in range(max_attempts):
        try:
            sb.storage.from_(SUPABASE_BUCKET).remove([storage_path])
            return True
        except Exception as exc:
            if _is_storage_not_found(exc):
                return True
            LOGGER.warning(
                "Storage removal attempt %s/%s failed for path=%s: %s",
                attempt + 1,
                max_attempts,
                storage_path,
                type(exc).__name__,
            )
            if attempt + 1 < max_attempts:
                time.sleep(0.25 * (attempt + 1))

    return False


def _download_storage_object_with_retry(storage_path: str, max_attempts: int = 3) -> bytes:
    """
    Downloads an uploaded PDF from Supabase Storage with bounded retries for transient errors.
    Distinguishes missing objects (404) from temporary storage outages.
    """
    sb = get_supabase_client()
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            return sb.storage.from_(SUPABASE_BUCKET).download(storage_path)
        except Exception as exc:
            if _is_storage_not_found(exc):
                raise _StorageNotFoundError("Uploaded file not found in storage.") from exc
            last_exc = exc
            LOGGER.warning(
                "Storage download attempt %s/%s failed for path=%s: %s",
                attempt + 1,
                max_attempts,
                storage_path,
                type(exc).__name__,
            )
            if attempt + 1 < max_attempts:
                time.sleep(0.25 * (attempt + 1))

    raise _StorageTransientError(
        "Temporary storage error while retrieving uploaded PDF. Please retry."
    ) from last_exc


def init_signed_upload(
    user_id: int,
    filename: str,
    file_size: int | None,
    mime_type: str | None = None,
) -> Dict[str, Any]:
    """
    Validates PDF metadata, atomically reserves the single-PDF-per-user slot,
    cleans up any expired abandoned upload, and issues a signed direct-to-storage upload URL.
    """
    sanitized_name = validate_pdf_upload_metadata(filename, file_size, mime_type)
    storage_path = f"users/{int(user_id)}/{uuid.uuid4().hex}_{sanitized_name}"

    doc, stale_storage_path = reserve_document_upload(
        user_id=user_id,
        filename=sanitized_name,
        original_filename=os.path.basename(filename.strip()),
        storage_path=storage_path,
        file_size=int(file_size),
        stale_seconds=UPLOAD_INIT_STALE_SECONDS,
        token_ttl_seconds=UPLOAD_TOKEN_TTL_SECONDS,
    )

    if stale_storage_path:
        _remove_storage_object_with_retry(stale_storage_path)

    clear_retrieval_context(user_id)

    try:
        sb = get_supabase_client()
        signed = sb.storage.from_(SUPABASE_BUCKET).create_signed_upload_url(storage_path)
    except Exception as exc:
        delete_document_record(user_id, sanitized_name)
        LOGGER.warning("Failed to generate signed upload URL for user=%s: %s", user_id, type(exc).__name__)
        raise RuntimeError("Unable to initialize secure storage upload.") from exc

    return {
        "document": doc,
        "filename": doc["filename"],
        "original_filename": doc["original_filename"],
        "storage_path": storage_path,
        "signed_url": signed.get("signed_url") or signed.get("signedUrl"),
        "token": signed.get("token"),
        "expires_in_seconds": UPLOAD_TOKEN_TTL_SECONDS,
        "max_size_bytes": MAX_PDF_SIZE_BYTES,
    }


def complete_signed_upload(user_id: int, filename: str) -> Dict[str, Any]:
    """
    Idempotently verifies a directly-uploaded PDF in private Supabase Storage,
    validates ownership, size, signature, and processing bounds, stages text chunks,
    and executes the initial bounded indexing batch.
    """
    doc = get_user_document(user_id, filename)
    if not doc:
        raise FileNotFoundError("Document upload record not found.")

    expected_prefix = f"users/{int(user_id)}/"
    storage_path = doc.get("storage_path") or ""
    if (
        int(doc["user_id"]) != int(user_id)
        or not storage_path.startswith(expected_prefix)
        or ".." in storage_path
    ):
        raise PermissionError("Unauthorized access to document storage path.")

    current_status = doc.get("status")
    if current_status == "Deleting" or doc.get("delete_requested_at") is not None:
        raise FileNotFoundError("Document upload record not found.")

    if current_status == "Indexed":
        return doc

    if current_status == "Processing":
        return process_indexing_batch(user_id, filename)

    lease_owner = f"complete-{uuid.uuid4().hex}"
    claim = claim_document_processing(
        user_id=user_id,
        filename=filename,
        expected_statuses=["Uploading", "Failed"],
        new_status="Staging",
        lease_owner=lease_owner,
        lease_seconds=UPLOAD_PROCESSING_STALE_SECONDS,
    )
    reason = claim["reason"]
    if reason == "already_indexed" and claim["document"]:
        return claim["document"]
    if reason == "in_progress" and claim["document"]:
        return claim["document"]
    if reason in ("not_found", "deleting"):
        raise FileNotFoundError("Document upload record not found.")
    if not claim["claimed"] or not claim["document"]:
        refreshed = get_user_document(user_id, filename)
        if refreshed and refreshed.get("status") == "Processing":
            return process_indexing_batch(user_id, filename)
        if refreshed and refreshed.get("status") == "Indexed":
            return refreshed
        raise ValueError("Document upload is not in a completable state.")

    doc = claim["document"]
    doc_id = int(doc["id"])

    # Check storage download, distinguishing missing/expired files from transient outages
    try:
        pdf_bytes = _download_storage_object_with_retry(storage_path)
    except _StorageNotFoundError as exc:
        expires_at = _parse_iso_datetime(doc.get("upload_token_expires_at"))
        expired = bool(expires_at and datetime.now(timezone.utc) > expires_at)
        delete_document_record(user_id, filename)
        if expired:
            raise ValueError(
                "Signed upload link expired before file upload completed. Please upload the PDF again."
            ) from exc
        raise ValueError("Uploaded file not found in storage. Please upload the PDF again.") from exc
    except _StorageTransientError as exc:
        # Preserve document record & storage object so the user can retry completion safely
        finish_document_step(
            user_id=user_id,
            document_id=doc_id,
            lease_owner=lease_owner,
            status="Uploading",
            error_message="Temporary storage error while verifying upload. Please retry.",
        )
        raise RuntimeError(str(exc)) from exc

    actual_size = len(pdf_bytes) if pdf_bytes else 0

    def _reject_invalid_upload(error_msg: str) -> None:
        del_ok = _remove_storage_object_with_retry(storage_path)
        if del_ok:
            delete_document_record(user_id, filename)
        else:
            finish_document_step(
                user_id=user_id,
                document_id=doc_id,
                lease_owner=lease_owner,
                status="Failed",
                error_message=f"{error_msg} Storage cleanup is pending; please delete and retry.",
            )

    if actual_size == 0:
        del pdf_bytes
        _reject_invalid_upload("Uploaded PDF file is empty.")
        raise ValueError("Uploaded PDF file is empty.")

    if actual_size > MAX_PDF_SIZE_BYTES:
        del pdf_bytes
        _reject_invalid_upload("Uploaded PDF exceeds the 10 MB size limit.")
        raise ValueError("Uploaded PDF exceeds the 10 MB size limit.")

    if not is_valid_pdf_bytes(pdf_bytes):
        del pdf_bytes
        _reject_invalid_upload("Invalid PDF file signature. Please upload a valid PDF document.")
        raise ValueError("Invalid PDF file signature. Please upload a valid PDF document.")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
            tmp_file.write(pdf_bytes)
            tmp_path = tmp_file.name
        del pdf_bytes

        display_name = doc.get("original_filename") or filename
        pages = read_pdf(tmp_path, display_name=display_name)
        if not pages:
            raise ValueError("No readable text could be extracted from this PDF.")

        processor = DocumentProcessor()
        cleaned_pages = processor.clean_text_pages(pages)
        if not cleaned_pages:
            raise ValueError("No readable text content found after cleaning PDF pages.")

        chunks = split_text(cleaned_pages)
        if not chunks:
            raise ValueError("No text chunks could be created from this PDF.")
        if len(chunks) > MAX_PDF_CHUNKS:
            raise ValueError(
                f"PDF generates {len(chunks)} chunks, exceeding the maximum limit of {MAX_PDF_CHUNKS} chunks."
            )

    except (ProviderRateLimitError, ProviderTimeoutError) as exc:
        finish_document_step(
            user_id=user_id,
            document_id=doc_id,
            lease_owner=lease_owner,
            status="Failed",
            error_message=str(exc),
        )
        raise
    except Exception as exc:
        msg = str(exc) if isinstance(exc, ValueError) else "Unable to parse uploaded PDF."
        _reject_invalid_upload(msg)
        if isinstance(exc, ValueError):
            raise
        raise ValueError(msg) from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    if not is_document_active(user_id, doc_id):
        _remove_storage_object_with_retry(storage_path)
        raise FileNotFoundError("Document was deleted during upload processing.")

    staged_chunks = [
        {
            "chunk_index": idx,
            "text": chunk["text"],
            "page": int(chunk.get("page") or 1),
        }
        for idx, chunk in enumerate(chunks)
    ]

    upsert_document_chunks(doc_id, staged_chunks)
    clear_retrieval_context(user_id)

    updated = finish_document_step(
        user_id=user_id,
        document_id=doc_id,
        lease_owner=lease_owner,
        status="Processing",
        error_message=None,
        file_size=actual_size,
        total_chunks=len(staged_chunks),
        indexed_chunks=0,
        page_count=len(cleaned_pages),
    )
    if not updated:
        delete_document_chunks(doc_id)
        _remove_storage_object_with_retry(storage_path)
        raise FileNotFoundError("Document was deleted during upload processing.")

    return process_indexing_batch(user_id, filename)


def abort_signed_upload(user_id: int, filename: str) -> None:
    """
    Safely cleans up an aborted or failed upload prior to indexing.
    Preserves the tracking record if storage cleanup fails so no orphan PDF remains.
    """
    doc = get_user_document(user_id, filename)
    if not doc:
        return
    if int(doc["user_id"]) != int(user_id):
        return
    if doc.get("status") not in ("Uploading", "Failed"):
        return

    storage_path = doc.get("storage_path") or ""
    if storage_path and not storage_path.startswith(f"users/{int(user_id)}/"):
        raise PermissionError("Unauthorized access to document storage path.")

    if not _remove_storage_object_with_retry(storage_path):
        finish_document_step(
            user_id=user_id,
            document_id=int(doc["id"]),
            lease_owner=None,
            status="Failed",
            error_message="Storage cleanup failed during upload abort. Please delete to retry.",
        )
        raise RuntimeError("Failed to clean up storage object for aborted upload.")

    delete_document_record(user_id, filename)
