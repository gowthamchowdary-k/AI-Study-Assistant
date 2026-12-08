from __future__ import annotations

import logging
import os
from contextlib import nullcontext
from threading import Lock
from typing import Any, Dict, List

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pypdf import PdfReader

try:
    from pypdf._configuration import apply_configuration as _pypdf_apply_configuration
except ImportError:
    _pypdf_apply_configuration = None

from config import (
    GEMINI_API_KEY,
    GEMINI_EMBEDDING_TIMEOUT_MS,
    GEMINI_MODEL,
    MAX_PDF_EXTRACTED_CHARS,
    MAX_PDF_PAGES,
)
from providers.base_provider import ProviderRateLimitError, ProviderTimeoutError

LOGGER = logging.getLogger(__name__)

# Tighter pypdf decompression & work bounds to mitigate PDF zip-bomb resource exhaustion
_MAX_DECOMPRESSED_STREAM_BYTES = 25_000_000


def _bounded_pdf_context():
    if _pypdf_apply_configuration is None:
        return nullcontext()
    return _pypdf_apply_configuration(
        maximum_declared_stream_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        array_based_stream_maximum_output_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        jbig2_maximum_output_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        lzw_maximum_output_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        run_length_maximum_output_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        zlib_maximum_output_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        brotli_maximum_output_length=_MAX_DECOMPRESSED_STREAM_BYTES,
        image_maximum_buffer_size=_MAX_DECOMPRESSED_STREAM_BYTES,
        stream_decoding_work_maximum_length=100_000_000,
    )

_client_lock = Lock()
_genai_client: genai.Client | None = None


def get_genai_client() -> genai.Client:
    """
    Returns a cached Gemini API client configured with explicit HTTP timeouts
    and SDK auto-retries disabled (single-layer bounded retries happen at call sites).
    """
    global _genai_client
    if _genai_client is not None:
        return _genai_client

    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is not set in environment.")

    with _client_lock:
        if _genai_client is None:
            _genai_client = genai.Client(
                api_key=GEMINI_API_KEY,
                http_options=types.HttpOptions(
                    timeout=GEMINI_EMBEDDING_TIMEOUT_MS,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        return _genai_client


def read_pdf(file_path: str, display_name: str | None = None) -> List[Dict[str, Any]]:
    """
    Reads a PDF page by page within configurable page and extracted-character bounds.
    Rejects encrypted, empty, oversized, or malformed PDFs safely.
    Falls back to Gemini PDF OCR if no selectable text is extracted.
    """
    pages: List[Dict[str, Any]] = []
    file_name = display_name or os.path.basename(file_path)

    try:
        with _bounded_pdf_context():
            reader = PdfReader(file_path)
            if reader.is_encrypted:
                raise ValueError("Encrypted or password-protected PDFs are not supported.")

            page_count = len(reader.pages)
            if page_count == 0:
                raise ValueError("The uploaded PDF contains no pages.")

            if page_count > MAX_PDF_PAGES:
                raise ValueError(
                    f"PDF exceeds the maximum allowed limit of {MAX_PDF_PAGES} pages."
                )

            total_chars = 0
            for page_number, page in enumerate(reader.pages, start=1):
                extracted = page.extract_text()
                if extracted and extracted.strip():
                    total_chars += len(extracted)
                    if total_chars > MAX_PDF_EXTRACTED_CHARS:
                        raise ValueError(
                            f"Extracted PDF text exceeds the maximum allowed limit of {MAX_PDF_EXTRACTED_CHARS:,} characters."
                        )
                    pages.append({
                        "file": file_name,
                        "page": page_number,
                        "text": extracted,
                    })
    except ValueError:
        raise
    except MemoryError as exc:
        LOGGER.warning("pypdf memory limit exceeded for %s", file_name)
        raise ValueError("The uploaded PDF is too complex to process safely.") from exc
    except Exception as exc:
        LOGGER.warning("pypdf extraction failed for %s: %s", file_name, type(exc).__name__)
        raise ValueError("The uploaded file is corrupted or not a readable PDF.") from exc

    # Fall back to Gemini PDF OCR only if no selectable text was found (e.g. scanned PDF)
    if not pages:
        if not GEMINI_API_KEY:
            raise ValueError(
                "No selectable text was found in the PDF, and GEMINI_API_KEY is not configured for OCR."
            )

        with open(file_path, "rb") as f:
            pdf_bytes = f.read()

        try:
            client = get_genai_client()
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=[
                    types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                    "Extract all text from this PDF document verbatim. Return it page-by-page or section-by-section. Do not summarize, explain, or edit the content.",
                ],
                config=types.GenerateContentConfig(
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    http_options=types.HttpOptions(
                        timeout=30000,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                ),
            )
            text = response.text or ""
            if len(text) > MAX_PDF_EXTRACTED_CHARS:
                raise ValueError(
                    f"Extracted PDF text exceeds the maximum allowed limit of {MAX_PDF_EXTRACTED_CHARS:,} characters."
                )
            if text.strip():
                pages.append({
                    "file": file_name,
                    "page": 1,
                    "text": text,
                })
        except ValueError:
            raise
        except genai_errors.APIError as ocr_err:
            LOGGER.warning("Gemini PDF OCR failed for %s: %s", file_name, type(ocr_err).__name__)
            if getattr(ocr_err, "code", None) == 429:
                raise ProviderRateLimitError(
                    "AI provider rate limit reached during PDF OCR. Please try again shortly."
                ) from ocr_err
            raise RuntimeError("Failed to extract text from scanned PDF.") from ocr_err
        except TimeoutError as ocr_err:
            LOGGER.warning("Gemini PDF OCR timed out for %s", file_name)
            raise ProviderTimeoutError("PDF OCR timed out. Please try again.") from ocr_err
        except Exception as ocr_err:
            LOGGER.warning("Gemini PDF OCR failed for %s: %s", file_name, type(ocr_err).__name__)
            raise RuntimeError("Failed to extract text from scanned PDF.") from ocr_err

    return pages


def read_document(file_path: str, display_name: str | None = None) -> List[Dict[str, Any]]:
    """Unified entrypoint to read supported PDF documents."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return read_pdf(file_path, display_name=display_name)
    raise ValueError("Only PDF documents are supported.")
