# AI Study Assistant — Vercel & Supabase Deployment Guide

This guide provides step-by-step instructions to apply the final security and reliability updates, migrate Supabase PostgreSQL, verify locally, push to GitHub, and deploy both the React frontend and Python Flask backend on Vercel.

---

## 1. Apply the Updated Source Files

1. Extract `AI-Study-Assistant-Final.zip` into a working directory or copy its contents over your local repository checkout (`AI-Study-Assistant`).
2. Confirm that **no** `.env` files, `.venv/`, `node_modules/`, `backend.rar`, `*.db`, or `dist/` artifacts are staged for commit:
   ```bash
   git status
   git diff --check
   ```
3. Verify `requirements.txt` and `backend/requirements.txt` are identical.

---

## 2. Install Dependencies Locally

### Backend (Python 3.12)
```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
pip check
```

### Frontend (Node.js 22.x / >= 20.19.0 for Vite 8)
```bash
cd frontend
npm ci
npm audit
npm run build
cd ..
```

---

## 3. Apply Supabase Migrations

> **Important:** Do **not** drop tables or run `000_baseline_schema.sql` against an existing database that already contains your production tables unless you understand it only uses `CREATE TABLE IF NOT EXISTS`.

1. Open your Supabase project -> **SQL Editor**.
2. **For an existing production database** (which already has the 6 tables and `001_production_migration.sql` applied):
   - Open `supabase/migrations/002_security_hardening.sql` and execute it in full.
3. **For a brand-new Supabase installation**:
   - Execute `supabase/migrations/000_baseline_schema.sql` first.
   - Execute `supabase/migrations/001_production_migration.sql` second.
   - Execute `supabase/migrations/002_security_hardening.sql` third.
4. Confirm in Supabase **Storage** that the private bucket `study-documents` exists (public access **disabled**).
5. Confirm in Supabase **Database -> Functions** that the new RPC functions (`consume_rate_limit`, `reset_rate_limit`, `cleanup_expired_rate_limits`, `reserve_document_upload`, `claim_document_processing`, `finish_document_step`, `mark_document_deleting`, `finalize_document_deletion`, `match_document_chunks`) exist and have `EXECUTE` restricted to `service_role`.

---

## 4. Configure Environment Variables

### Local Development
Copy `.env.example` to `.env` (or `backend/.env.example` to `backend/.env`) and populate real values:
- `AI_PROVIDER=gemini`
- `GEMINI_API_KEY=<your-gemini-api-key>`
- `GEMINI_MODEL=gemini-3.5-flash`
- `JWT_SECRET_KEY=<random-cryptographic-secret-at-least-32-chars>` (generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `SUPABASE_URL=https://<your-project-ref>.supabase.co`
- `SUPABASE_KEY=<your-supabase-service-role-key>`
- `SUPABASE_BUCKET=study-documents`
- `RATE_LIMIT_FAIL_OPEN=false`
- `VITE_API_URL=/api`

### Vercel Project Settings (Production & Preview)
Add all backend environment variables in **Vercel Dashboard -> Project -> Settings -> Environment Variables**:
- Required:
  - `AI_PROVIDER=gemini`
  - `GEMINI_API_KEY`
  - `GEMINI_MODEL=gemini-3.5-flash`
  - `JWT_SECRET_KEY` (must be >= 32 characters, non-placeholder, high entropy; production startup rejects weak/default secrets)
  - `SUPABASE_URL`
  - `SUPABASE_KEY` (**service_role** key — backend-only, **never** prefix with `VITE_`)
  - `SUPABASE_BUCKET=study-documents`
- Optional overrides (defaults are already configured):
  - `OPENROUTER_API_KEY` (only if `AI_PROVIDER=openrouter`)
  - `RATE_LIMIT_HASH_SECRET` (optional dedicated HMAC key; falls back to `JWT_SECRET_KEY`)
  - `RATE_LIMIT_FAIL_OPEN=false`
  - `AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS=5`, `AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS=900`
  - `AUTH_LOGIN_IP_MAX_ATTEMPTS=30`, `AUTH_LOGIN_IP_WINDOW_SECONDS=900`
  - `AUTH_REGISTER_IP_MAX_ATTEMPTS=5`, `AUTH_REGISTER_IP_WINDOW_SECONDS=3600`
  - `CHAT_RATE_LIMIT_MAX_REQUESTS=30`, `CHAT_RATE_LIMIT_WINDOW_SECONDS=900`
  - `INDEX_RATE_LIMIT_MAX_REQUESTS=20`, `INDEX_RATE_LIMIT_WINDOW_SECONDS=900`
  - `UPLOAD_INIT_RATE_LIMIT_MAX_REQUESTS=10`, `UPLOAD_INIT_RATE_LIMIT_WINDOW_SECONDS=900`
  - `MAX_PDF_PAGES=200`, `MAX_PDF_EXTRACTED_CHARS=1000000`, `MAX_PDF_CHUNKS=2000`
  - `ALLOWED_ORIGINS` (leave unset for same-origin Vercel deployment)
  - `VITE_API_URL=/api`

---

## 5. Run Local Automated & Integration Tests

### Unit Tests (Mocked Supabase & AI Providers — Zero Quota Used)
```bash
cd backend
python -m unittest discover -s tests -p "test_*.py" -v
cd ..
```

### Live Integration Tests (Staging / Non-Production Supabase Project Recommended)
1. Start the Flask backend (`cd backend && python app.py`) and Vite dev server (`cd frontend && npm run dev`).
2. Verify end-to-end against a staging Supabase project with `000`–`002` migrations applied:
   - Register a new user with a >= 12-character password (verify < 12 chars is rejected with HTTP 400).
   - Attempt 6 failed logins on the same email and confirm HTTP 429 + `Retry-After` header.
   - Upload a PDF via signed direct-to-storage flow, verify `Processing` -> `Indexed`, and confirm a second upload returns HTTP 409.
   - Ask a PDF-grounded question, then delete the PDF, upload a second PDF (even with the same filename), and confirm no stale context from the first PDF leaks into follow-up answers.
   - Confirm historical Git exposure check: if `.env`, `study_assistant.db`, or `backend.rar` were ever committed to an earlier commit in your GitHub repo, rotate any previously exposed keys (`GEMINI_API_KEY`, `SUPABASE_KEY`, `JWT_SECRET_KEY`) before going live.

---

## 6. Commit and Push to GitHub

```bash
git status
git diff --check
git add .
git commit -m "Security hardening, native splitter, migration 002, and Vercel readiness"
git push origin main
```
*(Replace `main` with your target deployment branch if different.)*

---

## 7. Deploy on Vercel

1. Ensure the Vercel project is linked to your GitHub repository with:
   - **Root Directory:** repository root (`.`)
   - **Framework Preset:** Other (configured via `vercel.json`)
   - **Build Command:** `npm run build` (runs `cd frontend && npm ci && npm run build`)
   - **Output Directory:** `frontend/dist`
   - **Node.js Version:** `22.x` (specified in root `package.json` `engines`)
   - **Python Version:** `3.12` (specified in `.python-version`)
2. Trigger deployment (`git push` or **Deploy** in Vercel Dashboard).
3. Verify `api/index.py` deploys as a Serverless Function with `maxDuration: 60` and `/api/:path*` routing.

---

## 8. Verify Production Functionality

1. Visit `https://<your-vercel-domain>/api/health` -> expect `200 OK` (`{"status":"healthy","success":true}`).
2. Open `https://<your-vercel-domain>/` in the browser:
   - Sign up or sign in (confirm existing accounts still log in cleanly).
   - Upload a small PDF (< 10 MB) -> confirm direct-to-storage upload succeeds without sending the PDF body through Vercel.
   - Ask a question grounded in the PDF -> confirm accurate answer and source attribution.
   - Ask a general-knowledge question -> confirm **General Knowledge** label and zero false PDF sources.
   - Refresh the browser -> confirm chat history and document status persist.
   - Delete the PDF -> confirm chat history remains visible while PDF context is cleared.
   - Monitor Vercel Function Logs for zero unhandled exceptions and zero leaked credentials/tokens.
