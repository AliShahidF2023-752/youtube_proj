# Ubuntu Orchestrator — Implementation Guide

> **Hardware**: Ubuntu 22.04+ server (2+ CPU cores, 4+ GB RAM, 20+ GB storage)
> **Role**: Crawls news, generates scripts, manages the pipeline, uploads to YouTube

---

## 1. System Prerequisites

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.10+ and essentials
sudo apt install -y python3 python3-pip python3-venv git ffmpeg

# Verify versions
python3 --version   # Should be 3.10+
ffmpeg -version      # Should be installed
```

---

## 2. Project Setup

```bash
# Clone or copy the project
cd /home/your-user
git clone <your-repo-url> newproject
cd newproject

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Required Python Packages (requirements.txt)

| Package | Purpose |
|---------|---------|
| `fastapi` | Admin panel web backend |
| `uvicorn` | ASGI server for FastAPI |
| `sqlalchemy` | Database ORM |
| `loguru` | Structured logging |
| `pyyaml` | Config file parsing |
| `httpx` | HTTP client for GPU server communication |
| `feedparser` | RSS feed parsing |
| `beautifulsoup4` | Web page scraping |
| `requests` | HTTP requests for web crawler |
| `openai` | LLM API client (OpenAI-compatible) |
| `moviepy` | Video compositing |
| `Pillow` | Image processing / thumbnails |
| `google-api-python-client` | YouTube Data API |
| `google-auth-oauthlib` | YouTube OAuth2 |
| `apscheduler` | Cron-based job scheduling |
| `jinja2` | HTML templating |
| `python-multipart` | File upload support |

---

## 3. Configuration

### 3.1 Copy Example Config

```bash
cp config.example.yaml config.yaml
cp .env.example .env
```

### 3.2 Edit config.yaml

```yaml
# Database
database:
  url: "sqlite:///data/automation.db"  # SQLite for MVP

# LLM (Ollama / LM Studio / vLLM)
llm:
  api_url: "http://localhost:11434/v1/chat/completions"  # Ollama default
  model: "mistral"           # Model name in your LLM server
  temperature: 0.7
  max_tokens: 2048

# GPU Server (Windows machine on your network)
gpu_server:
  base_url: "http://YOUR_WINDOWS_IP:8001"  # ← UPDATE THIS
  api_key: "your-secret-api-key"           # ← Must match GPU server
  poll_interval_seconds: 10
  timeout_minutes: 30

# Crawler Settings
crawler:
  max_article_age_days: 3
  request_timeout: 15

# Post-Processing
postprocess:
  resolution: "1920x1080"
  fps: 30

# YouTube
youtube:
  credentials_dir: "data/youtube_credentials"

# Admin Panel
web_app:
  host: "0.0.0.0"
  port: 8000

# Channels (one per YouTube channel)
channels:
  - id: "tech_news_daily"
    name: "Tech News Daily"
    youtube_channel_id: "UCxxxxxxx"
    avatar_image: "assets/avatars/tech_host.png"
    voice_id: "default_male"
    voice_engine: "coqui"
    video_style: "news_anchor"
    background: "assets/backgrounds/tech_bg.jpg"
    upload_privacy: "public"
    schedule:
      cron: "0 10 * * *"  # Daily at 10:00 AM UTC
```

### 3.3 Create Required Directories

```bash
mkdir -p data/output
mkdir -p data/logs
mkdir -p data/youtube_credentials
mkdir -p assets/avatars
mkdir -p assets/backgrounds
mkdir -p assets/fonts
```

---

## 4. LLM Setup (Choose One)

### Option A: Ollama (Recommended)

```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Pull a model
ollama pull mistral    # 7B — good balance
# OR
ollama pull llama3     # 8B — newer

# Verify it's running
curl http://localhost:11434/v1/models
```

### Option B: LM Studio

1. Download from https://lmstudio.ai
2. Load any GGUF model
3. Start the server on port 1234
4. Update config.yaml: `api_url: "http://localhost:1234/v1/chat/completions"`

---

## 5. YouTube API Setup

### 5.1 Google Cloud Console

1. Go to https://console.cloud.google.com
2. Create a new project (or select existing)
3. Enable **YouTube Data API v3**
4. Go to **APIs & Services → Credentials**
5. Create **OAuth 2.0 Client ID** (Desktop Application type)
6. Download the JSON → save as `data/youtube_credentials/client_secrets.json`

### 5.2 First-Time Authentication

```bash
# The first upload will open a browser for OAuth consent
# After approving, a token file is saved automatically:
#   data/youtube_credentials/token_<channel_id>.pickle
```

> [!IMPORTANT]
> Keep `client_secrets.json` and `token_*.pickle` files secure.
> Never commit them to Git (they're in `.gitignore`).

---

## 6. Add News Sources

Use the admin panel (http://localhost:8000) or add directly to the database:

```python
# Quick script to add an RSS source
from database.connection import get_session_factory, init_db
from database.models import NewsSource

init_db()
db = get_session_factory()()

db.add(NewsSource(
    name="TechCrunch",
    url="https://techcrunch.com/feed/",
    source_type="rss",
    enabled=True,
))
db.commit()
db.close()
```

---

## 7. Running the System

```bash
# Activate virtual environment
source venv/bin/activate

# Start the orchestrator (admin panel + scheduler)
python run_orchestrator.py
```

This starts:
- **Admin Panel**: http://localhost:8000
- **Pipeline Scheduler**: Runs in background at configured cron times

### Manual Pipeline Run

Use the admin panel's "Run Now" button, or via API:

```bash
curl -X POST http://localhost:8000/api/channels/tech_news_daily/run
```

---

## 8. Running as a Service (Production)

### Systemd Service

```bash
sudo nano /etc/systemd/system/youtube-automation.service
```

```ini
[Unit]
Description=AI YouTube Automation System
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/home/your-user/newproject
Environment="PATH=/home/your-user/newproject/venv/bin"
ExecStart=/home/your-user/newproject/venv/bin/python run_orchestrator.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable youtube-automation
sudo systemctl start youtube-automation

# Check status
sudo systemctl status youtube-automation

# View logs
journalctl -u youtube-automation -f
```

---

## 9. Troubleshooting

| Issue | Solution |
|-------|----------|
| LLM connection refused | Verify Ollama is running: `curl http://localhost:11434/v1/models` |
| GPU server unreachable | Check network connectivity: `curl http://YOUR_WINDOWS_IP:8001/health` |
| YouTube upload fails | Re-run OAuth: delete `token_*.pickle` and restart |
| Database locked | Stop all processes, check for zombie Python processes |
| No articles found | Add enabled RSS sources via admin panel |
| FFmpeg not found | Install: `sudo apt install ffmpeg` |

---

## 10. Directory Structure (After Setup)

```
newproject/
├── config.yaml              ← Your configuration
├── .env                     ← Environment variables
├── run_orchestrator.py      ← Main entry point
├── data/
│   ├── automation.db        ← SQLite database
│   ├── logs/                ← Application logs
│   ├── output/              ← Generated videos
│   └── youtube_credentials/ ← OAuth tokens
├── database/                ← Database models & connection
├── crawler/                 ← News crawling modules
├── llm/                     ← Script generation
├── remote_client/           ← GPU server HTTP client
├── postprocess/             ← Video composition
├── uploader/                ← YouTube upload
├── scheduler/               ← Pipeline & cron jobs
└── web_app/                 ← Admin panel
```
