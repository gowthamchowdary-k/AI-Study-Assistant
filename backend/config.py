import os
from dotenv import load_dotenv

# Load backend/.env if present (local development); Vercel injects env vars directly.
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_ENV = os.path.join(_BACKEND_DIR, ".env")
if os.path.exists(_BACKEND_ENV):
    load_dotenv(_BACKEND_ENV)
else:
    load_dotenv()

IS_VERCEL = bool(os.environ.get("VERCEL"))
IS_PRODUCTION = IS_VERCEL or os.getenv("FLASK_ENV", "").strip().lower() == "production"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini").strip().lower()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")

EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 3072

# Controlled AI execution budgets (Vercel maxDuration = 60s)
CHAT_EXECUTION_BUDGET_SECONDS = float(os.getenv("CHAT_EXECUTION_BUDGET_SECONDS", "48.0"))
GEMINI_EMBEDDING_TIMEOUT_MS = int(os.getenv("GEMINI_EMBEDDING_TIMEOUT_MS", "10000"))
GEMINI_EMBEDDING_RETRY_ATTEMPTS = int(os.getenv("GEMINI_EMBEDDING_RETRY_ATTEMPTS", "2"))
GEMINI_INDEX_EMBEDDING_TIMEOUT_MS = int(os.getenv("GEMINI_INDEX_EMBEDDING_TIMEOUT_MS", "30000"))
GEMINI_GENERATION_TIMEOUT_MS = int(os.getenv("GEMINI_GENERATION_TIMEOUT_MS", "22000"))
GEMINI_GENERATION_RETRY_ATTEMPTS = int(os.getenv("GEMINI_GENERATION_RETRY_ATTEMPTS", "2"))

# Action-specific output token budgets
ACTION_MAX_OUTPUT_TOKENS = {
    "general": int(os.getenv("MAX_TOKENS_GENERAL", "1024")),
    "explain": int(os.getenv("MAX_TOKENS_EXPLAIN", "1536")),
    "summary": int(os.getenv("MAX_TOKENS_SUMMARY", "2560")),
    "notes": int(os.getenv("MAX_TOKENS_NOTES", "3072")),
    "generate_mcqs": int(os.getenv("MAX_TOKENS_MCQS", "3072")),
    "flashcards": int(os.getenv("MAX_TOKENS_FLASHCARDS", "2560")),
    "quiz": int(os.getenv("MAX_TOKENS_QUIZ", "1024")),
    "revision": int(os.getenv("MAX_TOKENS_REVISION", "2048")),
    "formula_sheet": int(os.getenv("MAX_TOKENS_FORMULA_SHEET", "2048")),
    "interview": int(os.getenv("MAX_TOKENS_INTERVIEW", "1024")),
    "mindmap": int(os.getenv("MAX_TOKENS_MINDMAP", "2048")),
    "study_plan": int(os.getenv("MAX_TOKENS_STUDY_PLAN", "2048")),
    "comparison": int(os.getenv("MAX_TOKENS_COMPARISON", "2048")),
}
DEFAULT_MAX_OUTPUT_TOKENS = int(os.getenv("MAX_TOKENS_DEFAULT", "1536"))

# RAG relevance thresholds (pgvector cosine distance <=>, range 0..2)
# Empirically calibrated for gemini-embedding-001 (3072 dims):
# relevant queries ~0.20-0.44; unrelated general queries >= 0.50
RAG_RELEVANCE_THRESHOLD = float(os.getenv("RAG_RELEVANCE_THRESHOLD", "0.46"))
RAG_EXPLICIT_ACTION_THRESHOLD = float(os.getenv("RAG_EXPLICIT_ACTION_THRESHOLD", "0.65"))

# Prompt & conversation history bounds
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "6"))
MAX_HISTORY_CHARS = int(os.getenv("MAX_HISTORY_CHARS", "3000"))
MAX_CONTEXT_CHARS_QA = int(os.getenv("MAX_CONTEXT_CHARS_QA", "4500"))
MAX_CONTEXT_CHARS_STUDY = int(os.getenv("MAX_CONTEXT_CHARS_STUDY", "7500"))

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "study-documents").strip() or "study-documents"

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "24"))

# Authentication validation limits
MIN_PASSWORD_LENGTH = int(os.getenv("MIN_PASSWORD_LENGTH", "12"))
MAX_PASSWORD_LENGTH = int(os.getenv("MAX_PASSWORD_LENGTH", "128"))
MAX_EMAIL_LENGTH = int(os.getenv("MAX_EMAIL_LENGTH", "254"))

# Persistent rate limiting (Supabase PostgreSQL)
AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS = int(os.getenv("AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS", "5"))
AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS = int(os.getenv("AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS", "900"))
AUTH_LOGIN_IP_MAX_ATTEMPTS = int(os.getenv("AUTH_LOGIN_IP_MAX_ATTEMPTS", "30"))
AUTH_LOGIN_IP_WINDOW_SECONDS = int(os.getenv("AUTH_LOGIN_IP_WINDOW_SECONDS", "900"))
AUTH_REGISTER_IP_MAX_ATTEMPTS = int(os.getenv("AUTH_REGISTER_IP_MAX_ATTEMPTS", "5"))
AUTH_REGISTER_IP_WINDOW_SECONDS = int(os.getenv("AUTH_REGISTER_IP_WINDOW_SECONDS", "3600"))
CHAT_RATE_LIMIT_MAX_REQUESTS = int(os.getenv("CHAT_RATE_LIMIT_MAX_REQUESTS", "30"))
CHAT_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("CHAT_RATE_LIMIT_WINDOW_SECONDS", "900"))
INDEX_RATE_LIMIT_MAX_REQUESTS = int(os.getenv("INDEX_RATE_LIMIT_MAX_REQUESTS", "20"))
INDEX_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("INDEX_RATE_LIMIT_WINDOW_SECONDS", "900"))
UPLOAD_INIT_RATE_LIMIT_MAX_REQUESTS = int(os.getenv("UPLOAD_INIT_RATE_LIMIT_MAX_REQUESTS", "10"))
UPLOAD_INIT_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("UPLOAD_INIT_RATE_LIMIT_WINDOW_SECONDS", "900"))
RATE_LIMIT_FAIL_OPEN = os.getenv("RATE_LIMIT_FAIL_OPEN", "false").strip().lower() == "true"
TRUST_PROXY_HEADERS = os.getenv("TRUST_PROXY_HEADERS", "false").strip().lower() == "true"

# PDF upload & processing safety limits
MAX_PDF_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "200"))
MAX_PDF_EXTRACTED_CHARS = int(os.getenv("MAX_PDF_EXTRACTED_CHARS", "1000000"))
MAX_PDF_CHUNKS = int(os.getenv("MAX_PDF_CHUNKS", "2000"))
ALLOWED_MIME_TYPE = "application/pdf"

# Upload lifecycle & indexing coordination
INDEX_BATCH_SIZE = int(os.getenv("INDEX_BATCH_SIZE", "35"))
INDEX_MAX_BATCH_BUDGET_SECONDS = float(os.getenv("INDEX_MAX_BATCH_BUDGET_SECONDS", "35.0"))
UPLOAD_INIT_STALE_SECONDS = int(os.getenv("UPLOAD_INIT_STALE_SECONDS", "300"))
UPLOAD_PROCESSING_STALE_SECONDS = int(os.getenv("UPLOAD_PROCESSING_STALE_SECONDS", "180"))
UPLOAD_TOKEN_TTL_SECONDS = int(os.getenv("UPLOAD_TOKEN_TTL_SECONDS", "7200"))

# Comma-separated list of allowed CORS origins in production/development
_DEFAULT_DEV_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "" if IS_PRODUCTION else _DEFAULT_DEV_ORIGINS).split(",")
    if origin.strip()
]
