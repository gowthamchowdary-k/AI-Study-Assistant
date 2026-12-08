from __future__ import annotations

import os
from threading import Lock
from supabase import Client, create_client

_client_lock = Lock()
_supabase_client: Client | None = None


def get_supabase_client() -> Client:
    """
    Returns a singleton Supabase client configured with the backend service key.
    Fails explicitly if required environment variables are missing; never falls back to SQLite.
    """
    global _supabase_client

    if _supabase_client is not None:
        return _supabase_client

    with _client_lock:
        if _supabase_client is not None:
            return _supabase_client

        url = os.getenv("SUPABASE_URL", "").strip()
        key = os.getenv("SUPABASE_KEY", "").strip()

        if not url or not key:
            raise RuntimeError(
                "Supabase configuration is missing. Set SUPABASE_URL and SUPABASE_KEY."
            )

        _supabase_client = create_client(url, key)
        return _supabase_client


def reset_supabase_client() -> None:
    """Resets the cached Supabase client (primarily for unit tests)."""
    global _supabase_client
    with _client_lock:
        _supabase_client = None
