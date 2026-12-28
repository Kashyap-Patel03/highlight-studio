# Deploy AI Highlight Studio on Oracle Cloud (Always Free)

Oracle Cloud Always Free gives you up to **4 ARM OCPUs, 24 GB RAM, and 200 GB storage** — enough to run the complete production stack (`PostgreSQL` + `Redis` + `Celery` + `FastAPI` + `FFmpeg` + `Chromium` Hindi Devanagari shaping + `Angular/Nginx`) for **\$0/month**.

---

## Step 1 — Create the Free Oracle Cloud VM
1. Sign up / sign in at `https://cloud.oracle.com/`.
2. Go to **Compute → Instances → Create Instance**.
3. Configure:
   - **Image:** `Canonical Ubuntu 24.04` (or `22.04`)
   - **Shape:** **Ampere** → `VM.Standard.A1.Flex`
     - **OCPUs:** `4` *(Always Free limit)*
     - **Memory:** `24 GB` *(Always Free limit)*
   - **Boot Volume:** `100–200 GB` *(200 GB total Always Free limit)*
   - **SSH Key:** Download the private key (`.key`) to your computer.
4. Click **Create** and note the VM's **Public IP address**.

---

## Step 2 — Open Port `80` (HTTP) in Oracle Cloud
1. On the Instance details page, click your **Subnet** → click the **Default Security List**.
2. Click **Add Ingress Rules**:
   - **Source CIDR:** `0.0.0.0/0`
   - **IP Protocol:** `TCP`
   - **Destination Port Range:** `80` *(add `443` too if adding HTTPS later)*
3. Click **Add Ingress Rules**.

---

## Step 3 — Upload Your Project & Run Setup
From PowerShell on your computer:

```powershell
# 1. Connect to your Oracle VM (replace path & IP)
ssh -i "C:\path\to\oracle.key" ubuntu@YOUR_PUBLIC_IP
```

Or copy the project straight to the VM (skipping `node_modules`, `.venv`, and local `storage/uploads` to upload in seconds):
```powershell
tar --exclude=".venv" --exclude="frontend/node_modules" --exclude=".cache" --exclude="storage/uploads/*" --exclude="storage/exports/*" -czf aihs.tar.gz -C "d:\Shorts make" .
scp -i "C:\path\to\oracle.key" aihs.tar.gz ubuntu@YOUR_PUBLIC_IP:~
```

Then on the Oracle VM over SSH:
```bash
mkdir -p ~/ai-highlight-studio
tar -xzf ~/aihs.tar.gz -C ~/ai-highlight-studio
cd ~/ai-highlight-studio
chmod +x scripts/oracle_setup.sh
bash scripts/oracle_setup.sh
```

The script automatically:
- Installs Docker & Docker Compose
- Generates strong random `SECRET_KEY` and PostgreSQL password
- Configures **Groq (`whisper-large-v3-turbo` + `openai/gpt-oss-120b`)** when you paste your `gsk_...` key
- Opens port `80` in Ubuntu's firewall
- Builds & launches all 5 containers (`postgres`, `redis`, `backend`, `celery-worker`, `frontend`)

---

## Step 4 — Open Your Live App
- **App Dashboard:** `http://YOUR_PUBLIC_IP`
- **Quick Best Clip (`4:4` · 10m · `< 180 MB` · Hindi Banners):** `http://YOUR_PUBLIC_IP/quick-clip`
- **Health Check:** `http://YOUR_PUBLIC_IP/api/health`

## Useful Maintenance Commands
```bash
# View live logs
sudo docker compose logs -f backend celery-worker

# Restart after editing .env
sudo docker compose restart backend celery-worker

# Update code and rebuild
sudo docker compose up -d --build
```
*(Optional HTTPS: install **Caddy** or **Nginx + Certbot** with a free domain or DuckDNS subdomain for `https://` SSL.)*
