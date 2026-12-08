from __future__ import annotations

from typing import List, Optional, Tuple

from supabase_client import get_supabase_client


# -------------------------------
# Chat Messages
# -------------------------------

def add_user_message(message: str, user_id: int) -> None:
    sb = get_supabase_client()
    sb.table("messages").insert(
        {
            "user_id": int(user_id),
            "role": "user",
            "content": message,
        }
    ).execute()


def add_ai_message(message: str, user_id: int) -> None:
    sb = get_supabase_client()
    sb.table("messages").insert(
        {
            "user_id": int(user_id),
            "role": "assistant",
            "content": message,
        }
    ).execute()


def get_history(user_id: int) -> List[dict]:
    sb = get_supabase_client()
    response = (
        sb.table("messages")
        .select("role, content")
        .eq("user_id", int(user_id))
        .order("id", desc=False)
        .execute()
    )
    return [
        {"role": row["role"], "content": row["content"]}
        for row in (response.data or [])
    ]


# -------------------------------
# Retrieval Context & Sources
# -------------------------------

def save_context(
    context: str,
    user_id: int,
    sources: Optional[List[str]] = None,
    document_id: Optional[int] = None,
) -> None:
    sb = get_supabase_client()
    uid = int(user_id)

    sb.table("context").delete().eq("user_id", uid).execute()
    if context:
        ctx_row = {"user_id": uid, "content": context}
        if document_id is not None:
            ctx_row["document_id"] = int(document_id)
        sb.table("context").insert(ctx_row).execute()

    sb.table("sources").delete().eq("user_id", uid).execute()
    if sources:
        rows = []
        for src in sources:
            row = {"user_id": uid, "filename": src}
            if document_id is not None:
                row["document_id"] = int(document_id)
            rows.append(row)
        sb.table("sources").insert(rows).execute()


def get_context_with_doc(user_id: int) -> Tuple[str, Optional[int]]:
    """Returns (content, document_id) for the active retrieval context."""
    sb = get_supabase_client()
    response = (
        sb.table("context")
        .select("content, document_id")
        .eq("user_id", int(user_id))
        .limit(1)
        .execute()
    )
    if response.data:
        row = response.data[0]
        doc_id = row.get("document_id")
        return row.get("content") or "", (int(doc_id) if doc_id is not None else None)
    return "", None


def get_context(user_id: int) -> str:
    content, _ = get_context_with_doc(user_id)
    return content


def get_sources(user_id: int) -> List[str]:
    sb = get_supabase_client()
    response = (
        sb.table("sources")
        .select("filename")
        .eq("user_id", int(user_id))
        .order("id", desc=False)
        .execute()
    )
    return [row["filename"] for row in (response.data or [])]


def clear_retrieval_context(user_id: int) -> None:
    """
    Clears active document retrieval context and sources for user_id
    while preserving chat message history.
    """
    sb = get_supabase_client()
    uid = int(user_id)
    sb.table("context").delete().eq("user_id", uid).execute()
    sb.table("sources").delete().eq("user_id", uid).execute()


# -------------------------------
# Clear Memory
# -------------------------------

def clear_memory(user_id: int) -> None:
    sb = get_supabase_client()
    uid = int(user_id)
    sb.table("messages").delete().eq("user_id", uid).execute()
    sb.table("context").delete().eq("user_id", uid).execute()
    sb.table("sources").delete().eq("user_id", uid).execute()
