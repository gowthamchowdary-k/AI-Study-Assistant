import os
import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import MagicMock, patch

import jwt
import numpy as np
from google.genai import errors as genai_errors
from pypdf import PdfWriter
from werkzeug.security import generate_password_hash

os.environ.setdefault("JWT_SECRET_KEY", "test-only-super-secret-jwt-key-with-at-least-32-chars")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")

import app as backend_app
import auth
import memory
import rate_limiter
import supabase_client
from config import EMBEDDING_DIMENSIONS, SUPABASE_BUCKET
from providers.base_provider import ProviderRateLimitError
from providers.gemini_provider import GeminiProvider
from services.document_service import delete_document
from services.rag_service import process_indexing_batch
from services.upload_service import abort_signed_upload, complete_signed_upload, init_signed_upload
from tests.fake_supabase import FakeSupabaseClient


def _make_pdf_with_pages(page_texts: list[str]) -> bytes:
    """Builds a minimal valid multi-page PDF using hand-crafted PDF objects."""
    objects = []
    # 1: Catalog, 2: Pages
    page_refs = " ".join(f"{3 + i * 2} 0 R" for i in range(len(page_texts)))
    objects.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    objects.append(f"2 0 obj << /Type /Pages /Kids [{page_refs}] /Count {len(page_texts)} >> endobj\n".encode("ascii"))

    font_obj_num = 3 + len(page_texts) * 2
    for idx, text in enumerate(page_texts):
        page_num = 3 + idx * 2
        content_num = page_num + 1
        safe = text.replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1", errors="replace")
        objects.append(
            f"{page_num} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_num} 0 R /Resources << /Font << /F1 {font_obj_num} 0 R >> >> >> endobj\n".encode("ascii")
        )
        objects.append(
            f"{content_num} 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
            + stream
            + b"\nendstream endobj\n"
        )

    objects.append(f"{font_obj_num} 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n".encode("ascii"))

    body = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)
    xref_start = len(body)
    body.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode("ascii")
    )
    return bytes(body)


def _basis_vec(index: int) -> list[float]:
    vec = [0.0] * EMBEDDING_DIMENSIONS
    vec[index] = 1.0
    return vec


class SecurityAndLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.fake_sb = FakeSupabaseClient()
        self.patches = [
            patch.object(supabase_client, "_supabase_client", self.fake_sb),
            patch("database.get_supabase_client", return_value=self.fake_sb),
            patch("memory.get_supabase_client", return_value=self.fake_sb),
            patch("services.upload_service.get_supabase_client", return_value=self.fake_sb),
            patch("services.document_service.get_supabase_client", return_value=self.fake_sb),
        ]
        for p in self.patches:
            p.start()

        self.flask_app = backend_app.create_app()
        self.client = self.flask_app.test_client()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _register(self, email: str, password: str = "StrongPass123!"):
        res = self.client.post("/api/auth/register", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        return data["token"], data["user"]["id"]

    # ------------------------------------------------------------------
    # 1. Credential Validation, Legacy Compatibility & JWT Validation
    # ------------------------------------------------------------------
    def test_credential_validation_and_legacy_login_compatibility(self):
        # < 12 chars rejected for new registration
        r_short = self.client.post("/api/auth/register", json={"email": "new@example.com", "password": "Short11char"})
        self.assertEqual(r_short.status_code, 400)
        self.assertIn("12 characters", r_short.get_json()["error"])

        # > 128 chars rejected
        r_long = self.client.post("/api/auth/register", json={"email": "new@example.com", "password": "A" * 129})
        self.assertEqual(r_long.status_code, 400)

        # > 254 char email rejected
        long_email = ("a" * 245) + "@example.com"
        r_email = self.client.post("/api/auth/register", json={"email": long_email, "password": "StrongPass123!"})
        self.assertEqual(r_email.status_code, 400)

        # Non-string / malformed types rejected
        r_type = self.client.post("/api/auth/register", json={"email": ["bad"], "password": "StrongPass123!"})
        self.assertEqual(r_type.status_code, 400)

        # Legacy existing account with 6-char password hash remains compatible for login
        self.fake_sb.table("users").insert({
            "email": "legacy@example.com",
            "password_hash": generate_password_hash("leg6pw"),
        }).execute()
        r_legacy = self.client.post("/api/auth/login", json={"email": "legacy@example.com", "password": "leg6pw"})
        self.assertEqual(r_legacy.status_code, 200)
        self.assertTrue(r_legacy.get_json()["token"])

        # Generic error on missing user vs wrong password, and timing equalization runs dummy check
        with patch("routes.auth_routes.check_password_hash", return_value=False) as mock_chk:
            r_missing = self.client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "WrongPassword123"})
            self.assertEqual(r_missing.status_code, 401)
            self.assertEqual(r_missing.get_json()["error"], "Invalid email or password.")
            self.assertEqual(mock_chk.call_count, 1)

            r_wrong = self.client.post("/api/auth/login", json={"email": "legacy@example.com", "password": "WrongPassword123"})
            self.assertEqual(r_wrong.status_code, 401)
            self.assertEqual(r_wrong.get_json()["error"], "Invalid email or password.")
            self.assertEqual(mock_chk.call_count, 2)

    def test_jwt_positive_integer_subject_and_secret_validation(self):
        secret = os.environ["JWT_SECRET_KEY"]
        for bad_sub in ("0", "-5", "not-an-int", "", None, True):
            payload = {"iat": 1000, "exp": 9999999999}
            if bad_sub is not None:
                payload["sub"] = bad_sub
            bad_tok = jwt.encode(payload, secret, algorithm="HS256")
            resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad_tok}"})
            self.assertEqual(resp.status_code, 401)

        with self.assertRaises(ValueError):
            auth.generate_token(0)
        with self.assertRaises(ValueError):
            auth.generate_token(True)  # type: ignore[arg-type]

        # Production rejects low-entropy or placeholder secrets
        with patch.object(auth, "IS_PRODUCTION", True):
            with patch.dict(os.environ, {"JWT_SECRET_KEY": "a" * 40}):
                with self.assertRaises(RuntimeError):
                    auth.get_jwt_secret()
            with patch.dict(os.environ, {"JWT_SECRET_KEY": "replace_with_a_secure_random_secret_at_least_32_characters_long"}):
                with self.assertRaises(RuntimeError):
                    auth.get_jwt_secret()

    # ------------------------------------------------------------------
    # 2. Persistent Authentication Rate Limiting & Trusted IP Handling
    # ------------------------------------------------------------------
    def test_auth_rate_limiting_account_ip_expiry_and_fail_safe(self):
        self._register("target@example.com", "StrongPass123!")

        # 5 failed attempts allowed (returning 401), 6th triggers 429 + Retry-After
        for _ in range(5):
            r = self.client.post("/api/auth/login", json={"email": "target@example.com", "password": "WrongPassword123!"})
            self.assertEqual(r.status_code, 401)

        blocked = self.client.post("/api/auth/login", json={"email": "target@example.com", "password": "StrongPass123!"})
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)

        # Privacy check: raw email and IP must NOT appear in rate_limits table
        serialized = str(self.fake_sb.tables["rate_limits"])
        self.assertNotIn("target@example.com", serialized)
        self.assertNotIn("127.0.0.1", serialized)

        # Window expiration unlocks the account automatically (no permanent lockout)
        future = datetime.now(timezone.utc) + timedelta(minutes=16)
        self.fake_sb.now_fn = lambda: future
        unlocked = self.client.post("/api/auth/login", json={"email": "target@example.com", "password": "StrongPass123!"})
        self.assertEqual(unlocked.status_code, 200)

        # Registration IP limit (patched to 3; target@example.com already used 1)
        with patch("routes.auth_routes.AUTH_REGISTER_IP_MAX_ATTEMPTS", 3):
            r1 = self.client.post("/api/auth/register", json={"email": "reg1@example.com", "password": "StrongPass123!"})
            r2 = self.client.post("/api/auth/register", json={"email": "reg2@example.com", "password": "StrongPass123!"})
            r3 = self.client.post("/api/auth/register", json={"email": "reg3@example.com", "password": "StrongPass123!"})
            self.assertEqual(r1.status_code, 201)
            self.assertEqual(r2.status_code, 201)
            self.assertEqual(r3.status_code, 429)
            self.assertIn("Retry-After", r3.headers)

        # Fail safely (503) when rate-limit storage is unavailable
        self.fake_sb.fail_rate_limit_rpc = True
        r_down = self.client.post("/api/auth/login", json={"email": "target@example.com", "password": "StrongPass123!"})
        self.assertEqual(r_down.status_code, 503)

    def test_trusted_client_ip_ignores_untrusted_forwarding_headers(self):
        with self.flask_app.test_request_context(
            "/api/auth/login",
            headers={"X-Forwarded-For": "203.0.113.99"},
            environ_base={"REMOTE_ADDR": "198.51.100.10"},
        ):
            with patch.object(rate_limiter, "IS_VERCEL", False), patch.object(rate_limiter, "TRUST_PROXY_HEADERS", False):
                self.assertEqual(rate_limiter.get_client_ip(), "198.51.100.10")

        with self.flask_app.test_request_context(
            "/api/auth/login",
            headers={
                "X-Forwarded-For": "203.0.113.99",
                "x-vercel-forwarded-for": "192.0.2.50",
            },
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
        ):
            with patch.object(rate_limiter, "IS_VERCEL", True):
                self.assertEqual(rate_limiter.get_client_ip(), "192.0.2.50")

    # ------------------------------------------------------------------
    # 3. Signed Upload Concurrency, Storage Failure & Deletion Reliability
    # ------------------------------------------------------------------
    @patch("services.rag_service.create_embeddings")
    def test_upload_lifecycle_idempotency_concurrency_and_storage_failures(self, mock_embed):
        token, user_id = self._register("upload_life@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        # Init upload
        pdf_bytes = _make_pdf_with_pages(["Neural networks learn via backpropagation."])
        init_res = init_signed_upload(user_id, "notes.pdf", len(pdf_bytes), "application/pdf")
        storage_path = init_res["storage_path"]

        # Concurrent init blocked (single-PDF-per-user)
        with self.assertRaises(Exception):
            init_signed_upload(user_id, "other.pdf", 1000, "application/pdf")

        # Transient storage download failure preserves document record & allows retry!
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(storage_path, pdf_bytes)
        self.fake_sb.storage.fail_on_download_transient = True
        r_transient = self.client.post("/api/upload/complete", headers=headers, json={"filename": "notes.pdf"})
        self.assertEqual(r_transient.status_code, 502)
        self.assertEqual(len(self.fake_sb.tables["documents"]), 1)
        self.assertIn((SUPABASE_BUCKET, storage_path), self.fake_sb.storage.objects)

        # Retry succeeds once storage recovers
        self.fake_sb.storage.fail_on_download_transient = False
        mock_embed.return_value = np.asarray([_basis_vec(0)], dtype=np.float32)
        r_ok = self.client.post("/api/upload/complete", headers=headers, json={"filename": "notes.pdf"})
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.get_json()["document"]["status"], "Indexed")
        embed_calls = mock_embed.call_count

        # Repeated upload/complete on Indexed document is idempotent and does NOT re-embed!
        r_repeat = self.client.post("/api/upload/complete", headers=headers, json={"filename": "notes.pdf"})
        self.assertEqual(r_repeat.status_code, 200)
        self.assertEqual(mock_embed.call_count, embed_calls)
        self.assertEqual(len(self.fake_sb.tables["document_chunks"]), 1)

        # Active processing lease blocks duplicate concurrent completion/indexing
        doc_row = self.fake_sb.tables["documents"][0]
        doc_row["status"] = "Uploading"
        doc_row["processing_started_at"] = datetime.now(timezone.utc).isoformat()
        doc_row["processing_owner"] = "another-instance"
        doc_after = complete_signed_upload(user_id, "notes.pdf")
        self.assertEqual(doc_after["id"], doc_row["id"])
        self.assertEqual(mock_embed.call_count, embed_calls)

    def test_failed_storage_cleanup_preserves_tracking_record_to_prevent_orphans(self):
        _, user_id = self._register("orphan_guard@example.com")
        init_res = init_signed_upload(user_id, "bad.pdf", 100, "application/pdf")
        storage_path = init_res["storage_path"]
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(storage_path, b"NOT-A-PDF")
        self.fake_sb.storage.fail_on_remove = True

        with self.assertRaises(ValueError):
            complete_signed_upload(user_id, "bad.pdf")

        # Record must remain in Failed state so user can delete and retry storage cleanup
        self.assertEqual(len(self.fake_sb.tables["documents"]), 1)
        self.assertEqual(self.fake_sb.tables["documents"][0]["status"], "Failed")

        # Abort also preserves record when storage removal fails
        with self.assertRaises(RuntimeError):
            abort_signed_upload(user_id, "bad.pdf")
        self.assertEqual(len(self.fake_sb.tables["documents"]), 1)

        # Once storage recovers, delete succeeds cleanly
        self.fake_sb.storage.fail_on_remove = False
        delete_document("bad.pdf", user_id)
        self.assertEqual(len(self.fake_sb.tables["documents"]), 0)
        self.assertNotIn((SUPABASE_BUCKET, storage_path), self.fake_sb.storage.objects)

    def test_stale_uploading_cleanup_and_deletion_race_with_indexing(self):
        _, user_id = self._register("race@example.com")
        init_res = init_signed_upload(user_id, "stale.pdf", 500, "application/pdf")
        stale_path = init_res["storage_path"]
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(stale_path, b"%PDF-1.4\n...")

        # Age the 'Uploading' doc past stale threshold -> new init replaces it & cleans storage
        self.fake_sb.tables["documents"][0]["created_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=600)
        ).isoformat()
        new_init = init_signed_upload(user_id, "fresh.pdf", 500, "application/pdf")
        self.assertNotIn((SUPABASE_BUCKET, stale_path), self.fake_sb.storage.objects)
        self.assertEqual(len(self.fake_sb.tables["documents"]), 1)
        self.assertEqual(self.fake_sb.tables["documents"][0]["filename"], new_init["filename"])

        # Simulate deletion racing during indexing:
        doc = self.fake_sb.tables["documents"][0]
        doc["status"] = "Processing"
        self.fake_sb.table("document_chunks").insert({
            "document_id": doc["id"],
            "chunk_index": 0,
            "content": "Race chunk",
            "page_number": 1,
        }).execute()

        def delete_mid_embed(*_args, **_kwargs):
            delete_document("fresh.pdf", user_id)
            return np.asarray([_basis_vec(0)], dtype=np.float32)

        with patch("services.rag_service.create_embeddings", side_effect=delete_mid_embed):
            with self.assertRaises(FileNotFoundError):
                process_indexing_batch(user_id, "fresh.pdf")

        self.assertEqual(len(self.fake_sb.tables["documents"]), 0)
        self.assertEqual(len(self.fake_sb.tables["document_chunks"]), 0)

    # ------------------------------------------------------------------
    # 4. PDF Safety Limits (Pages, Characters, Chunks, Encrypted, Corrupt)
    # ------------------------------------------------------------------
    def test_pdf_processing_limits_and_safety_rejections(self):
        token, user_id = self._register("pdflimits@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        # Encrypted PDF rejected
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.encrypt("secret")
        enc_buf = BytesIO()
        writer.write(enc_buf)
        init1 = init_signed_upload(user_id, "enc.pdf", len(enc_buf.getvalue()), "application/pdf")
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(init1["storage_path"], enc_buf.getvalue())
        r_enc = self.client.post("/api/upload/complete", headers=headers, json={"filename": "enc.pdf"})
        self.assertEqual(r_enc.status_code, 400)
        self.assertIn("Encrypted", r_enc.get_json()["error"])

        # Exceeding MAX_PDF_PAGES rejected
        three_page_pdf = _make_pdf_with_pages(["Page 1", "Page 2", "Page 3"])
        init2 = init_signed_upload(user_id, "manypages.pdf", len(three_page_pdf), "application/pdf")
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(init2["storage_path"], three_page_pdf)
        with patch("pdf_reader.MAX_PDF_PAGES", 2):
            r_pages = self.client.post("/api/upload/complete", headers=headers, json={"filename": "manypages.pdf"})
            self.assertEqual(r_pages.status_code, 400)
            self.assertIn("2 pages", r_pages.get_json()["error"])

        # Exceeding MAX_PDF_EXTRACTED_CHARS rejected
        big_text_pdf = _make_pdf_with_pages(["Word " * 100])
        init3 = init_signed_upload(user_id, "bigchars.pdf", len(big_text_pdf), "application/pdf")
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(init3["storage_path"], big_text_pdf)
        with patch("pdf_reader.MAX_PDF_EXTRACTED_CHARS", 50):
            r_chars = self.client.post("/api/upload/complete", headers=headers, json={"filename": "bigchars.pdf"})
            self.assertEqual(r_chars.status_code, 400)
            self.assertIn("characters", r_chars.get_json()["error"])

        # Exceeding MAX_PDF_CHUNKS rejected
        chunk_pdf = _make_pdf_with_pages(["This is a sentence about machine learning. " * 20])
        init4 = init_signed_upload(user_id, "manychunks.pdf", len(chunk_pdf), "application/pdf")
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(init4["storage_path"], chunk_pdf)
        with patch("services.upload_service.MAX_PDF_CHUNKS", 1):
            r_chunks = self.client.post("/api/upload/complete", headers=headers, json={"filename": "manychunks.pdf"})
            self.assertEqual(r_chunks.status_code, 400)
            self.assertIn("chunks", r_chunks.get_json()["error"])

    # ------------------------------------------------------------------
    # 5. Replacement-Document Context Isolation (Doc A -> Delete -> Doc B)
    # ------------------------------------------------------------------
    @patch("chatbot.get_provider")
    @patch("search.embed_text")
    def test_replacement_document_context_isolation_same_filename(self, mock_embed, mock_get_provider):
        token, user_id = self._register("replace@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        # Seed Document A (notes.pdf)
        doc_a = self.fake_sb.table("documents").insert({
            "user_id": user_id,
            "filename": "notes.pdf",
            "original_filename": "notes.pdf",
            "storage_path": f"users/{user_id}/a_notes.pdf",
            "status": "Indexed",
            "total_chunks": 1,
            "indexed_chunks": 1,
        }).execute().data[0]
        self.fake_sb.table("document_chunks").insert({
            "document_id": doc_a["id"],
            "chunk_index": 0,
            "content": "Document A describes Quantum Tunneling in semiconductors.",
            "page_number": 1,
            "embedding": _basis_vec(0),
        }).execute()

        provider = MagicMock()
        provider.generate.return_value = "Quantum Tunneling occurs across barriers."
        mock_get_provider.return_value = provider
        mock_embed.return_value = _basis_vec(0)

        r_a = self.client.post("/api/chat", headers=headers, json={"question": "What is Quantum Tunneling?"})
        self.assertEqual(r_a.status_code, 200)
        self.assertEqual(r_a.get_json()["answerSource"], "document")

        # Delete Document A -> history preserved, active context cleared
        r_del = self.client.delete("/api/documents/notes.pdf", headers=headers)
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(len(memory.get_history(user_id)), 2)
        self.assertEqual(memory.get_context(user_id), "")

        # Upload Document B with the SAME filename notes.pdf, completely different content
        doc_b = self.fake_sb.table("documents").insert({
            "user_id": user_id,
            "filename": "notes.pdf",
            "original_filename": "notes.pdf",
            "storage_path": f"users/{user_id}/b_notes.pdf",
            "status": "Indexed",
            "total_chunks": 1,
            "indexed_chunks": 1,
        }).execute().data[0]
        self.fake_sb.table("document_chunks").insert({
            "document_id": doc_b["id"],
            "chunk_index": 0,
            "content": "Document B covers Cellular Respiration and ATP synthesis.",
            "page_number": 1,
            "embedding": _basis_vec(3),
        }).execute()

        # Even if stale context from Doc A were somehow left in DB, document_id mismatch invalidates it
        memory.save_context("Document A describes Quantum Tunneling", user_id, ["notes.pdf"], document_id=doc_a["id"])

        mock_embed.return_value = _basis_vec(3)
        provider.generate.return_value = "Cellular respiration produces ATP."
        r_b = self.client.post("/api/chat", headers=headers, json={"question": "Explain more"})
        self.assertEqual(r_b.status_code, 200)
        sent_messages = provider.generate.call_args[0][0]
        system_msg = sent_messages[0]["content"]
        self.assertIn("Cellular Respiration and ATP synthesis", system_msg)
        self.assertNotIn("Quantum Tunneling", system_msg)
        # System prompt also warns LLM not to treat prior history as current document evidence
        self.assertIn("earlier or different document", system_msg)
        # Chat history from Document A remains visible
        self.assertEqual(len(memory.get_history(user_id)), 4)

    # ------------------------------------------------------------------
    # 6. Gemini Quota Exhaustion, Bounded Retries & Expensive Endpoint Limits
    # ------------------------------------------------------------------
    def test_gemini_daily_quota_not_retried_and_budget_aware_retry(self):
        gp = GeminiProvider(api_key="dummy-key", model="gemini-3.5-flash")
        msgs = [{"role": "user", "content": "Summarize"}]

        # Daily quota exhaustion -> MUST NOT retry (attempts == 1) and raises ProviderRateLimitError
        daily_429 = genai_errors.ClientError(
            429,
            {"error": {"message": "Quota exceeded for GenerateRequestsPerDayPerProjectPerModel", "status": "RESOURCE_EXHAUSTED"}},
        )
        with patch.object(gp.client.models, "generate_content", side_effect=daily_429) as mock_gen:
            with self.assertRaises(ProviderRateLimitError) as ctx:
                gp.generate(msgs, timeout_seconds=20.0)
            self.assertEqual(mock_gen.call_count, 1)
            self.assertTrue(ctx.exception.is_daily_quota)

        # Transient 429 with long retry delay (45s) exceeding budget -> NOT retried, no sleep
        long_delay_429 = genai_errors.ClientError(
            429,
            {"error": {"message": "Rate limit exceeded. Please retry in 45s", "status": "RESOURCE_EXHAUSTED"}},
        )
        with patch.object(gp.client.models, "generate_content", side_effect=long_delay_429) as mock_gen, \
             patch("providers.gemini_provider.time.sleep") as mock_sleep:
            with self.assertRaises(ProviderRateLimitError) as ctx:
                gp.generate(msgs, timeout_seconds=20.0)
            self.assertEqual(mock_gen.call_count, 1)
            mock_sleep.assert_not_called()
            self.assertGreaterEqual(ctx.exception.retry_after or 0, 45)

        # Short transient 429 (0.5s) -> retries once within budget and succeeds
        ok_resp = MagicMock()
        ok_resp.text = "Recovered answer"
        short_429 = genai_errors.ClientError(
            429,
            {"error": {"message": "Rate limit exceeded. Please retry in 0.5s", "status": "RESOURCE_EXHAUSTED"}},
        )
        with patch.object(gp.client.models, "generate_content", side_effect=[short_429, ok_resp]) as mock_gen, \
             patch("providers.gemini_provider.time.sleep") as mock_sleep:
            out = gp.generate(msgs, timeout_seconds=20.0)
            self.assertEqual(out, "Recovered answer")
            self.assertEqual(mock_gen.call_count, 2)
            mock_sleep.assert_called_once()
            # SDK retry_options.attempts must be 1 (no duplicate SDK + app retries)
            cfg = mock_gen.call_args.kwargs["config"]
            self.assertEqual(cfg.http_options.retry_options.attempts, 1)

    def test_expensive_endpoints_rate_limiting_and_indexing_429(self):
        token, user_id = self._register("limits@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        # Chat per-user rate limit
        with patch("routes.chat_routes.CHAT_RATE_LIMIT_MAX_REQUESTS", 1):
            r1 = self.client.post("/api/chat", headers=headers, json={"question": "hi"})
            self.assertEqual(r1.status_code, 200)
            r2 = self.client.post("/api/chat", headers=headers, json={"question": "hi again"})
            self.assertEqual(r2.status_code, 429)
            self.assertIn("Retry-After", r2.headers)

        # Indexing Gemini 429 returns HTTP 429 + Retry-After and preserves partial chunks
        doc = self.fake_sb.table("documents").insert({
            "user_id": user_id,
            "filename": "idx.pdf",
            "original_filename": "idx.pdf",
            "storage_path": f"users/{user_id}/idx.pdf",
            "status": "Processing",
            "total_chunks": 1,
            "indexed_chunks": 0,
        }).execute().data[0]
        self.fake_sb.table("document_chunks").insert({
            "document_id": doc["id"],
            "chunk_index": 0,
            "content": "Chunk text",
            "page_number": 1,
        }).execute()

        with patch(
            "services.rag_service.create_embeddings",
            side_effect=ProviderRateLimitError("Embedding quota reached.", retry_after=12, is_daily_quota=False),
        ):
            r_idx_429 = self.client.post("/api/documents/idx.pdf/index", headers=headers)
            self.assertEqual(r_idx_429.status_code, 429)
            self.assertEqual(r_idx_429.headers.get("Retry-After"), "12")

        # Indexing per-user rate limit (r_idx_429 above already counted as 1)
        with patch("routes.document_routes.INDEX_RATE_LIMIT_MAX_REQUESTS", 2):
            with patch("routes.document_routes.process_indexing_batch", return_value=doc):
                ok_idx = self.client.post("/api/documents/idx.pdf/index", headers=headers)
                self.assertEqual(ok_idx.status_code, 200)
                lim_idx = self.client.post("/api/documents/idx.pdf/index", headers=headers)
                self.assertEqual(lim_idx.status_code, 429)
                self.assertIn("Retry-After", lim_idx.headers)

        # Upload init per-user rate limit
        with patch("routes.upload_routes.UPLOAD_INIT_RATE_LIMIT_MAX_REQUESTS", 1):
            # Already 1 doc -> 409 on first call, 429 on second call
            u1 = self.client.post("/api/upload/init", headers=headers, json={"filename": "a.pdf", "file_size": 100, "mime_type": "application/pdf"})
            self.assertEqual(u1.status_code, 409)
            u2 = self.client.post("/api/upload/init", headers=headers, json={"filename": "a.pdf", "file_size": 100, "mime_type": "application/pdf"})
            self.assertEqual(u2.status_code, 429)
            self.assertIn("Retry-After", u2.headers)


if __name__ == "__main__":
    unittest.main()
