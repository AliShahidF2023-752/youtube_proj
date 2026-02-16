"""
=============================================================================
YOUTUBE AUTH — OAuth2 credential management for YouTube Data API v3
=============================================================================

Handles the full OAuth2 lifecycle for YouTube uploads:
  1. Load existing token from pickle file
  2. Refresh expired tokens automatically
  3. Run interactive OAuth flow for new channels
  4. Save/revoke tokens per channel

TOKEN STORAGE:
  Tokens are stored as pickle files in data/youtube_credentials/:
    token_{channel_id}.pickle  — Google OAuth2 credentials for each channel

  The client_secrets.json file must also be in this directory.
  Download it from: Google Cloud Console → APIs → Credentials → OAuth 2.0

SECURITY NOTES:
  • Token files contain sensitive OAuth2 refresh tokens
  • client_secrets.json contains your OAuth client secret
  • Both are excluded from git via .gitignore
  • Tokens should be backed up securely

SCOPES:
  • youtube.upload — Required for uploading videos
  • youtube        — Required for reading channel info and managing videos
=============================================================================
"""

import os
import pickle
from typing import Optional
from loguru import logger

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    HAS_GOOGLE_AUTH = True
except ImportError:
    HAS_GOOGLE_AUTH = False
    logger.warning("google-auth packages not installed.")

# OAuth2 scopes required for YouTube video upload + channel management
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",  # Upload videos
    "https://www.googleapis.com/auth/youtube",          # Read/manage channel
]


def get_youtube_credentials(
    channel_id: str,
    credentials_dir: str = "data/youtube_credentials",
) -> Optional[object]:
    """
    Get valid YouTube API credentials for a specific channel.

    This function handles the complete OAuth2 lifecycle:
      1. Checks for existing saved token
      2. Refreshes if expired (using refresh token)
      3. Runs interactive OAuth flow if no valid token exists
      4. Saves the token for future use

    The first time you use a new channel, a browser window will open
    for Google OAuth consent. After that, tokens are reused automatically.

    Args:
        channel_id:       Unique channel identifier used for token file naming.
        credentials_dir:  Directory containing client_secrets.json and tokens.

    Returns:
        Google OAuth2 Credentials object, or None if auth fails.
    """
    if not HAS_GOOGLE_AUTH:
        logger.error("Google auth packages not installed.")
        return None

    # Ensure credentials directory exists
    os.makedirs(credentials_dir, exist_ok=True)

    token_path = os.path.join(credentials_dir, f"token_{channel_id}.pickle")
    client_secrets_path = os.path.join(credentials_dir, "client_secrets.json")

    creds = None

    # ── Step 1: Try to load existing token ────────────────────────────
    if os.path.exists(token_path):
        try:
            with open(token_path, "rb") as f:
                creds = pickle.load(f)
        except (pickle.UnpicklingError, EOFError) as e:
            logger.warning(f"Corrupt token file for {channel_id}, will re-auth: {e}")
            creds = None

    # ── Step 2: Refresh expired credentials ───────────────────────────
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            logger.info(f"Refreshed credentials for channel {channel_id}")
        except Exception as e:
            logger.warning(f"Token refresh failed for {channel_id}: {e}")
            creds = None  # Will trigger new OAuth flow below

    # ── Step 3: Run new OAuth flow if needed ──────────────────────────
    if not creds or not creds.valid:
        if not os.path.exists(client_secrets_path):
            logger.error(
                f"Client secrets not found at {client_secrets_path}. "
                "Download from Google Cloud Console → APIs → Credentials "
                "→ OAuth 2.0 Client IDs"
            )
            return None

        # This opens a browser window for the user to authorize
        flow = InstalledAppFlow.from_client_secrets_file(
            client_secrets_path, SCOPES
        )
        creds = flow.run_local_server(port=0)
        logger.info(f"New credentials obtained for channel {channel_id}")

    # ── Step 4: Save token for future use ─────────────────────────────
    try:
        with open(token_path, "wb") as f:
            pickle.dump(creds, f)
    except Exception as e:
        logger.warning(f"Failed to save token for {channel_id}: {e}")

    return creds


def revoke_credentials(
    channel_id: str,
    credentials_dir: str = "data/youtube_credentials",
) -> bool:
    """
    Revoke and delete stored credentials for a channel.

    Removes the pickle token file. The next upload attempt will
    require re-authentication via OAuth.

    Args:
        channel_id:       Channel identifier to revoke.
        credentials_dir:  Directory containing token files.

    Returns:
        True if token file was found and deleted, False otherwise.
    """
    token_path = os.path.join(credentials_dir, f"token_{channel_id}.pickle")
    if os.path.exists(token_path):
        os.remove(token_path)
        logger.info(f"Credentials revoked for channel {channel_id}")
        return True
    return False
