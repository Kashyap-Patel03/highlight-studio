# AI Highlight Studio

A production-oriented, full-stack AI Video Highlight Creator that ingests **35–40 minute videos** across any domain and automatically generates **two independent, validated highlight videos**:

- **Short Highlight Video** (`AI_Highlight_5_Minutes.mp4`) — **300 seconds (5:00)**
- **Extended Highlight Video** (`AI_Highlight_10_Minutes.mp4`) — **600 seconds (10:00)**

## Tech Stack

- **Frontend:** Angular 19, TypeScript, Responsive Dark/Light UI, 10 pages + Copyright-Safe Audio Library
- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic, REST APIs, Range Streaming
- **Queue & Data:** PostgreSQL (SQLite dev fallback via `DATABASE_URL`), Redis, Celery (`TASK_RUNNER=celery|local`)
- **Video & Audio:** FFmpeg, PySceneDetect, OpenCV, librosa, soundfile, numpy
- **AI Providers (Pluggable):** Whisper (`faster-whisper` / `openai-whisper` / OpenAI API), Vision-Language Model (local lightweight CV/semantic or OpenAI-compatible VLM), LLM Evaluator (local explainable scorer or OpenAI-compatible LLM)
- **Deployment:** Docker & Docker Compose

## Quick Start (Docker Compose — Production Stack)

```bash
cp .env.example .env
# Edit SECRET_KEY and optional AI provider keys in .env
docker compose up --build
```

- Frontend Dashboard: `http://localhost:4200`
- Backend API Docs (Swagger): `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/api/health`

## Local Development (Without Docker)

### 1. Backend

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
# Optional heavy local Whisper/VLM models:
# pip install -r backend/requirements-ai.txt

# Local SQLite + in-process worker mode (no Postgres/Redis required for dev)
$env:TASK_RUNNER="local"
$env:DATABASE_URL="sqlite:///./ai_highlight_studio.db"
cd backend
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend

```bash
cd frontend
npm install
npm start
```

Open `http://localhost:4200`. API calls to `/api` are proxied to `http://127.0.0.1:8000`.

### 3. Running Backend Tests

```bash
cd backend
pytest
```

## Scene Scoring Weights

Each detected scene is scored **0–100**:

| Dimension | Weight |
|-----------|--------|
| Content Importance | 25% |
| Visual Interest | 20% |
| Speech Importance | 20% |
| Audience Engagement | 15% |
| Story Relevance | 10% |
| Audio Quality | 10% |

`repetition_risk` (0–100) is calculated separately using normalized HSV histogram similarity and transcript Jaccard overlap.

## REST API Overview

- `POST /api/videos/upload` — Streaming upload with format, size, corruption, duration, and rights confirmation validation
- `GET /api/videos/{id}` — Video metadata & pipeline summary
- `POST /api/videos/{id}/analyze` — Start full AI analysis job
- `GET /api/jobs/{id}` — Real-time stage progress percentage & metrics
- `GET /api/videos/{id}/scenes` — Detected scenes, thumbnails, scores & transcripts
- `GET /api/videos/{id}/highlights` — Both `5m` (300s) and `10m` (600s) timelines
- `PUT /api/videos/{id}/highlights/{variant}` — Save manual timeline edits with revalidation
- `POST /api/videos/{id}/highlights/{variant}/regenerate` — Re-run selection
- `POST /api/videos/{id}/generate` — Render `AI_Highlight_5_Minutes.mp4` and/or `AI_Highlight_10_Minutes.mp4`
- `GET /api/exports/{id}` — Export details, validation report & license manifest
- `GET /api/exports/{id}/download` — Download rendered MP4
- `GET /api/assets/audio` / `POST /api/assets/audio` — Copyright-safe music/SFX catalog

## Copyright-Safe Design

- Mandatory ownership/permission confirmation on every upload.
- Zero copyright-detection bypass features.
- Built-in audio tracks are 100% original synthesized CC0 WAV files.
- Optional export **without** background music.
- Every export writes a persistent JSON **License Manifest** linking the source video SHA-256 hash, rights attestation, and audio asset licenses.
