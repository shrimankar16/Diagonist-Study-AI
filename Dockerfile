# ---------- Stage 1: build the React app ----------
FROM node:20-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Python API that also serves the built app ----------
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ANONYMIZED_TELEMETRY=False \
    STORAGE_DIR=/data
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY sample_data ./sample_data
COPY --from=frontend /app/frontend/dist ./frontend/dist

# Run as a normal user; /data holds the database, uploads and vector index.
RUN useradd --create-home app && mkdir -p /data && chown app:app /data
USER app
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"

# ONE worker on purpose: SQLite and the local Chroma index are not safe to
# write from several processes. See docs/DEPLOYMENT.md for scaling options.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
