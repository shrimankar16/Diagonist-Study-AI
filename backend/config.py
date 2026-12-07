"""
config.py - Central place for every setting the backend needs.

All values come from environment variables (or a `.env` file in the project
root), so the same code runs on a laptop, in Docker, or on a cloud host
without edits. Nothing else in the code base should call os.getenv directly.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = the folder that contains `backend/`, `frontend/`, `storage/`.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load `.env` if it exists. Real environment variables always win over it.
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    """Read a true/false environment variable ('1', 'true', 'yes' => True)."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    """Read an integer environment variable, falling back to a default."""
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    """Read a float environment variable, falling back to a default."""
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Settings:
    """Plain settings object. Created once at import time as `settings`."""

    def __init__(self) -> None:
        # ---- Storage locations (all under /storage by default) ----------
        self.storage_dir = Path(os.getenv("STORAGE_DIR", BASE_DIR / "storage"))
        self.upload_dir = self.storage_dir / "uploads"
        self.chroma_dir = self.storage_dir / "chroma_db"
        self.db_path = self.storage_dir / "study_app.db"
        self.database_url = os.getenv("DATABASE_URL", f"sqlite:///{self.db_path}")

        # ---- AI provider -------------------------------------------------
        # "auto"    -> Gemini if GEMINI_API_KEY is set, otherwise offline mode
        # "gemini"  -> force Gemini (fails loudly if the key is missing)
        # "offline" -> no API calls; keyword-based embeddings + templates
        self.ai_provider = os.getenv("AI_PROVIDER", "auto").strip().lower()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.llm_model = os.getenv("LLM_MODEL", "gemini-2.5-flash")
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
        self.llm_concurrency = _env_int("LLM_CONCURRENCY", 4)

        # ---- Chunking / retrieval ---------------------------------------
        self.chunk_size = _env_int("CHUNK_SIZE", 600)        # characters
        self.chunk_overlap = _env_int("CHUNK_OVERLAP", 100)  # characters
        self.retrieval_top_k = _env_int("RETRIEVAL_TOP_K", 4)
        self.past_paper_min_similarity = _env_float("PAST_PAPER_MIN_SIMILARITY", 0.0)

        # ---- Quiz --------------------------------------------------------
        self.questions_per_topic = _env_int("QUESTIONS_PER_TOPIC", 2)
        self.max_quiz_topics = _env_int("MAX_QUIZ_TOPICS", 8)

        # ---- Uploads / auth ---------------------------------------------
        self.max_upload_mb = _env_int("MAX_UPLOAD_MB", 25)
        self.token_ttl_hours = _env_int("TOKEN_TTL_HOURS", 168)  # 7 days
        self.password_hash_iterations = _env_int("PASSWORD_HASH_ITERATIONS", 200_000)
        self.seed_demo_user = _env_bool("SEED_DEMO_USER", True)

        # ---- Web ---------------------------------------------------------
        # Comma-separated list. Only needed when the frontend is served from
        # a different origin (e.g. Vite dev server on :5173).
        self.cors_origins = [
            o.strip()
            for o in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if o.strip()
        ]
        self.frontend_dist = Path(os.getenv("FRONTEND_DIST", BASE_DIR / "frontend" / "dist"))

    def ensure_dirs(self) -> None:
        """Create the storage folders if they do not exist yet."""
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()

# Canonical document type names used everywhere (DB, vector store, API, UI).
DOC_SYLLABUS = "syllabus"
DOC_MATERIAL = "study_material"
DOC_PAST_PAPER = "past_paper"
DOC_TYPES = {DOC_SYLLABUS, DOC_MATERIAL, DOC_PAST_PAPER}
