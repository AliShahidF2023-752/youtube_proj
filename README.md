# 🤖 AI YouTube Automation System

Fully automated AI-powered pipeline that crawls news, generates scripts with a local LLM, creates photorealistic AI avatar videos with lip-synced TTS, and uploads to multiple YouTube channels — all managed through a web admin panel.

## Architecture

```
Ubuntu Orchestrator                    Windows GPU Server (RTX 3090)
┌─────────────────────────┐            ┌─────────────────────────┐
│  Admin Panel (FastAPI)  │            │  GPU Server (FastAPI)   │
│  Pipeline Scheduler     │◄──REST──►  │  TTS Engine (Coqui/Bark)│
│  News Crawler           │            │  Avatar Engine (Wav2Lip)│
│  LLM Script Generator   │            │  Face Enhancement       │
│  Post-Processor         │            │  Job Queue Manager      │
│  YouTube Uploader       │            └─────────────────────────┘
│  SQLite Database        │
└─────────────────────────┘
```

## Quick Start

### 1. Clone & Install (Ubuntu)

```bash
cd newproject
pip install -r requirements.txt
cp config.example.yaml config.yaml
cp .env.example .env
# Edit config.yaml with your settings
```

### 2. Start the Orchestrator

```bash
python run_orchestrator.py
```

Open **http://localhost:8000** to access the admin panel.

### 3. Start the GPU Server (Windows)

```bash
cd gpu_server
pip install -r requirements.txt
python server.py
```

## Project Structure

```
newproject/
├── run_orchestrator.py       # Main entry point
├── config.example.yaml       # Configuration template
├── requirements.txt          # Ubuntu dependencies
├── database/                 # SQLAlchemy models & connection
│   ├── models.py
│   └── connection.py
├── crawler/                  # News crawling & aggregation
│   ├── rss_crawler.py
│   ├── web_crawler.py
│   ├── dedup.py
│   └── manager.py
├── llm/                      # Local LLM script generation
│   ├── generator.py
│   └── prompts.py
├── remote_client/            # GPU server client
│   └── client.py
├── postprocess/              # Video post-processing
│   ├── compositor.py
│   └── thumbnail.py
├── uploader/                 # YouTube Data API v3
│   ├── auth.py
│   └── youtube_uploader.py
├── scheduler/                # Automation pipeline & scheduling
│   ├── pipeline.py
│   └── scheduler.py
├── web_app/                  # Admin panel
│   ├── app.py
│   ├── routes/
│   ├── static/css/style.css
│   ├── static/js/app.js
│   └── templates/index.html
└── gpu_server/               # Windows GPU server
    ├── server.py
    ├── tts_engine.py
    ├── avatar_engine.py
    ├── job_manager.py
    └── requirements.txt
```

## Pipeline Flow

```
News Sources → Crawler → Dedup → LLM Script → GPU (TTS + Avatar) → Post-Process → YouTube Upload
```

Each step is tracked in the database and visible in the admin panel.

## Configuration

Edit `config.yaml` to configure:

| Section | Description |
|---------|-------------|
| `database` | SQLite database path |
| `crawler` | Max article age, timeouts |
| `llm` | Local LLM API endpoint, model, temperature |
| `gpu_server` | Windows GPU server URL, API key |
| `channels` | Per-channel avatar, voice, style, cron schedule |
| `postprocess` | Resolution, FPS, caption font |
| `youtube` | Credentials directory for OAuth tokens |

## Multi-Channel Support

Configure 5–10+ channels, each with:
- Different AI avatar image
- Voice style (male/female/custom)
- TTS engine (Coqui or Bark)
- Video style (news_anchor, explainer, vlog, documentary)
- Cron-based posting schedule
- Upload privacy setting

## Admin Panel Features

- **Dashboard**: Real-time stats and recent activity
- **News Sources**: Add/remove RSS feeds and web URLs dynamically
- **Scripts**: View, approve, and manage generated scripts
- **Videos**: Track video generation progress and preview results
- **Channels**: Configure per-channel settings
- **Logs**: Monitor pipeline execution and errors

## License

MIT
