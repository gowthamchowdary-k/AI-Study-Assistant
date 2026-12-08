from __future__ import annotations

import re
from typing import Any, Dict, List

DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 100

_SENTENCE_END_RE = re.compile(r"(?<=[.!?。！？])\s+")


def _find_split_offset(
    window: str,
    min_split: int,
) -> int:
    """
    Finds the best natural split offset within `window` at or above `min_split`,
    preferring paragraph, newline, sentence, and word boundaries.
    Falls back to `len(window)` for long uninterrupted text.
    """
    # 1. Paragraph boundary (\n\n)
    idx = window.rfind("\n\n", min_split)
    if idx >= min_split:
        return idx

    # 2. Newline boundary (\n)
    idx = window.rfind("\n", min_split)
    if idx >= min_split:
        return idx

    # 3. Sentence boundary (punctuation followed by whitespace, keeping punctuation)
    best_sentence_end = -1
    for match in _SENTENCE_END_RE.finditer(window, min_split):
        best_sentence_end = match.start()
    if best_sentence_end >= min_split:
        return best_sentence_end

    # Also check CJK sentence endings that may not be followed by whitespace
    for mark in ("。", "？", "！"):
        idx = window.rfind(mark, min_split)
        if idx >= min_split and idx + 1 > min_split:
            return idx + 1

    # 4. Word boundary (any whitespace)
    for pos in range(len(window) - 1, min_split - 1, -1):
        if window[pos].isspace():
            return pos

    # 5. Uninterrupted text fallback
    return len(window)


def _compute_next_start(
    text: str,
    prev_start: int,
    chunk_end: int,
    chunk_overlap: int,
) -> int:
    """
    Computes the next chunk start index with target `chunk_overlap`, snapping to a
    word/newline boundary when available and always guaranteeing strict forward progress.
    """
    if chunk_overlap <= 0:
        next_pos = chunk_end
    else:
        raw_overlap_start = max(prev_start + 1, chunk_end - chunk_overlap)
        snapped = raw_overlap_start
        # Snap forward past partial leading word characters if whitespace exists nearby
        limit = chunk_end - max(1, min(20, chunk_overlap // 2))
        ws_pos = -1
        for pos in range(raw_overlap_start, max(raw_overlap_start, limit)):
            if text[pos].isspace():
                ws_pos = pos
                break
        if ws_pos != -1:
            snapped = ws_pos + 1
        next_pos = max(prev_start + 1, snapped)

    total_len = len(text)
    while next_pos < total_len and text[next_pos].isspace():
        next_pos += 1
    return next_pos


def split_plain_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> List[str]:
    """
    Native Python boundary-aware text splitter.
    Splits `text` into non-empty chunks of at most `chunk_size` characters
    with target overlap `chunk_overlap`, handling Unicode and uninterrupted text
    without empty chunks or infinite loops.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size.")

    cleaned = (text or "").strip()
    if not cleaned:
        return []

    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: List[str] = []
    pos = 0
    total_len = len(cleaned)
    min_split = max(chunk_overlap + 1, chunk_size // 3)
    if min_split >= chunk_size:
        min_split = max(1, chunk_size - 1)

    while pos < total_len:
        while pos < total_len and cleaned[pos].isspace():
            pos += 1
        if pos >= total_len:
            break

        if total_len - pos <= chunk_size:
            tail = cleaned[pos:].strip()
            if tail:
                chunks.append(tail)
            break

        window = cleaned[pos : pos + chunk_size]
        split_offset = _find_split_offset(window, min_split=min_split)
        if split_offset <= 0:
            split_offset = len(window)

        end = pos + split_offset
        piece = cleaned[pos:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total_len:
            break

        next_pos = _compute_next_start(cleaned, pos, end, chunk_overlap)
        if next_pos <= pos:
            next_pos = pos + 1
        pos = next_pos

    return chunks


def split_text(
    pages: List[Dict[str, Any]],
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> List[Dict[str, Any]]:
    """
    Splits every page into chunks while preserving
    filename, page number, and a stable chunk identifier.
    """
    chunks: List[Dict[str, Any]] = []

    for page in pages:
        split_chunks = split_plain_text(
            page.get("text") or "",
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

        for order, chunk in enumerate(split_chunks, start=1):
            chunk_id = f"{page['file']}::p{page['page']}::c{order}"

            chunks.append({
                "chunk_id": chunk_id,
                "text": chunk,
                "file": page["file"],
                "page": page["page"],
                "chapter": page.get("chapter"),
                "heading": page.get("heading"),
                "keywords": page.get("keywords", []),
                "summary": page.get("summary"),
                "similarity": 0.0,
            })

    return chunks
