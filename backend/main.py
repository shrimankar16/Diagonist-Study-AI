"""
main.py - FastAPI application: every REST endpoint lives here.

Routes are thin on purpose. They check input, call one function from
ingestion / topic_map / diagnostic / rag_engine, and return JSON.
In production the same process also serves the built React app (frontend/dist).
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import diagnostic, rag_engine, topic_map
from .auth import create_token, get_current_user, hash_password, revoke_token, verify_password, _bearer
from .config import DOC_MATERIAL, settings
from .database import Document, SessionLocal, User, get_db, init_db
from .ingestion import ingest_document
from .models import (
    ChatRequest,
    LoginRequest,
    PlanRequest,
    QuizGenerateRequest,
    RegisterRequest,
    SubmitRequest,
)
from .providers import AIProviderError, get_provider
from .seed_demo import ensure_demo_user


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Runs once at start-up: create tables and (optionally) the demo account."""
    init_db()
    if settings.seed_demo_user:
        with SessionLocal() as db:
            ensure_demo_user(db)
    yield


app = FastAPI(title="Diagnostic Study AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


@app.exception_handler(AIProviderError)
async def ai_error_handler(_req: Request, exc: AIProviderError):
    """Turn AI-vendor failures into a clean 503 the UI can show."""
    return JSONResponse(status_code=503, content={"detail": f"The AI service failed: {exc}"})


def _user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name}


# ------------------------------------------------------------------ health
@app.get("/api/health")
def health():
    """Liveness probe for Docker / load balancers. Also reports the AI mode."""
    p = get_provider()
    return {"status": "ok", "ai_provider": "offline" if p.is_offline else "gemini"}


# ------------------------------------------------------------------ auth
@app.post("/api/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalars(select(User).where(User.email == body.email.strip().lower())).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password.")
    return {"token": create_token(db, user), "user": _user_out(user)}


@app.post("/api/auth/register")
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "Enter a valid email address.")
    if db.scalars(select(User).where(User.email == email)).first():
        raise HTTPException(409, "An account with this email already exists.")
    user = User(email=email, name=body.name.strip() or "Student", password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return {"token": create_token(db, user), "user": _user_out(user)}


@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)):
    return _user_out(user)


@app.post("/api/auth/logout")
def logout(creds=Depends(_bearer), db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    revoke_token(db, creds.credentials)
    return {"ok": True}


# ------------------------------------------------------------------ documents
def _doc_out(d: Document) -> dict:
    return {"id": d.id, "filename": d.filename, "doc_type": d.doc_type, "page_count": d.page_count,
            "chunk_count": d.chunk_count, "created_at": d.created_at.isoformat()}


@app.post("/api/documents")
async def upload_document(
    file: UploadFile = File(...), doc_type: str = Form(...),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Step 2: upload + chunk + embed + index one file."""
    limit = settings.max_upload_mb * 1024 * 1024
    content = await file.read(limit + 1)  # read one byte over so oversize is detectable
    doc = ingest_document(db, user, file.filename or "upload", doc_type, content)
    return _doc_out(doc)


@app.get("/api/documents")
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.id.desc()))
    return [_doc_out(d) for d in docs]


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(404, "Document not found.")
    rag_engine.delete_document_chunks(user.id, doc.id)
    Path(doc.stored_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ topics
@app.post("/api/topics/build")
def build_topics(rebuild: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Step 3: extract the syllabus tree and compute past-paper weightage.
    `rebuild=true` re-extracts the tree and RESETS quiz history and plans."""
    summary = topic_map.build_topic_map(db, user, rebuild=rebuild)
    return {**summary, "tree": topic_map.topic_tree(db, user.id)}


@app.get("/api/topics")
def get_topics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return topic_map.topic_tree(db, user.id)


# ------------------------------------------------------------------ quiz
@app.post("/api/quiz/generate")
def generate_quiz(body: QuizGenerateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.create_quiz_attempt(db, user, body.topic_ids, body.questions_per_topic)


@app.get("/api/quiz")
def list_quizzes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.list_attempts(db, user)


@app.get("/api/quiz/{attempt_id}")
def get_quiz(attempt_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.attempt_payload(db, diagnostic.get_attempt(db, user, attempt_id))


@app.post("/api/quiz/{attempt_id}/submit")
def submit_quiz(attempt_id: int, body: SubmitRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    answers = {a.question_id: a.answer for a in body.answers}
    return diagnostic.submit_attempt(db, user, attempt_id, answers)


# ------------------------------------------------------------------ gap report / plan / progress
@app.get("/api/gap-report")
def gap_report(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.compute_gap_report(db, user)


@app.post("/api/plan")
def create_plan(body: PlanRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.build_revision_plan(db, user, body.days_left, body.hours_per_day)


@app.get("/api/plan")
def get_plan(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.plan_payload(diagnostic.latest_plan_row(db, user))


@app.get("/api/progress")
def progress(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return diagnostic.progress_summary(db, user)


# ------------------------------------------------------------------ grounded chat
@app.post("/api/chat")
def chat(body: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Step 7 side panel. Same pipeline as everything else: retrieve first,
    then answer from the retrieved text only."""
    topic_name = None
    if body.topic_id is not None:
        from .database import Topic
        topic = db.get(Topic, body.topic_id)
        if topic is None or topic.user_id != user.id:
            raise HTTPException(404, "Topic not found.")
        topic_name = topic.name
    query = f"{topic_name}: {body.message}" if topic_name else body.message
    blocks = rag_engine.retrieve(user.id, query, DOC_MATERIAL)
    history = [m.model_dump() for m in body.history]
    answer = rag_engine.answer_topic_question(topic_name, body.message, history, blocks)
    return {
        "answer": answer,
        "sources": [{"citation": b.citation, "section": b.section_heading, "text": b.text[:300]} for b in blocks],
    }


# ------------------------------------------------------------------ frontend (production)
_dist = settings.frontend_dist
if _dist.exists() and (_dist / "index.html").exists():
    if (_dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        """Serve the React app. Unknown paths return index.html so client-side routing works."""
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        target = (_dist / full_path).resolve()
        if full_path and target.is_file() and _dist.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(_dist / "index.html")
