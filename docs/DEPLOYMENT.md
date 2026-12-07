# Deployment

## Before you go live

- [ ] Set `SEED_DEMO_USER=false` (the demo password is public).
- [ ] Set `GEMINI_API_KEY` and `AI_PROVIDER=gemini` so a missing key fails loudly instead of silently using offline mode.
- [ ] Put HTTPS in front (Caddy, nginx, or your host's proxy). Tokens travel in a header.
- [ ] Mount a persistent volume at `STORAGE_DIR` and back it up (database, uploads and vector index live there).
- [ ] Run exactly **one** app process.

## Docker

```bash
cp .env.example .env     # edit the values above
docker compose up -d --build
docker compose logs -f app
curl localhost:8000/api/health
```

The image is two-stage (Node builds the React app, Python serves it plus the API). Data lives in the `study_data` volume.
Back it up: `docker run --rm -v study_data:/d -v "$PWD":/b alpine tar czf /b/backup.tgz -C /d .`

## Any container host (Render, Railway, Fly.io, Cloud Run)

Deploy the `Dockerfile` as a web service on port 8000, attach a persistent disk at `/data`, set the env vars, and use
`/api/health` as the health check. Cloud Run and similar stateless platforms are a poor fit unless you move SQLite and Chroma
to managed services (see below), because their disks are temporary.

## Without Docker (a VM)

```bash
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
STORAGE_DIR=/var/lib/studydoctor uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Run it under systemd and proxy 443 to port 8000.

## Scaling limits

The default stack (SQLite + local Chroma + one process) suits a class or small cohort. To go beyond that:

1. Set `DATABASE_URL` to PostgreSQL (SQLAlchemy models work as they are; add `psycopg` to requirements).
2. Replace local Chroma with a client/server vector DB. Only `index_chunks`, `retrieve`, `delete_document_chunks` in
   `rag_engine.py` need to change.
3. Store uploads in object storage instead of local disk.
4. Add rate limiting at the proxy. Quiz generation and uploads call a paid API.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Quiz says "no content matching these topics" | No study material uploaded, or it does not mention the topic |
| 503 "The AI service failed" | Bad key, model name not available to your key, or quota. Check `LLM_MODEL` / `EMBEDDING_MODEL` |
| Upload says "No readable text" | Scanned PDF. Use a text PDF (no OCR) |
| Topics look wrong in offline mode | Offline parsing needs numbered or bulleted syllabus lines. Use Gemini mode |
| Changed provider and search finds nothing | Vectors are per embedding model. Re-upload files |
