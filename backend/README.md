---
title: AI Highlight Studio
emoji: 🎬
colorFrom: indigo
colorTo: cyan
sdk: docker
app_port: 7860
pinned: false
---

# AI Highlight Studio (Backend API)

FastAPI + FFmpeg + OpenCV + PySceneDetect + Chromium Hindi banner renderer + Groq Whisper/LLM integration.

Configure these **Space Secrets** (Settings → Variables and secrets):
- `DATABASE_URL` = `sqlite:///./ai_highlight_studio.db`
- `TASK_RUNNER` = `local`
- `AUTO_CLEANUP_SOURCE_AFTER_RENDER` = `true`
- `SKIP_START_SECONDS` = `60`
- `SKIP_END_SECONDS` = `60`
- `STT_PROVIDER` = `openai`
- `LLM_PROVIDER` = `openai`
- `VLM_PROVIDER` = `local`
- `WHISPER_LANGUAGE` = `hi`
- `WHISPER_TASK` = `translate`
- `OPENAI_BASE_URL` = `https://api.groq.com/openai/v1`
- `OPENAI_LLM_MODEL` = `openai/gpt-oss-120b`
- `OPENAI_VLM_MODEL` = `openai/gpt-oss-120b`
- `OPENAI_WHISPER_MODEL` = `whisper-large-v3`
- `OPENAI_API_KEY` = `<your_groq_api_key>`
- `CORS_ORIGINS` = `https://YOUR-APP.vercel.app,http://localhost:4200`
