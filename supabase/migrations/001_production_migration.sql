-- ============================================================================
-- AI Study Assistant - Non-Destructive Supabase Production Migration
-- Target: Existing 6-table schema (users, messages, context, sources, documents, document_chunks)
-- Safe to re-run (idempotent). Does NOT drop tables or delete existing data.
-- ============================================================================

-- 1. Ensure pgvector extension is enabled
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Add bounded indexing progress & file metadata columns to documents
ALTER TABLE public.documents
    ADD COLUMN IF NOT EXISTS file_size BIGINT,
    ADD COLUMN IF NOT EXISTS total_chunks INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS indexed_chunks INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS page_count INTEGER NOT NULL DEFAULT 0;

-- 3. Allow embedding to be NULL while chunks are staged for bounded batch indexing.
--    Document status will only transition to 'Indexed' once all chunks have embeddings.
ALTER TABLE public.document_chunks
    ALTER COLUMN embedding DROP NOT NULL;

-- 4. Performance & integrity indexes (NO HNSW/IVFFlat on vector(3072))
--    Single-PDF-per-user invariant enforced at database level:
CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_one_per_user
    ON public.documents (user_id);

--    Idempotent chunk staging per document:
CREATE UNIQUE INDEX IF NOT EXISTS idx_document_chunks_doc_chunk_idx
    ON public.document_chunks (document_id, chunk_index);

--    Fast per-user lookup for context, messages, and sources:
CREATE UNIQUE INDEX IF NOT EXISTS idx_context_user_id
    ON public.context (user_id);

CREATE INDEX IF NOT EXISTS idx_messages_user_id_id
    ON public.messages (user_id, id);

CREATE INDEX IF NOT EXISTS idx_sources_user_id
    ON public.sources (user_id);

-- 5. Exact user-scoped pgvector similarity search RPC (cosine distance <=>)
--    Never creates unsupported HNSW/IVFFlat indexes on vector(3072).
--    Only searches documents belonging to p_user_id whose status is 'Indexed'.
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
      AND dc.embedding IS NOT NULL
    ORDER BY dc.embedding <=> p_query_embedding ASC
    LIMIT GREATEST(1, LEAST(COALESCE(p_match_count, 10), 50));
$$;

-- 6. Least-privilege RPC permissions: backend service_role only
REVOKE ALL ON FUNCTION public.match_document_chunks(BIGINT, vector(3072), INT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.match_document_chunks(BIGINT, vector(3072), INT) FROM anon;
REVOKE ALL ON FUNCTION public.match_document_chunks(BIGINT, vector(3072), INT) FROM authenticated;
GRANT EXECUTE ON FUNCTION public.match_document_chunks(BIGINT, vector(3072), INT) TO service_role;

-- 7. Ensure RLS remains enabled on all application tables
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.context ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
