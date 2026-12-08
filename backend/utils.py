"""
Common utility functions used throughout the backend.
"""

from __future__ import annotations

import os
import re
from werkzeug.utils import secure_filename

from config import ALLOWED_MIME_TYPE, MAX_PDF_SIZE_BYTES

# -------------------------------------------------------
# Follow-up & Small-Talk Detection
# -------------------------------------------------------

_EXPLICIT_FOLLOW_UP_PHRASES = (
    "tell me more",
    "explain more",
    "more details",
    "more detail",
    "give an example",
    "give me an example",
    "elaborate on",
    "go deeper",
    "what about that",
    "what does that mean",
    "based on that",
    "from the above",
    "simplify that",
    "simplify this",
    "in simple terms",
    "explain that",
    "explain this",
    "explain it",
)

_ANAPHORIC_PRONOUNS = {"it", "this", "that", "these", "those", "they", "them"}

_CONTINUATION_WORDS = {
    "more",
    "again",
    "continue",
    "explain",
    "elaborate",
    "describe",
    "details",
    "detail",
    "simple",
    "simplify",
    "clarify",
    "example",
    "examples",
    "why",
    "how",
}

_STOP_WORDS = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "do",
    "does",
    "did",
    "can",
    "could",
    "would",
    "should",
    "please",
    "me",
    "to",
    "of",
    "in",
    "on",
    "for",
    "about",
    "give",
    "tell",
    "what",
    "which",
    "who",
}


def is_follow_up(question: str) -> bool:
    """
    Returns True only when the query is genuinely continuing the previous turn
    (e.g., "Explain more", "Give an example", "Why?", "Elaborate on that"),
    without misclassifying standalone questions like "Explain quantum computing"
    or "How does DNS work?".
    """
    cleaned = re.sub(r"\s+", " ", (question or "").strip().lower())
    if not cleaned:
        return False

    if any(phrase in cleaned for phrase in _EXPLICIT_FOLLOW_UP_PHRASES):
        return True

    words = re.findall(r"\b\w+\b", cleaned)
    if not words or len(words) > 5:
        return False

    word_set = set(words)
    if word_set.intersection(_ANAPHORIC_PRONOUNS) and word_set.intersection(_CONTINUATION_WORDS | _STOP_WORDS):
        # Short query referencing "it/this/that" + continuation/question words
        non_meta = word_set - _ANAPHORIC_PRONOUNS - _CONTINUATION_WORDS - _STOP_WORDS
        return len(non_meta) == 0

    # Pure short continuation like "Why?", "How?", "Continue", "More examples"
    non_meta = word_set - _CONTINUATION_WORDS - _STOP_WORDS
    return len(non_meta) == 0 and bool(word_set.intersection(_CONTINUATION_WORDS))


# -------------------------------------------------------
# Greeting & Small-Talk Detection
# -------------------------------------------------------

GREETINGS = {
    "hi",
    "hello",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
}

SMALL_TALK = {
    "thanks",
    "thank you",
    "thank you!",
    "ok",
    "okay",
    "bye",
    "goodbye",
    "who are you",
    "what can you do",
}


def is_greeting(question: str) -> bool:
    cleaned = re.sub(r"[!.,?]+$", "", (question or "").lower().strip())
    return cleaned in GREETINGS


def is_conversational_smalltalk(question: str) -> bool:
    cleaned = re.sub(r"[!.,?]+$", "", (question or "").lower().strip())
    return cleaned in GREETINGS or cleaned in SMALL_TALK


# -------------------------------------------------------
# PDF Validation & Sanitization
# -------------------------------------------------------

ALLOWED_EXTENSIONS = {".pdf"}


def allowed_file(filename: str) -> bool:
    if not filename:
        return False
    ext = os.path.splitext(filename)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def clean_filename(filename: str) -> str:
    return secure_filename(filename or "")


def is_valid_pdf_bytes(data: bytes) -> bool:
    """Validates non-empty PDF payload within size limits and with a %PDF- header."""
    if not data or len(data) > MAX_PDF_SIZE_BYTES:
        return False
    header = data[:1024].lstrip()
    return header.startswith(b"%PDF-")


def validate_pdf_upload_metadata(
    filename: str,
    file_size: int | None,
    mime_type: str | None = None,
) -> str:
    """
    Validates PDF filename, MIME type, and file size before issuing a signed upload URL.
    Returns the sanitized filename.
    """
    if not filename or not str(filename).strip():
        raise ValueError("No PDF file selected.")

    if not allowed_file(filename):
        raise ValueError("Unsupported file format. Only PDF files (.pdf) are allowed.")

    if mime_type is not None:
        normalized_mime = str(mime_type).split(";", 1)[0].strip().lower()
        if normalized_mime and normalized_mime != ALLOWED_MIME_TYPE:
            raise ValueError("Invalid MIME type. Only application/pdf files are allowed.")

    if file_size is None:
        raise ValueError("File size is required.")

    try:
        size_int = int(file_size)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid file size.") from exc

    if size_int <= 0:
        raise ValueError("Uploaded PDF file cannot be empty.")

    if size_int > MAX_PDF_SIZE_BYTES:
        raise ValueError("Maximum PDF size is 10 MB.")

    cleaned = clean_filename(filename)
    if not cleaned or not allowed_file(cleaned):
        cleaned = "document.pdf"

    return cleaned
