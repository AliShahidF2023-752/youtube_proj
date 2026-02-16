"""
=============================================================================
PIPELINE SCHEDULER — Cron-based scheduling for automated pipeline runs
=============================================================================

Uses APScheduler to run the automation pipeline for each channel on
its configured cron schedule.

SCHEDULING:
  Each channel in config.yaml has a schedule.cron field (e.g., "0 10 * * *"
  for daily at 10:00 AM). This module creates one APScheduler job per
  channel, each triggering the full pipeline.

CONCURRENCY:
  • max_instances=1 prevents overlapping runs for the same channel
  • BackgroundScheduler runs in a separate thread
  • Database sessions are created per-job (not shared between jobs)

MANUAL TRIGGERS:
  • run_now(channel_id) triggers an immediate pipeline run
  • This is useful for the admin panel "Run Now" button

CONFIG LOADING:
  The load_config() function reads config.yaml and returns it as a dict.
  Missing config file returns empty dict (uses defaults throughout).

LIFECYCLE:
  1. PipelineScheduler(config) — Initialize with config
  2. .start()                  — Register jobs and start scheduler
  3. .stop()                   — Gracefully shut down
=============================================================================
"""

import yaml
from typing import Dict, Any
from loguru import logger

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from database.connection import get_session_factory
from scheduler.pipeline import AutomationPipeline


class PipelineScheduler:
    """
    Schedule and manage automated pipeline runs for multiple channels.

    Each channel gets its own cron-triggered job that runs the full
    news-to-YouTube pipeline independently.
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the scheduler with the master configuration.

        Creates the APScheduler BackgroundScheduler and the shared
        AutomationPipeline instance.

        Args:
            config: Master configuration dict (from config.yaml).
        """
        self.config = config

        # Create the APScheduler with timezone from config (default UTC)
        self.scheduler = BackgroundScheduler(
            timezone=config.get("scheduler", {}).get("timezone", "UTC")
        )

        # Shared pipeline instance (components are initialized once, reused)
        self.pipeline = AutomationPipeline(config)

        # Session factory for creating per-job database sessions
        self._session_factory = get_session_factory()

    def setup(self):
        """
        Register scheduler jobs for all configured channels.

        Each channel gets one job with:
          - CronTrigger based on the channel's schedule.cron config
          - max_instances=1 to prevent overlapping runs
          - replace_existing=True so re-setup is idempotent
        """
        channels = self.config.get("channels", [])
        if not channels:
            logger.warning("No channels configured in config.")
            return

        for ch in channels:
            channel_id = ch.get("id", "unknown")
            cron_expr = ch.get("schedule", {}).get("cron", "0 10 * * *")

            try:
                # Parse cron expression into APScheduler trigger
                trigger = CronTrigger.from_crontab(cron_expr)

                self.scheduler.add_job(
                    self._run_pipeline,    # Function to call
                    trigger=trigger,       # Cron schedule
                    args=[ch],             # Pass channel config to pipeline
                    id=f"pipeline_{channel_id}",
                    name=f"Pipeline: {ch.get('name', channel_id)}",
                    replace_existing=True,  # Idempotent re-setup
                    max_instances=1,        # Prevent overlapping runs
                )
                logger.info(f"Scheduled channel '{channel_id}': cron={cron_expr}")

            except Exception as e:
                logger.error(f"Failed to schedule channel '{channel_id}': {e}")

    def start(self):
        """
        Start the scheduler (registers all jobs first).

        This starts the background scheduler thread. Jobs will fire
        at their configured cron times.
        """
        self.setup()
        self.scheduler.start()
        logger.info("Pipeline scheduler started.")

    def stop(self):
        """
        Stop the scheduler gracefully.

        Shuts down the APScheduler. Running jobs are NOT waited for
        (wait=False) to allow fast shutdown.
        """
        self.scheduler.shutdown(wait=False)
        logger.info("Pipeline scheduler stopped.")

    def run_now(self, channel_id: str) -> bool:
        """
        Manually trigger an immediate pipeline run for a specific channel.

        Useful for the admin panel's "Run Now" button or testing.

        Args:
            channel_id: Channel identifier to run the pipeline for.

        Returns:
            True if pipeline completed successfully, False otherwise.
        """
        channels = self.config.get("channels", [])
        channel_config = next(
            (c for c in channels if c.get("id") == channel_id), None
        )

        if not channel_config:
            logger.error(f"Channel not found in config: {channel_id}")
            return False

        return self._run_pipeline(channel_config)

    def _run_pipeline(self, channel_config: Dict[str, Any]) -> bool:
        """
        Execute the pipeline for a channel.

        Called by APScheduler at cron time, or manually via run_now().
        Creates a fresh database session for each run to avoid
        cross-job session contamination.

        Args:
            channel_config: Channel configuration dict from config.yaml.

        Returns:
            True if pipeline completed successfully, False otherwise.
        """
        # Create a fresh session for this pipeline run
        session = self._session_factory()
        try:
            return self.pipeline.run_for_channel(session, channel_config)
        except Exception as e:
            logger.error(f"Pipeline execution error: {e}")
            return False
        finally:
            # Always close the session to return the connection to the pool
            session.close()

    def get_jobs(self) -> list:
        """
        Get a list of all scheduled jobs with their next run times.

        Returns:
            List of dicts with id, name, next_run, trigger fields.
        """
        jobs = []
        for job in self.scheduler.get_jobs():
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run": str(job.next_run_time) if job.next_run_time else None,
                "trigger": str(job.trigger),
            })
        return jobs


def load_config(config_path: str = "config.yaml") -> Dict[str, Any]:
    """
    Load the master configuration from a YAML file.

    This function is safe to call even if the config file doesn't exist —
    it returns an empty dict and logs a warning, allowing the system to
    use defaults throughout.

    Args:
        config_path: Path to the YAML configuration file.

    Returns:
        Configuration dict, or empty dict on error.
    """
    try:
        with open(config_path, "r") as f:
            return yaml.safe_load(f) or {}
    except FileNotFoundError:
        logger.warning(f"Config file not found: {config_path}. Using defaults.")
        return {}
    except Exception as e:
        logger.error(f"Error loading config: {e}")
        return {}
