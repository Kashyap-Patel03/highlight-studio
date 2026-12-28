#!/usr/bin/env bash
set -euo pipefail

echo "=== AI Highlight Studio — Oracle Cloud Ubuntu Setup ==="

# 1. Install Docker Engine & Compose plugin if missing
if ! command -v docker >/dev/null 2>&1; then
  echo "[1/4] Installing Docker Engine..."
  sudo apt-get update -y
  sudo apt-get install -y ca-certificates curl gnupg lsb-release
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER" || true
else
  echo "[1/4] Docker already installed."
fi

# 2. Ensure storage directories exist
echo "[2/4] Preparing storage directories..."
mkdir -p storage/{uploads,temp,thumbnails,audio,transcripts,exports,assets/music,assets/sfx}

# 3. Create production .env if missing
if [ ! -f .env ]; then
  echo "[3/4] Creating production .env..."
  cp .env.example .env
  RAND_SECRET=$(openssl rand -hex 32)
  PG_PASS=$(openssl rand -hex 16)
  PUBLIC_IP=$(curl -s --max-time 5 https://api.ipify.org || echo "localhost")

  read -r -p "Paste your Groq API key (gsk_..., leave blank for offline mode): " GROQ_KEY || true

  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${RAND_SECRET}|" .env
  sed -i "s|^CORS_ORIGINS=.*|CORS_ORIGINS=http://${PUBLIC_IP},http://${PUBLIC_IP}:4200,http://localhost:4200,http://localhost|" .env
  sed -i "s|^TASK_RUNNER=.*|TASK_RUNNER=celery|" .env
  sed -i "s|^APP_ENV=.*|APP_ENV=production|" .env
  sed -i "s|^POSTGRES_PASSWORD=.*||" .env || true
  echo "POSTGRES_PASSWORD=${PG_PASS}" >> .env
  sed -i "s|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://postgres:${PG_PASS}@postgres:5432/ai_highlight_studio|" .env

  if [ -n "${GROQ_KEY:-}" ]; then
    sed -i "s|^STT_PROVIDER=.*|STT_PROVIDER=openai|" .env
    sed -i "s|^LLM_PROVIDER=.*|LLM_PROVIDER=openai|" .env
    sed -i "s|^VLM_PROVIDER=.*|VLM_PROVIDER=local|" .env
    sed -i "s|^OPENAI_API_KEY=.*|OPENAI_API_KEY=${GROQ_KEY}|" .env
    sed -i "s|^OPENAI_BASE_URL=.*|OPENAI_BASE_URL=https://api.groq.com/openai/v1|" .env
    sed -i "s|^OPENAI_LLM_MODEL=.*|OPENAI_LLM_MODEL=openai/gpt-oss-120b|" .env
    sed -i "s|^OPENAI_VLM_MODEL=.*|OPENAI_VLM_MODEL=openai/gpt-oss-120b|" .env
    sed -i "s|^OPENAI_WHISPER_MODEL=.*|OPENAI_WHISPER_MODEL=whisper-large-v3-turbo|" .env
  fi
else
  echo "[3/4] Existing .env found — keeping it."
fi

# 4. Open Ubuntu firewall ports (remember to also allow TCP 80 in Oracle VCN Security List!)
if command -v iptables >/dev/null 2>&1; then
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT || true
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 4200 -j ACCEPT || true
  sudo netfilter-persistent save >/dev/null 2>&1 || true
fi

# 5. Build and launch stack
echo "[4/4] Building and starting AI Highlight Studio containers..."
sudo docker compose up -d --build

echo ""
echo "=== DONE! ==="
echo "Open in browser: http://$(curl -s --max-time 5 https://api.ipify.org || echo YOUR_PUBLIC_IP)"
echo "API Health:      http://$(curl -s --max-time 5 https://api.ipify.org || echo YOUR_PUBLIC_IP)/api/health"
echo "Logs:            sudo docker compose logs -f"
