"""
=============================================================================
DATABASE CONNECTION — Session management for SQLAlchemy
=============================================================================

Manages the SQLite database engine and session lifecycle.

ARCHITECTURE:
  • Uses a module-level singleton pattern for the engine and session factory
  • Thread-safe via SQLite's check_same_thread=False setting
  • Compatible with FastAPI's Depends() dependency injection

USAGE:
  # In FastAPI route:
  @app.get("/items")
  def list_items(db: Session = Depends(get_db)):
      return db.query(Item).all()

  # Standalone usage:
  session = get_session_factory()()
  try:
      result = session.query(Model).all()
  finally:
      session.close()

CONFIGURATION:
  Database URL is resolved in this priority order:
    1. Explicit db_url parameter passed to init_db() / get_engine()
    2. DATABASE_URL environment variable
    3. Default: "sqlite:///data/automation.db"
=============================================================================
"""

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from database.models import Base

# ─── Module-level singletons ─────────────────────────────────────────────────
# These are initialized once and reused for the lifetime of the process.
# Using module globals with a guard pattern to ensure single initialization.
_engine = None
_SessionLocal = None


def get_engine(db_url: str = None):
    """
    Get or create the SQLAlchemy database engine (singleton).

    The engine manages the actual database connection pool. For SQLite,
    check_same_thread=False is required to allow FastAPI's async handlers
    to share connections across threads.

    Args:
        db_url: Database connection string (e.g., "sqlite:///data/automation.db").
                If None, uses DATABASE_URL env var or the built-in default.

    Returns:
        SQLAlchemy Engine instance.
    """
    global _engine
    if _engine is None:
        if db_url is None:
            db_url = os.getenv("DATABASE_URL", "sqlite:///data/automation.db")

        # Ensure the parent directory for the SQLite file exists
        # Extract filesystem path from "sqlite:///path/to/db" format
        if db_url.startswith("sqlite:///"):
            db_path = db_url.replace("sqlite:///", "")
            db_dir = os.path.dirname(db_path)
            if db_dir:
                os.makedirs(db_dir, exist_ok=True)

        _engine = create_engine(
            db_url,
            echo=False,  # Set True for SQL query debugging
            connect_args={"check_same_thread": False},  # Required for SQLite + threads
        )
    return _engine


def get_session_factory(db_url: str = None) -> sessionmaker:
    """
    Get or create the session factory (singleton).

    Returns a sessionmaker class that creates new Session instances.
    Each session represents a "workspace" for database operations.

    IMPORTANT: Sessions must be closed after use to return connections
    to the pool. Use try/finally or the get_db() generator for safety.

    Args:
        db_url: Optional database URL (passed through to get_engine).

    Returns:
        sessionmaker — call it to create a new Session.
    """
    global _SessionLocal
    if _SessionLocal is None:
        engine = get_engine(db_url)
        _SessionLocal = sessionmaker(
            autocommit=False,   # Require explicit commit() calls
            autoflush=False,    # Don't auto-flush before queries (more control)
            bind=engine,
        )
    return _SessionLocal


def get_db() -> Session:
    """
    FastAPI dependency that yields a database session.

    This is a generator function designed for FastAPI's Depends() system.
    It creates a session, yields it to the route handler, and ensures
    the session is closed when the request completes (even on errors).

    Usage in FastAPI routes:
        @app.get("/items")
        def list_items(db: Session = Depends(get_db)):
            return db.query(Item).all()

    Yields:
        SQLAlchemy Session — auto-closed after the request finishes.
    """
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(db_url: str = None):
    """
    Initialize the database by creating all tables.

    This is idempotent — calling it multiple times is safe. SQLAlchemy's
    create_all() only creates tables that don't already exist.

    Should be called once at application startup (in run_orchestrator.py).

    Args:
        db_url: Optional database connection string.
    """
    engine = get_engine(db_url)
    Base.metadata.create_all(bind=engine)
