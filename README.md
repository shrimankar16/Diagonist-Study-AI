# Study Doctor: AI-Powered Diagnostic Study Assistant

A full-stack app that behaves like a doctor, not a chatbot. The student uploads course material. The app tests them on it,
finds the exact topics they are weak in, and builds a revision schedule that updates after every quiz.

Every question, explanation and answer is generated **only from the student's own files** and shows its source
(for example `Physics_Notes.pdf, Page 14`).

## What you get

| Requirement | Where it lives |
| --- | --- |
| Login + saved profiles, files, attempts, progress | `backend/auth.py`, `backend/database.py` (SQLite) |
| PDF / TXT upload, chunking, page + heading metadata | `backend/ingestion.py` |
| Syllabus tree + past-paper weightage | `backend/topic_map.py` |
| RAG with retrieval and generation kept separate | `backend/rag_engine.py` |
| Cited MCQ + short-answer quiz with explanations | `backend/diagnostic.py` |
| Gap report (Weak / Medium / Strong with reasons) | `backend/diagnostic.py`, `frontend/src/pages/GapReport.jsx` |
| Adaptive, time-bound revision plan | `backend/diagnostic.py`, `frontend/src/pages/RevisionPlan.jsx` |
| Grounded "Explain this topic" chat | `frontend/src/components/TopicChat.jsx`, `POST /api/chat` |
| Progress dashboard | `frontend/src/pages/Dashboard.jsx` |

## Quick start

**Demo login:** `student@demo.com` / `demo123`

### Option A: Docker (recommended)

```bash
cp .env.example .env          # optional: add GEMINI_API_KEY
docker compose up --build
# open http://localhost:8000
```

### Option B: Run locally

Needs Python 3.10+ and Node 18+.

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # optional: add GEMINI_API_KEY

# Optional: preload sample physics files so you can try every screen in 1 minute
python -m backend.seed_demo --with-sample

# Terminal 1: API
uvicorn backend.main:app --reload --port 8000

# Terminal 2: frontend (dev server with hot reload, proxies /api to :8000)
cd frontend && npm install && npm run dev             # open http://localhost:5173
```

For a single-process production run, build the frontend (`cd frontend && npm run build`) and start only
`uvicorn backend.main:app --port 8000`. The API then serves the app at `http://localhost:8000`.

### Two AI modes

- **Gemini mode:** set `GEMINI_API_KEY`. Real embeddings and a real LLM. This is the mode you should demo.
- **Offline mode:** no key. Search is keyword-based and questions are fill-in-the-blank built from your text.
  It exists so every screen works without a key, and so tests run anywhere. Quality is much lower. The header of
  `GET /api/health` tells you which mode is active.

Vectors are stored per embedding model. If you switch from offline to Gemini, re-upload your files.

## 60-second demo

1. `python -m backend.seed_demo --with-sample`, then log in.
2. **Upload** shows the three sample files and the topic map with past-paper counts.
3. **Diagnostic quiz** > Start quiz. Answer, submit, read the cited explanations.
4. **Gap report** shows tiers, diagnosis, and an Explain button per topic.
5. **Revision plan** > enter days and hours > Create plan.
6. Take another quiz. The plan rebuilds itself and mastered topics drop out. **Progress** shows the change.

## Configuration

All settings are environment variables (see `.env.example`). The important ones:

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_PROVIDER` | `auto` | `auto`, `gemini` or `offline` |
| `GEMINI_API_KEY` | empty | Enables Gemini mode |
| `LLM_MODEL` / `EMBEDDING_MODEL` | `gemini-2.5-flash` / `gemini-embedding-001` | Check these against what your key can access |
| `SEED_DEMO_USER` | `true` | **Set `false` in production** |
| `STORAGE_DIR` | `./storage` | Database, uploads, vector index. Back it up |
| `MAX_UPLOAD_MB` | `25` | Upload size limit |
| `CORS_ORIGINS` | localhost:5173 | Only needed if the UI is on another origin |

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests
```

17 tests, no API key or network needed. They cover chunking, classification thresholds, priority math, scheduling,
the LLM code path (with a fake model), and the whole product end to end through the HTTP API.

## Project layout

```
backend/        FastAPI app (one file per concern, every function commented)
frontend/       React + Tailwind (Vite)
sample_data/    Demo syllabus, notes and past paper
tests/          pytest suite
docs/           ARCHITECTURE.md, API.md, DEPLOYMENT.md
storage/        Created at run time: study_app.db, uploads/, chroma_db/
```

## Where this differs from the assignment text (and why)

The assignment text contains a few inconsistencies. These are the choices made.

1. **Priority formula.** The text gives two different formulas. Raw `(1 - accuracy) * weightage` gives priority 0 to a
   topic that never appeared in a past paper, even if the student scores 0%. This app uses
   `(1 - accuracy) * (1 + frequency / max_frequency)`, so a failing topic is never ignored.
2. **One vector collection per user.** The sample code used one shared collection with no user filter, so one student's
   questions could be built from another student's notes. Here each user has a private collection.
3. **Document type names** are unified (`syllabus`, `study_material`, `past_paper`). The text mixed `notes` and `Study Material`.
4. **Chunking** cuts on word boundaries. The sample sliced mid-word.
5. **Citations are built by code from stored metadata**, not typed by the model. The model only says which source it used,
   so a citation can never be invented.
6. **Syllabus and past papers are read from the original file**, not from overlapping chunks. Overlap duplicates text and can
   split one question in two, which corrupts the exam-weightage counts. Chunks are still indexed for search.
7. **The schedule is computed in code.** The model writes the focus and tasks for each session. A model asked to do
   arithmetic on a time budget will sometimes produce a plan that does not add up.
8. **Unattempted topics:** Weak if they appear in past papers, otherwise "Untested" (not counted as a failure).

## Known limitations (read before demoing)

- **Verified here:** backend tests, the API against a running server, the production frontend build, and the server
  serving that build. **Not verified here:** a live call to Gemini (the LLM path is tested with a fake model, not the real
  API), and `docker build` (no Docker in the build environment). Run one real Gemini quiz before you present.
- No OCR. Scanned PDFs with no selectable text are rejected with a clear message.
- Short-answer grading by an LLM can be wrong. Treat it as a good teacher's assistant, not an examiner.
- Run **one** server process. SQLite and the local Chroma index are not safe for multiple writers.
- No rate limiting, email verification or password reset. The login token is kept in `localStorage`.
  This is fine for a demo or a small trusted group, not for the open internet without a reverse proxy and more hardening.
- Topic quality depends on the syllabus format. The AI mode copes with messy syllabi; offline mode needs numbered or bulleted lines.
