import json
import os
import sys
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import jwt
import numpy as np
from pypdf import PdfWriter

# Ensure JWT secret is valid for test environment
os.environ.setdefault("JWT_SECRET_KEY", "test-only-super-secret-jwt-key-with-at-least-32-chars")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")

import app as backend_app
import auth
import memory
import supabase_client
from config import EMBEDDING_DIMENSIONS, SUPABASE_BUCKET
from prompts.prompt_manager import PromptManager
from services.chat_service import process_chat
from services.rag_service import process_indexing_batch
from tests.fake_supabase import FakeSupabaseClient


def _make_minimal_pdf_bytes(text_page: bool = True) -> bytes:
    """Builds a minimal valid PDF byte payload."""
    # Simple hand-crafted PDF with selectable text if text_page=True
    if text_page:
        stream = b"BT /F1 12 Tf 72 720 Td (Machine Learning study guide about neural networks and gradient descent.) Tj ET"
        objects = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
            f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        ]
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

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _unit_vector(dim_index: int = 0) -> list[float]:
    vec = [0.0] * EMBEDDING_DIMENSIONS
    vec[dim_index] = 1.0
    return vec


class ProductionMigrationTests(unittest.TestCase):
    def setUp(self):
        self.fake_sb = FakeSupabaseClient()
        self.sb_patch = patch.object(supabase_client, "_supabase_client", self.fake_sb)
        self.sb_patch.start()
        self.get_sb_patch = patch("database.get_supabase_client", return_value=self.fake_sb)
        self.get_sb_patch.start()
        self.mem_sb_patch = patch("memory.get_supabase_client", return_value=self.fake_sb)
        self.mem_sb_patch.start()
        self.upload_sb_patch = patch("services.upload_service.get_supabase_client", return_value=self.fake_sb)
        self.upload_sb_patch.start()
        self.doc_sb_patch = patch("services.document_service.get_supabase_client", return_value=self.fake_sb)
        self.doc_sb_patch.start()

        self.flask_app = backend_app.create_app()
        self.client = self.flask_app.test_client()

    def tearDown(self):
        self.sb_patch.stop()
        self.get_sb_patch.stop()
        self.mem_sb_patch.stop()
        self.upload_sb_patch.stop()
        self.doc_sb_patch.stop()

    def _register_and_auth(self, email: str, password: str = "StrongPass123!"):
        res = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": password},
        )
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        return data["token"], data["user"]["id"]

    # 1. Authentication & Unauthorized Access
    def test_auth_required_and_invalid_tokens_rejected(self):
        for method, path in [
            ("GET", "/api/auth/me"),
            ("GET", "/api/documents"),
            ("POST", "/api/upload/init"),
            ("POST", "/api/chat"),
            ("GET", "/api/history"),
            ("POST", "/api/reset"),
        ]:
            resp = self.client.open(path, method=method)
            self.assertEqual(resp.status_code, 401, f"{method} {path} should require auth")

        bad_resp = self.client.get("/api/documents", headers={"Authorization": "Bearer invalid.jwt.token"})
        self.assertEqual(bad_resp.status_code, 401)

        token, user_id = self._register_and_auth("alice@example.com")
        me_resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.get_json()["user"]["id"], user_id)

        # Password is stored hashed, never plaintext
        stored_user = self.fake_sb.tables["users"][0]
        self.assertNotEqual(stored_user["password_hash"], "StrongPass123!")

        # Expired token is rejected
        expired_token = jwt.encode(
            {"sub": str(user_id), "iat": 1000, "exp": 1001},
            os.environ["JWT_SECRET_KEY"],
            algorithm="HS256",
        )
        exp_resp = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        self.assertEqual(exp_resp.status_code, 401)

    def test_production_rejects_default_jwt_secret(self):
        with patch.object(auth, "IS_PRODUCTION", True), patch.dict(
            os.environ, {"JWT_SECRET_KEY": "study-assistant-super-jwt-secret-key-2026"}
        ):
            with self.assertRaises(RuntimeError):
                auth.get_jwt_secret()

    # 2. Cross-User Isolation & Single-PDF Restriction
    def test_cross_user_isolation_and_single_pdf_restriction(self):
        token_a, user_a = self._register_and_auth("usera@example.com")
        token_b, user_b = self._register_and_auth("userb@example.com")

        # User A initializes signed upload
        init_res = self.client.post(
            "/api/upload/init",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"filename": "notes.pdf", "file_size": 1024, "mime_type": "application/pdf"},
        )
        self.assertEqual(init_res.status_code, 200)
        init_data = init_res.get_json()
        self.assertTrue(init_data["storage_path"].startswith(f"users/{user_a}/"))

        # Single PDF restriction: second upload for User A rejected (409)
        dup_res = self.client.post(
            "/api/upload/init",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"filename": "second.pdf", "file_size": 1024, "mime_type": "application/pdf"},
        )
        self.assertEqual(dup_res.status_code, 409)

        # User B cannot see or delete User A's document
        list_b = self.client.get("/api/documents", headers={"Authorization": f"Bearer {token_b}"})
        self.assertEqual(list_b.get_json()["count"], 0)

        del_b = self.client.delete(
            f"/api/documents/{init_data['filename']}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(del_b.status_code, 404)

        # User B cannot trigger indexing on User A's document
        idx_b = self.client.post(
            f"/api/documents/{init_data['filename']}/index",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(idx_b.status_code, 404)

    # 3. PDF Validation & Signed Upload Flow
    def test_pdf_validation_rejects_invalid_and_oversized_files(self):
        token, user_id = self._register_and_auth("validator@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        # Non-PDF extension rejected
        r1 = self.client.post("/api/upload/init", headers=headers, json={"filename": "notes.docx", "file_size": 500, "mime_type": "application/pdf"})
        self.assertEqual(r1.status_code, 400)

        # Non-PDF MIME rejected
        r2 = self.client.post("/api/upload/init", headers=headers, json={"filename": "notes.pdf", "file_size": 500, "mime_type": "text/plain"})
        self.assertEqual(r2.status_code, 400)

        # Empty file rejected
        r3 = self.client.post("/api/upload/init", headers=headers, json={"filename": "notes.pdf", "file_size": 0, "mime_type": "application/pdf"})
        self.assertEqual(r3.status_code, 400)

        # >10 MB rejected
        r4 = self.client.post("/api/upload/init", headers=headers, json={"filename": "huge.pdf", "file_size": 11 * 1024 * 1024, "mime_type": "application/pdf"})
        self.assertEqual(r4.status_code, 400)

        # Direct multipart upload through Flask is blocked
        r_direct = self.client.post("/api/upload", headers=headers)
        self.assertEqual(r_direct.status_code, 400)

        # Spoofed PDF bytes (non-%PDF- header) uploaded to signed URL -> rejected and cleaned up on complete
        init_res = self.client.post("/api/upload/init", headers=headers, json={"filename": "fake.pdf", "file_size": 100, "mime_type": "application/pdf"})
        self.assertEqual(init_res.status_code, 200)
        storage_path = init_res.get_json()["storage_path"]
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(storage_path, b"<html>not a pdf</html>")

        comp_res = self.client.post("/api/upload/complete", headers=headers, json={"filename": "fake.pdf"})
        self.assertEqual(comp_res.status_code, 400)
        # Verify failed upload was cleaned from both storage and documents table
        self.assertNotIn((SUPABASE_BUCKET, storage_path), self.fake_sb.storage.objects)
        self.assertEqual(len(self.fake_sb.tables["documents"]), 0)

    # 4. Bounded Resumable Indexing, Failure & Retry Recovery, Incomplete Index Guard
    @patch("services.rag_service.create_embeddings")
    def test_bounded_resumable_indexing_retry_and_incomplete_guard(self, mock_create_embeddings):
        token, user_id = self._register_and_auth("indexer@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        pdf_bytes = _make_minimal_pdf_bytes(text_page=True)
        init_res = self.client.post(
            "/api/upload/init",
            headers=headers,
            json={"filename": "study.pdf", "file_size": len(pdf_bytes), "mime_type": "application/pdf"},
        )
        self.assertEqual(init_res.status_code, 200)
        storage_path = init_res.get_json()["storage_path"]
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(storage_path, pdf_bytes)

        # Simulate 3 chunks staged so batch_size=2 leaves 1 pending chunk (Processing state)
        with patch("services.upload_service.split_text") as mock_split, patch("services.rag_service.INDEX_BATCH_SIZE", 2):
            mock_split.return_value = [
                {"text": "Chunk zero neural networks", "page": 1},
                {"text": "Chunk one backpropagation", "page": 1},
                {"text": "Chunk two gradient descent", "page": 2},
            ]
            # First batch succeeds (2 chunks)
            mock_create_embeddings.return_value = np.asarray([_unit_vector(0), _unit_vector(0)], dtype=np.float32)

            comp_res = self.client.post("/api/upload/complete", headers=headers, json={"filename": "study.pdf"})
            self.assertEqual(comp_res.status_code, 200)
            doc = comp_res.get_json()["document"]
            self.assertEqual(doc["status"], "Processing")
            self.assertEqual(doc["total_chunks"], 3)
            self.assertEqual(doc["indexed_chunks"], 2)

        # Chat must NOT run against incomplete index
        chat_incomplete = self.client.post("/api/chat", headers=headers, json={"question": "What is backpropagation?"})
        self.assertEqual(chat_incomplete.status_code, 200)
        self.assertIn("still being indexed", chat_incomplete.get_json()["answer"])

        # Simulate Gemini failure on final batch -> transitions to Failed, preserves first 2 embeddings
        mock_create_embeddings.side_effect = RuntimeError("Gemini temporary quota error")
        fail_res = self.client.post("/api/documents/study.pdf/index", headers=headers)
        self.assertEqual(fail_res.status_code, 502)
        doc_row = self.fake_sb.tables["documents"][0]
        self.assertEqual(doc_row["status"], "Failed")
        self.assertIn("Gemini temporary quota error", doc_row["error_message"])

        # Retry succeeds -> embeds ONLY the 1 remaining chunk, reaches Indexed
        mock_create_embeddings.side_effect = None
        mock_create_embeddings.return_value = np.asarray([_unit_vector(0)], dtype=np.float32)
        retry_res = self.client.post("/api/documents/study.pdf/index", headers=headers)
        self.assertEqual(retry_res.status_code, 200)
        doc_done = retry_res.get_json()["document"]
        self.assertEqual(doc_done["status"], "Indexed")
        self.assertEqual(doc_done["indexed_chunks"], 3)

        # Calling index again when Indexed is idempotent and does NOT call create_embeddings
        calls_before = mock_create_embeddings.call_count
        idem_doc = process_indexing_batch(user_id, "study.pdf")
        self.assertEqual(idem_doc["status"], "Indexed")
        self.assertEqual(mock_create_embeddings.call_count, calls_before)

    # 5. Persistent Retrieval, Follow-up, General Knowledge Attribution, History & Restart Persistence
    @patch("chatbot.get_provider")
    @patch("search.embed_text")
    def test_pgvector_rag_chat_history_restart_and_deletion(self, mock_embed_text, mock_get_provider):
        token_a, user_a = self._register_and_auth("rag_a@example.com")
        token_b, user_b = self._register_and_auth("rag_b@example.com")

        # Seed User A and User B indexed docs with distinct vectors
        doc_a = self.fake_sb.table("documents").insert({
            "user_id": user_a,
            "filename": "ml.pdf",
            "original_filename": "Machine_Learning.pdf",
            "storage_path": f"users/{user_a}/uuid_ml.pdf",
            "status": "Indexed",
            "total_chunks": 2,
            "indexed_chunks": 2,
        }).execute().data[0]
        self.fake_sb.storage.from_(SUPABASE_BUCKET).put_object(doc_a["storage_path"], b"%PDF-1.4\n...")
        self.fake_sb.table("document_chunks").insert([
            {"document_id": doc_a["id"], "chunk_index": 0, "content": "Gradient descent minimizes loss.", "page_number": 1, "embedding": _unit_vector(0)},
            {"document_id": doc_a["id"], "chunk_index": 1, "content": "Learning rate controls step size.", "page_number": 2, "embedding": _unit_vector(0)},
        ]).execute()

        doc_b = self.fake_sb.table("documents").insert({
            "user_id": user_b,
            "filename": "secret_b.pdf",
            "original_filename": "Secret_B.pdf",
            "storage_path": f"users/{user_b}/uuid_secret.pdf",
            "status": "Indexed",
            "total_chunks": 1,
            "indexed_chunks": 1,
        }).execute().data[0]
        self.fake_sb.table("document_chunks").insert([
            {"document_id": doc_b["id"], "chunk_index": 0, "content": "Confidential user B text.", "page_number": 1, "embedding": _unit_vector(0)},
        ]).execute()

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "Gradient descent minimizes the loss function."
        mock_get_provider.return_value = mock_provider

        # Matching query -> retrieves ONLY User A chunks, accurate count=2, source=Machine_Learning.pdf
        mock_embed_text.return_value = _unit_vector(0)
        chat_res = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"question": "What does gradient descent do?"},
        )
        self.assertEqual(chat_res.status_code, 200)
        payload = chat_res.get_json()
        self.assertEqual(payload["sources"], ["Machine_Learning.pdf"])
        self.assertEqual(payload["chunksRetrieved"], 2)
        self.assertEqual(payload["answerSource"], "document")
        self.assertNotIn("Secret_B.pdf", payload["sources"])

        # Unrelated general query (orthogonal vector -> distance 1.0 > 0.78) -> general knowledge, NO false sources
        mock_embed_text.return_value = _unit_vector(1)
        mock_provider.generate.return_value = "The uploaded documents do not contain this information.\n\n**General Knowledge**: Paris is the capital of France."
        gk_res = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"question": "What is the capital of France?"},
        )
        gk_payload = gk_res.get_json()
        self.assertEqual(gk_payload["sources"], [])
        self.assertEqual(gk_payload["chunksRetrieved"], 0)
        self.assertEqual(gk_payload["answerSource"], "general_knowledge")

        # Simulate backend restart (fresh Flask app instance) -> history & docs still persisted
        restarted_app = backend_app.create_app().test_client()
        hist_res = restarted_app.get("/api/history", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(hist_res.status_code, 200)
        self.assertEqual(len(hist_res.get_json()["messages"]), 4)

        # Partial deletion failure on storage leaves DB record intact so user can retry safely
        self.fake_sb.storage.fail_on_remove = True
        del_fail = restarted_app.delete("/api/documents/ml.pdf", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(del_fail.status_code, 502)
        self.assertEqual(len(self.fake_sb.tables["documents"]), 2)

        # Retry deletion succeeds: removes storage, chunks, context, sources, and preserves chat history
        self.fake_sb.storage.fail_on_remove = False
        del_ok = restarted_app.delete("/api/documents/ml.pdf", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(del_ok.status_code, 200)
        self.assertNotIn((SUPABASE_BUCKET, doc_a["storage_path"]), self.fake_sb.storage.objects)
        self.assertEqual([c for c in self.fake_sb.tables["document_chunks"] if c["document_id"] == doc_a["id"]], [])
        self.assertEqual(memory.get_context(user_a), "")
        self.assertEqual(memory.get_sources(user_a), [])
        self.assertEqual(len(memory.get_history(user_a)), 4)

        # Missing document handling & stale context prevention after deletion
        after_del = restarted_app.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"question": "Explain more about that PDF"},
        )
        self.assertIn("No document context available", after_del.get_json()["answer"])

    # 6. Adaptive Summary Prompt & Vercel/Routing Compatibility Checks
    def test_adaptive_summary_prompt_and_vercel_routing_config(self):
        pm = PromptManager()
        summary_prompt = pm.get_prompt("summary", context="Sample text", question="Summarize")
        self.assertIn("infer the document type", summary_prompt)
        self.assertIn("ONLY when they genuinely appear", summary_prompt)

        repo_root = Path(__file__).resolve().parents[2]
        vercel_cfg = json.loads((repo_root / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual(vercel_cfg["rewrites"][0]["source"], "/api/:path*")
        self.assertEqual(vercel_cfg["rewrites"][0]["destination"], "/api/index")
        self.assertEqual(vercel_cfg["functions"]["api/index.py"]["maxDuration"], 60)

        api_js = (repo_root / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
        self.assertIn('import.meta.env.VITE_API_URL || "/api"', api_js)
        self.assertNotIn("127.0.0.1", api_js)

        # Verify api/index.py imports Flask app cleanly
        sys.path.insert(0, str(repo_root))
        from api import index as vercel_entry
        self.assertIsNotNone(vercel_entry.app)


if __name__ == "__main__":
    unittest.main()
