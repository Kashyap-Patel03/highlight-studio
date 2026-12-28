# Free Publish Guide — Zero Credit Card (Hugging Face Spaces + Vercel)

Total cost: **\$0/month** · **No credit card** · **No separate DB server** (embedded SQLite + automatic cleanup after render & download).

---

## Step 1 — Deploy Backend Free on Hugging Face Spaces (`16 GB` RAM)
1. Create a free account at `https://huggingface.co/join`.
2. Go to `https://huggingface.co/spaces` → **Create new Space**.
   - **Space name:** `ai-highlight-studio-api`
   - **License:** `mit`
   - **Space SDK:** **Docker** → **Blank**
   - **Hardware:** **CPU basic (`2` vCPU · `16 GB` RAM · FREE)**
   - **Visibility:** Public (or Private)
3. Upload the contents of `d:\Shorts make\backend\` into your Space (**Files → Add file → Upload files**):
   - Rename `Dockerfile.huggingface` → **`Dockerfile`** in the Space root!
   - Include: `README.md`, `requirements.txt`, `alembic.ini`, `alembic/`, `app/`.
4. Open **Settings → Variables and secrets → New secret** and add:
   - `OPENAI_API_KEY` = *(your Groq `gsk_...` key)*
   - `SECRET_KEY` = *(any long random string)*
   - `CORS_ORIGINS` = `https://YOUR-APP.vercel.app` *(update after Step 2)*
5. Add these **Variables** (same page):
   - `STT_PROVIDER` = `openai`
   - `LLM_PROVIDER` = `openai`
   - `VLM_PROVIDER` = `local`
   - `WHISPER_LANGUAGE` = `hi`
   - `WHISPER_TASK` = `translate`
   - `OPENAI_BASE_URL` = `https://api.groq.com/openai/v1`
   - `OPENAI_LLM_MODEL` = `openai/gpt-oss-120b`
   - `OPENAI_VLM_MODEL` = `openai/gpt-oss-120b`
   - `OPENAI_WHISPER_MODEL` = `whisper-large-v3`
   - `SKIP_START_SECONDS` = `60`
   - `SKIP_END_SECONDS` = `60`
   - `AUTO_CLEANUP_SOURCE_AFTER_RENDER` = `true`
6. Wait for the Space status to turn **Running** (`green`), then copy your live backend URL:
   - Format: `https://YOUR_HF_USERNAME-ai-highlight-studio-api.hf.space`
   - Verify: open `https://YOUR_HF_USERNAME-ai-highlight-studio-api.hf.space/api/health`

---

## Step 2 — Deploy Frontend Free on Vercel
1. Open [index.html](file:///d:/Shorts%20make/frontend/src/index.html) and add this one line inside `<head>` with your Hugging Face Space URL:
   ```html
   <script>window.__AIHS_API_BASE__ = 'https://YOUR_HF_USERNAME-ai-highlight-studio-api.hf.space/api';</script>
   ```
   *(Locally, leave it empty/omitted so it continues using the `/api` dev proxy.)*
2. Push your project to **GitHub** (`.env` is gitignored safely).
3. Go to `https://vercel.com` → **Add New Project** → import your GitHub repo:
   - **Root Directory:** `frontend`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist/ai-highlight-studio/browser`
4. Click **Deploy** → copy your live `https://YOUR-APP.vercel.app` URL.
5. Paste `https://YOUR-APP.vercel.app` into `CORS_ORIGINS` on your Hugging Face Space Settings!

## Done!
Open **`https://YOUR-APP.vercel.app/quick-clip`** from any phone or computer.
- Automatic cleanup deletes source videos, audio, thumbnails, and transcript JSON right after rendering.
- After you click **Download MP4 Now** and refresh/close the page, the rendered MP4 and DB record are wiped automatically.
