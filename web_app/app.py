"""
=============================================================================
ADMIN PANEL — FastAPI web application for managing the automation system
=============================================================================

Serves the web-based admin panel for:
  • Dashboard: System overview, article counts, video stats
  • Sources: Manage RSS feeds and web sources
  • Scripts: Review and edit LLM-generated scripts
  • Videos: Track video job progress and results
  • Channels: Configure YouTube channel settings
  • Logs: View system activity and error logs

ARCHITECTURE:
  ┌──────────────────────────────────────────────────────┐
  │  Admin Panel (this module)                          │
  │  http://localhost:8000                              │
  │                                                    │
  │  GET  /          → Single-page HTML app (index.html)│
  │  /api/dashboard  → Dashboard stats                  │
  │  /api/sources    → CRUD for news sources             │
  │  /api/scripts    → Script management                 │
  │  /api/videos     → Video job tracking                │
  │  /api/channels   → Channel configuration             │
  │  /api/logs       → System logs                       │
  │  /static/        → CSS, JS, assets                   │
  └──────────────────────────────────────────────────────┘

CORS:
  Wildcard CORS is enabled for development. In production,
  restrict allow_origins to your domain.

STARTUP:
  The database is initialized on startup via the @app.on_event("startup")
  handler, ensuring tables exist before any API calls.
=============================================================================
"""

import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from database.connection import init_db

# Import route modules (each defines a FastAPI Router)
from web_app.routes import sources, scripts, videos, channels, logs, dashboard

# ─── App Setup ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="AI YouTube Automation — Admin Panel",
    description="Web-based admin panel for managing the AI YouTube automation pipeline.",
    version="1.0.0",
)

# ─── CORS Middleware ──────────────────────────────────────────────────────────
# Allow all origins for development. In production, restrict this.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],         # TODO: Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Static Files & Templates ────────────────────────────────────────────────
# Static assets (CSS, JS) are served from web_app/static/
# Templates (HTML) are served from web_app/templates/
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

# Ensure directories exist (first run)
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "css"), exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "js"), exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

# ─── Include API Routers ─────────────────────────────────────────────────────
# Each router handles CRUD for its domain, all under /api/ prefix
app.include_router(dashboard.router, prefix="/api")
app.include_router(sources.router, prefix="/api")
app.include_router(scripts.router, prefix="/api")
app.include_router(videos.router, prefix="/api")
app.include_router(channels.router, prefix="/api")
app.include_router(logs.router, prefix="/api")


# ─── Main Page ────────────────────────────────────────────────────────────────
@app.get("/")
async def index():
    """
    Serve the single-page admin panel application.

    Returns index.html which contains the full SPA with:
      - Dark-mode glassmorphism UI
      - Client-side routing (tabs)
      - JavaScript fetching from /api/* endpoints
    """
    index_path = os.path.join(TEMPLATES_DIR, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(
        "<h1>Admin Panel</h1><p>index.html not found in templates/</p>"
    )


# ─── Startup Event ───────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup():
    """
    Initialize the database when the admin panel starts.

    This ensures all tables exist before any API route is called.
    Called automatically by FastAPI/uvicorn on server start.
    """
    logger.info("Initializing database...")
    init_db()
    logger.info("Admin panel ready.")
