"""
=============================================================================
YOUTUBE UPLOADER — Resumable video upload to YouTube via Data API v3
=============================================================================

Handles the complete YouTube video upload workflow:
  1. Authenticate using per-channel OAuth2 credentials
  2. Build video metadata (title, description, tags, privacy)
  3. Perform resumable upload with automatic retry
  4. Optionally set a custom thumbnail
  5. Return the YouTube video ID and URL

RESUMABLE UPLOAD:
  YouTube's API supports resumable uploads, which break the video file
  into chunks (10 MB each). If a chunk fails, only that chunk needs
  to be re-uploaded. This is crucial for large files over unreliable
  networks.

RETRY STRATEGY:
  • Max 5 retries with exponential backoff
  • Only retries on server errors (500, 502, 503, 504)
  • Client errors (400, 401, 403, 404) are NOT retried
  • Random jitter prevents thundering herd on server recovery

DEPENDENCIES:
  • google-api-python-client — YouTube Data API client
  • google-auth-oauthlib — OAuth2 authentication
  • google-auth — Token refresh

YOUTUBE CATEGORY IDS:
  22 = People & Blogs (default)
  24 = Entertainment
  25 = News & Politics
  28 = Science & Technology
=============================================================================
"""

import os
import time
import random
from typing import Optional, Dict, Any, List
from loguru import logger

try:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError
    HAS_YOUTUBE_API = True
except ImportError:
    HAS_YOUTUBE_API = False
    logger.warning("google-api-python-client not installed.")

from uploader.auth import get_youtube_credentials

# ─── Retry Configuration ─────────────────────────────────────────────────────
MAX_RETRIES = 5                              # Maximum upload retry attempts
RETRIABLE_STATUS_CODES = [500, 502, 503, 504]  # Server errors worth retrying


class YouTubeUploader:
    """
    Upload videos to YouTube with resumable upload and retry support.

    Supports multi-channel operation — each channel has its own OAuth2
    credentials stored as separate token files.
    """

    def __init__(self, credentials_dir: str = "data/youtube_credentials"):
        """
        Initialize the uploader.

        Args:
            credentials_dir: Directory containing OAuth token files
                             and client_secrets.json.
        """
        self.credentials_dir = credentials_dir
        if not HAS_YOUTUBE_API:
            logger.warning("YouTube API client not available.")

    def upload_video(
        self,
        channel_id: str,
        video_path: str,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None,
        category_id: str = "22",           # 22 = People & Blogs
        privacy: str = "public",
        thumbnail_path: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Upload a video to YouTube.

        Performs a resumable upload with automatic retry on server errors.
        Optionally sets a custom thumbnail after successful upload.

        Args:
            channel_id:     Internal channel ID for credential lookup.
            video_path:     Path to the video file (.mp4).
            title:          Video title (truncated to YouTube's 100 char limit).
            description:    Video description text.
            tags:           List of video tags (e.g., ["tech", "news"]).
            category_id:    YouTube category ID (default "22" = People & Blogs).
            privacy:        Privacy setting: "public", "unlisted", or "private".
            thumbnail_path: Path to custom thumbnail image (optional).

        Returns:
            Dict with youtube_id, url, and title on success.
            None on failure.
        """
        # Guard: API library must be installed
        if not HAS_YOUTUBE_API:
            logger.error("YouTube API not available.")
            return None

        # Guard: video file must exist
        if not os.path.exists(video_path):
            logger.error(f"Video file not found: {video_path}")
            return None

        # ── Authenticate ──────────────────────────────────────────────
        creds = get_youtube_credentials(channel_id, self.credentials_dir)
        if not creds:
            logger.error(f"No credentials for channel {channel_id}")
            return None

        try:
            # Build YouTube API service client
            youtube = build("youtube", "v3", credentials=creds)

            # ── Build video metadata ──────────────────────────────────
            body = {
                "snippet": {
                    "title": title[:100],       # YouTube enforces 100 char limit
                    "description": description,
                    "tags": tags or [],
                    "categoryId": category_id,
                },
                "status": {
                    "privacyStatus": privacy,
                    "selfDeclaredMadeForKids": False,  # Required by YouTube
                },
            }

            # ── Create resumable upload ───────────────────────────────
            media = MediaFileUpload(
                video_path,
                mimetype="video/mp4",
                resumable=True,
                chunksize=10 * 1024 * 1024,  # 10 MB chunks
            )

            request = youtube.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media,
            )

            # ── Execute with retry ────────────────────────────────────
            response = self._resumable_upload(request)

            if response:
                video_id = response["id"]
                video_url = f"https://youtube.com/watch?v={video_id}"
                logger.info(f"Video uploaded: {video_url}")

                # Set custom thumbnail if provided
                if thumbnail_path and os.path.exists(thumbnail_path):
                    self._set_thumbnail(youtube, video_id, thumbnail_path)

                return {
                    "youtube_id": video_id,
                    "url": video_url,
                    "title": title,
                }

        except HttpError as e:
            logger.error(f"YouTube API error: {e}")
        except Exception as e:
            logger.error(f"Upload failed: {e}")

        return None

    def _resumable_upload(self, request) -> Optional[dict]:
        """
        Execute a resumable upload with exponential backoff retry.

        The upload is sent in 10 MB chunks. If a chunk fails with a
        retriable HTTP status (500-504), we wait with exponential
        backoff and retry. Non-retriable errors are raised immediately.

        Retry wait time: random(0, 2^retry) seconds
          Retry 1: 0-2s
          Retry 2: 0-4s
          Retry 3: 0-8s
          Retry 4: 0-16s
          Retry 5: 0-32s

        Args:
            request: YouTube API upload request object.

        Returns:
            YouTube API response dict on success, None after max retries.
        """
        response = None
        error = None
        retry = 0

        while response is None:
            try:
                # Upload next chunk; returns (status, response)
                # response is None while upload is in progress,
                # non-None when upload is complete
                status, response = request.next_chunk()
                if status:
                    logger.info(f"Upload progress: {int(status.progress() * 100)}%")
            except HttpError as e:
                if e.resp.status in RETRIABLE_STATUS_CODES:
                    error = f"Retriable HTTP error {e.resp.status}: {e.content}"
                else:
                    # Non-retriable error — fail immediately
                    raise
            except Exception as e:
                error = f"Upload error: {e}"

            if error:
                retry += 1
                if retry > MAX_RETRIES:
                    logger.error(f"Upload failed after {MAX_RETRIES} retries.")
                    return None
                # Exponential backoff with random jitter
                wait = random.uniform(0, 2 ** retry)
                logger.warning(f"Retry {retry}/{MAX_RETRIES} in {wait:.1f}s: {error}")
                time.sleep(wait)
                error = None  # Reset error for next attempt

        return response

    def _set_thumbnail(self, youtube, video_id: str, thumbnail_path: str):
        """
        Set a custom thumbnail for an uploaded video.

        Requires the channel to be verified for custom thumbnails.
        Fails silently (logs warning) if the channel isn't verified.

        Args:
            youtube:        YouTube API service client.
            video_id:       YouTube video ID.
            thumbnail_path: Path to the thumbnail image (JPEG, max 2MB).
        """
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(
                    thumbnail_path, mimetype="image/jpeg"
                ),
            ).execute()
            logger.info(f"Thumbnail set for video {video_id}")
        except Exception as e:
            logger.warning(f"Failed to set thumbnail: {e}")

    def get_channel_info(self, channel_id: str) -> Optional[Dict[str, Any]]:
        """
        Get YouTube channel information (name, subscriber count, video count).

        Uses the 'mine=True' parameter to get info for the authenticated channel.

        Args:
            channel_id: Internal channel ID for credential lookup.

        Returns:
            Dict with id, title, subscribers, videos — or None on failure.
        """
        creds = get_youtube_credentials(channel_id, self.credentials_dir)
        if not creds:
            return None

        try:
            youtube = build("youtube", "v3", credentials=creds)
            response = (
                youtube.channels()
                .list(part="snippet,statistics", mine=True)
                .execute()
            )

            if response.get("items"):
                ch = response["items"][0]
                return {
                    "id": ch["id"],
                    "title": ch["snippet"]["title"],
                    "subscribers": ch["statistics"].get("subscriberCount", "0"),
                    "videos": ch["statistics"].get("videoCount", "0"),
                }
        except Exception as e:
            logger.error(f"Failed to get channel info: {e}")

        return None
