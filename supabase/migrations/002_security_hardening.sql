BEGIN;
SET LOCAL search_path = public, extensions;

-- ============================================================================
-- AI Study Assistant - Additive Security & Concurrency Hardening Migration
-- Prerequisite: 001_production_migration.sql (and 000_baseline_schema.sql for fresh DBs)
-- Safe to re-run (idempotent). Preserves all existing user and document data.
-- ============================================================================

-- 1. Persistent rate-limiting table (privacy-preserving HMAC bucket keys only)
CREATE TABLE IF NOT EXISTS public.rate_limits (
    bucket_key TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    window_start TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_rate_limits_expires_at
    ON public.rate_limits (expires_at);

ALTER TABLE public.rate_limits ENABLE ROW LEVEL SECURITY;

-- 2. Upload lifecycle coordination & context isolation columns
ALTER TABLE public.documents
    ADD COLUMN IF NOT EXISTS upload_token_expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS processing_started_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS processing_owner TEXT,
    ADD COLUMN IF NOT EXISTS delete_requested_at TIMESTAMPTZ;

ALTER TABLE public.context
    ADD COLUMN IF NOT EXISTS document_id BIGINT;

ALTER TABLE public.sources
    ADD COLUMN IF NOT EXISTS document_id BIGINT;

-- 3. Atomic persistent rate-limiting RPCs
CREATE OR REPLACE FUNCTION public.consume_rate_limit(
    p_bucket_key TEXT,
    p_scope TEXT,
    p_max_attempts INT,
    p_window_seconds INT,
    p_increment BOOLEAN DEFAULT TRUE
)
RETURNS TABLE (
    allowed BOOLEAN,
    current_count INT,
    retry_after_seconds INT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_now TIMESTAMPTZ := now();
    v_count INT;
    v_expires TIMESTAMPTZ;
BEGIN
    IF COALESCE(p_max_attempts, 0) <= 0 OR COALESCE(p_window_seconds, 0) <= 0 THEN
        RETURN QUERY SELECT TRUE, 0, 0;
        RETURN;
    END IF;

    -- Opportunistic bounded cleanup of stale expired rate-limit entries
    DELETE FROM public.rate_limits
    WHERE bucket_key IN (
        SELECT rl.bucket_key
        FROM public.rate_limits rl
        WHERE rl.expires_at < v_now - interval '1 hour'
        LIMIT 25
    );

    IF NOT COALESCE(p_increment, TRUE) THEN
        SELECT rl.attempt_count, rl.expires_at
        INTO v_count, v_expires
        FROM public.rate_limits rl
        WHERE rl.bucket_key = p_bucket_key;

        IF NOT FOUND OR v_expires <= v_now THEN
            RETURN QUERY SELECT TRUE, 0, 0;
            RETURN;
        END IF;

        IF v_count >= p_max_attempts THEN
            RETURN QUERY SELECT
                FALSE,
                v_count,
                GREATEST(1, CEIL(EXTRACT(EPOCH FROM (v_expires - v_now)))::INT);
            RETURN;
        END IF;

        RETURN QUERY SELECT TRUE, v_count, 0;
        RETURN;
    END IF;

    INSERT INTO public.rate_limits (
        bucket_key,
        scope,
        attempt_count,
        window_start,
        expires_at,
        updated_at
    )
    VALUES (
        p_bucket_key,
        p_scope,
        1,
        v_now,
        v_now + make_interval(secs => p_window_seconds),
        v_now
    )
    ON CONFLICT (bucket_key) DO UPDATE
    SET
        scope = EXCLUDED.scope,
        attempt_count = CASE
            WHEN public.rate_limits.expires_at <= v_now THEN 1
            ELSE LEAST(public.rate_limits.attempt_count + 1, p_max_attempts + 1)
        END,
        window_start = CASE
            WHEN public.rate_limits.expires_at <= v_now THEN v_now
            ELSE public.rate_limits.window_start
        END,
        expires_at = CASE
            WHEN public.rate_limits.expires_at <= v_now
                THEN v_now + make_interval(secs => p_window_seconds)
            ELSE public.rate_limits.expires_at
        END,
        updated_at = v_now
    RETURNING public.rate_limits.attempt_count, public.rate_limits.expires_at
    INTO v_count, v_expires;

    IF v_count > p_max_attempts THEN
        RETURN QUERY SELECT
            FALSE,
            v_count,
            GREATEST(1, CEIL(EXTRACT(EPOCH FROM (v_expires - v_now)))::INT);
    ELSE
        RETURN QUERY SELECT TRUE, v_count, 0;
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION public.reset_rate_limit(
    p_bucket_key TEXT
)
RETURNS VOID
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
    DELETE FROM public.rate_limits WHERE bucket_key = p_bucket_key;
$$;

CREATE OR REPLACE FUNCTION public.cleanup_expired_rate_limits()
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_deleted INT;
BEGIN
    DELETE FROM public.rate_limits
    WHERE expires_at < now();
    GET DIAGNOSTICS v_deleted = ROW_COUNT;
    RETURN v_deleted;
END;
$$;

-- 4. Atomic upload slot reservation (single-PDF-per-user + stale upload cleanup)
CREATE OR REPLACE FUNCTION public.reserve_document_upload(
    p_user_id BIGINT,
    p_filename TEXT,
    p_original_filename TEXT,
    p_storage_path TEXT,
    p_file_size BIGINT,
    p_stale_seconds INT DEFAULT 300,
    p_upload_token_expires_at TIMESTAMPTZ DEFAULT NULL
)
RETURNS TABLE (
    conflict BOOLEAN,
    document_id BIGINT,
    stale_storage_path TEXT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_now TIMESTAMPTZ := now();
    v_existing RECORD;
    v_stale_path TEXT := NULL;
    v_new_id BIGINT;
BEGIN
    SELECT d.id, d.status, d.storage_path, d.created_at, d.delete_requested_at, d.upload_token_expires_at
    INTO v_existing
    FROM public.documents d
    WHERE d.user_id = p_user_id
    FOR UPDATE;

    IF FOUND THEN
        IF v_existing.status = 'Uploading'
           AND v_existing.delete_requested_at IS NULL
           AND COALESCE(v_existing.upload_token_expires_at, v_existing.created_at + interval '2 hours') <= v_now
           AND v_existing.created_at <= v_now - make_interval(secs => GREATEST(1, COALESCE(p_stale_seconds, 300)))
        THEN
            v_stale_path := v_existing.storage_path;
            DELETE FROM public.documents WHERE id = v_existing.id;
        ELSE
            RETURN QUERY SELECT TRUE, v_existing.id, NULL::TEXT;
            RETURN;
        END IF;
    END IF;

    INSERT INTO public.documents (
        user_id,
        filename,
        original_filename,
        storage_path,
        status,
        error_message,
        file_size,
        total_chunks,
        indexed_chunks,
        page_count,
        upload_token_expires_at,
        updated_at
    )
    VALUES (
        p_user_id,
        p_filename,
        p_original_filename,
        p_storage_path,
        'Uploading',
        NULL,
        p_file_size,
        0,
        0,
        0,
        p_upload_token_expires_at,
        v_now
    )
    RETURNING id INTO v_new_id;

    RETURN QUERY SELECT FALSE, v_new_id, v_stale_path;
END;
$$;

-- 5. Atomic processing lease acquisition (prevents duplicate chunk creation & concurrent indexing)
CREATE OR REPLACE FUNCTION public.claim_document_processing(
    p_user_id BIGINT,
    p_filename TEXT,
    p_expected_statuses TEXT[],
    p_new_status TEXT,
    p_lease_owner TEXT,
    p_lease_seconds INT DEFAULT 180
)
RETURNS TABLE (
    claimed BOOLEAN,
    reason TEXT,
    document_id BIGINT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_now TIMESTAMPTZ := now();
    v_doc RECORD;
BEGIN
    SELECT
        d.id,
        d.status,
        d.processing_started_at,
        d.processing_owner,
        d.delete_requested_at
    INTO v_doc
    FROM public.documents d
    WHERE d.user_id = p_user_id
      AND d.filename = p_filename
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN QUERY SELECT FALSE, 'not_found'::TEXT, NULL::BIGINT;
        RETURN;
    END IF;

    IF v_doc.status = 'Deleting' OR v_doc.delete_requested_at IS NOT NULL THEN
        RETURN QUERY SELECT FALSE, 'deleting'::TEXT, v_doc.id;
        RETURN;
    END IF;

    IF v_doc.status = 'Indexed' THEN
        RETURN QUERY SELECT FALSE, 'already_indexed'::TEXT, v_doc.id;
        RETURN;
    END IF;

    IF v_doc.processing_started_at IS NOT NULL
       AND v_doc.processing_started_at > v_now - make_interval(secs => GREATEST(1, COALESCE(p_lease_seconds, 180)))
       AND v_doc.processing_owner IS NOT NULL
       AND v_doc.processing_owner <> p_lease_owner
    THEN
        RETURN QUERY SELECT FALSE, 'in_progress'::TEXT, v_doc.id;
        RETURN;
    END IF;

    IF NOT (v_doc.status = ANY(p_expected_statuses)) THEN
        RETURN QUERY SELECT FALSE, 'invalid_status'::TEXT, v_doc.id;
        RETURN;
    END IF;

    UPDATE public.documents
    SET
        status = p_new_status,
        error_message = NULL,
        processing_started_at = v_now,
        processing_owner = p_lease_owner,
        updated_at = v_now
    WHERE id = v_doc.id;

    RETURN QUERY SELECT TRUE, 'claimed'::TEXT, v_doc.id;
END;
$$;

-- 6. Atomic status update & lease release guarded against concurrent deletion
CREATE OR REPLACE FUNCTION public.finish_document_step(
    p_user_id BIGINT,
    p_document_id BIGINT,
    p_lease_owner TEXT,
    p_status TEXT,
    p_error_message TEXT DEFAULT NULL,
    p_file_size BIGINT DEFAULT NULL,
    p_total_chunks INT DEFAULT NULL,
    p_indexed_chunks INT DEFAULT NULL,
    p_page_count INT DEFAULT NULL
)
RETURNS TABLE (
    updated BOOLEAN
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_now TIMESTAMPTZ := now();
    v_rows INT;
BEGIN
    UPDATE public.documents
    SET
        status = p_status,
        error_message = p_error_message,
        file_size = COALESCE(p_file_size, file_size),
        total_chunks = COALESCE(p_total_chunks, total_chunks),
        indexed_chunks = COALESCE(p_indexed_chunks, indexed_chunks),
        page_count = COALESCE(p_page_count, page_count),
        processing_started_at = NULL,
        processing_owner = NULL,
        updated_at = v_now
    WHERE id = p_document_id
      AND user_id = p_user_id
      AND status <> 'Deleting'
      AND delete_requested_at IS NULL
      AND (
          p_lease_owner IS NULL
          OR processing_owner IS NULL
          OR processing_owner = p_lease_owner
      );

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN QUERY SELECT (v_rows > 0);
END;
$$;

-- 7. Atomic deletion coordination (prevents delete vs indexing races & orphaned context)
CREATE OR REPLACE FUNCTION public.mark_document_deleting(
    p_user_id BIGINT,
    p_filename TEXT
)
RETURNS TABLE (
    document_id BIGINT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_now TIMESTAMPTZ := now();
    v_doc_id BIGINT;
BEGIN
    UPDATE public.documents
    SET
        status = 'Deleting',
        delete_requested_at = COALESCE(delete_requested_at, v_now),
        processing_started_at = NULL,
        processing_owner = NULL,
        updated_at = v_now
    WHERE user_id = p_user_id
      AND filename = p_filename
    RETURNING id INTO v_doc_id;

    IF v_doc_id IS NOT NULL THEN
        RETURN QUERY SELECT v_doc_id;
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION public.finalize_document_deletion(
    p_user_id BIGINT,
    p_document_id BIGINT
)
RETURNS TABLE (
    deleted BOOLEAN
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_rows INT;
BEGIN
    PERFORM 1 FROM public.documents
    WHERE id = p_document_id
      AND user_id = p_user_id
      AND status = 'Deleting'
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN QUERY SELECT FALSE;
        RETURN;
    END IF;

    DELETE FROM public.document_chunks WHERE document_id = p_document_id;
    DELETE FROM public.context WHERE user_id = p_user_id;
    DELETE FROM public.sources WHERE user_id = p_user_id;
    DELETE FROM public.documents WHERE id = p_document_id AND user_id = p_user_id;

    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN QUERY SELECT (v_rows > 0);
END;
$$;

-- 8. Harden match_document_chunks to also exclude documents marked for deletion
CREATE OR REPLACE FUNCTION public.match_document_chunks(
    p_user_id BIGINT,
    p_query_embedding vector(3072),
    p_match_count INT DEFAULT 10
)
RETURNS TABLE (
    id BIGINT,
    document_id BIGINT,
    chunk_index INT,
    content TEXT,
    page_number INT,
    filename TEXT,
    original_filename TEXT,
    distance FLOAT
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, extensions
AS $$
    SELECT
        dc.id,
        dc.document_id,
        dc.chunk_index,
        dc.content,
        dc.page_number,
        d.filename,
        d.original_filename,
        (dc.embedding <=> p_query_embedding)::float AS distance
    FROM public.document_chunks dc
    INNER JOIN public.documents d ON d.id = dc.document_id
    WHERE d.user_id = p_user_id
      AND d.status = 'Indexed'
      AND d.delete_requested_at IS NULL
      AND dc.embedding IS NOT NULL
    ORDER BY dc.embedding <=> p_query_embedding ASC
    LIMIT GREATEST(1, LEAST(COALESCE(p_match_count, 10), 50));
$$;

-- 9. Least-privilege permissions: service_role ONLY for all security RPCs
REVOKE ALL ON FUNCTION public.consume_rate_limit(TEXT, TEXT, INT, INT, BOOLEAN) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.consume_rate_limit(TEXT, TEXT, INT, INT, BOOLEAN) TO service_role;

REVOKE ALL ON FUNCTION public.reset_rate_limit(TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reset_rate_limit(TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.cleanup_expired_rate_limits() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.cleanup_expired_rate_limits() TO service_role;

REVOKE ALL ON FUNCTION public.reserve_document_upload(BIGINT, TEXT, TEXT, TEXT, BIGINT, INT, TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reserve_document_upload(BIGINT, TEXT, TEXT, TEXT, BIGINT, INT, TIMESTAMPTZ) TO service_role;

REVOKE ALL ON FUNCTION public.claim_document_processing(BIGINT, TEXT, TEXT[], TEXT, TEXT, INT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_document_processing(BIGINT, TEXT, TEXT[], TEXT, TEXT, INT) TO service_role;

REVOKE ALL ON FUNCTION public.finish_document_step(BIGINT, BIGINT, TEXT, TEXT, TEXT, BIGINT, INT, INT, INT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finish_document_step(BIGINT, BIGINT, TEXT, TEXT, TEXT, BIGINT, INT, INT, INT) TO service_role;

REVOKE ALL ON FUNCTION public.mark_document_deleting(BIGINT, TEXT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mark_document_deleting(BIGINT, TEXT) TO service_role;

REVOKE ALL ON FUNCTION public.finalize_document_deletion(BIGINT, BIGINT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_document_deletion(BIGINT, BIGINT) TO service_role;

REVOKE ALL ON FUNCTION public.match_document_chunks(BIGINT, vector(3072), INT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.match_document_chunks(BIGINT, vector(3072), INT) TO service_role;

COMMIT;
