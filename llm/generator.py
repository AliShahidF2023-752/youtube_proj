"""
=============================================================================
LLM SCRIPT GENERATOR — Generates YouTube scripts via OpenAI-compatible API
=============================================================================

Communicates with a local LLM server (Ollama, LM Studio, or any OpenAI-
compatible API) to generate structured YouTube scripts from news articles.

ARCHITECTURE:
  1. Takes article data (title, summary, full_text) as input
  2. Fills the prompt template with article data
  3. Sends the prompt to the LLM via OpenAI Python client
  4. Parses the structured response into individual sections
  5. Returns a dict with all script components

SUPPORTED LLM SERVERS:
  • Ollama:    api_url = "http://localhost:11434/v1"
  • LM Studio: api_url = "http://localhost:1234/v1"
  • vLLM:      api_url = "http://localhost:8000/v1"
  • Any OpenAI-compatible endpoint

PARSING STRATEGY:
  The LLM is instructed to output sections with [MARKERS] like:
    [TITLE] ... [HOOK] ... [BODY] ... etc.
  These are extracted with regex using re.DOTALL for multi-line sections.

ERROR HANDLING:
  • Returns a fallback dict with the error message if LLM call fails
  • Gracefully handles partial responses (missing sections default to "")
  • Health check method to verify LLM connectivity before pipeline runs
=============================================================================
"""

import re
from typing import Dict, Any, Optional
from loguru import logger

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None
    logger.warning("openai package not installed. Install with: pip install openai")

from llm.prompts import SYSTEM_PROMPT, SCRIPT_GENERATION_PROMPT


class ScriptGenerator:
    """
    Generate YouTube scripts from news articles using a local LLM.

    Attributes:
        api_url:      Base URL of the OpenAI-compatible API.
        model:        Model name (e.g., "mistral", "llama3", "gpt-4").
        temperature:  Creativity control (0.0 = deterministic, 1.0 = creative).
        max_tokens:   Maximum response length in tokens.
        client:       OpenAI Python client instance.
    """

    def __init__(
        self,
        api_url: str,
        model: str = "mistral",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        api_key: str = "not-needed",
    ):
        """
        Initialize the script generator with LLM connection settings.

        Args:
            api_url:      Base URL for the LLM API (e.g., "http://localhost:11434/v1").
            model:        Model identifier to use for generation.
            temperature:  Sampling temperature (0.0-1.0). Higher = more creative.
            max_tokens:   Max tokens in the generated response.
            api_key:      API key (usually "not-needed" for local LLMs).

        Raises:
            ImportError: If the 'openai' package is not installed.
        """
        self.api_url = api_url
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens

        # Ensure the OpenAI client library is available
        if OpenAI is None:
            raise ImportError(
                "openai package is required. Install with: pip install openai"
            )

        # Point the OpenAI client at the local LLM server
        # The api_key is often "not-needed" for local servers but required by the client
        self.client = OpenAI(
            base_url=api_url.rstrip("/"),
            api_key=api_key,
        )
        logger.info(f"ScriptGenerator initialized: model={model}, api={api_url}")

    def generate_script(
        self,
        title: str,
        summary: str,
        full_text: str = "",
        source: str = "",
    ) -> Dict[str, Any]:
        """
        Generate a YouTube script from a news article.

        Takes article data, fills the prompt template, sends it to the LLM,
        and parses the structured response into individual components.

        Args:
            title:     Article headline.
            summary:   Short article summary.
            full_text: Full article body (truncated to 3000 chars to fit context).
            source:    Article URL (included for attribution in the prompt).

        Returns:
            Dict with keys:
              - title, hook, body, captions, commentary, description, tags
              - full_script: Raw LLM output (preserved for debugging)
              - error: Error message string (only present on failure)
        """
        # Fill the prompt template with article data
        # Truncate full_text to 3000 chars to stay within LLM context limits
        prompt = SCRIPT_GENERATION_PROMPT.format(
            title=title,
            summary=summary,
            full_text=full_text[:3000] if full_text else (summary or ""),
            source=source,
        )

        logger.info(f"Generating script for: {title[:60]}...")

        try:
            # Send the prompt to the LLM via OpenAI-compatible chat API
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )

            # Extract the raw text response
            raw_text = response.choices[0].message.content.strip()

            # Parse structured sections from the response
            parsed = self._parse_script(raw_text)
            parsed["full_script"] = raw_text

            logger.info(f"Script generated successfully: {parsed.get('title', 'N/A')[:60]}")
            return parsed

        except Exception as e:
            logger.error(f"LLM script generation failed: {e}")
            # Return a fallback dict with the error — pipeline checks for 'error' key
            return {
                "title": title,
                "hook": "",
                "body": "",
                "captions": "",
                "commentary": "",
                "description": "",
                "tags": "",
                "full_script": "",
                "error": str(e),
            }

    def _parse_script(self, text: str) -> Dict[str, str]:
        """
        Parse structured script sections from LLM output.

        Extracts content between [SECTION] markers using regex.
        Each pattern captures text from after the marker until the next
        marker or end of string.

        Args:
            text: Raw LLM output containing [SECTION] markers.

        Returns:
            Dict with section keys (title, hook, body, etc.).
            Missing sections default to empty string.
        """
        sections = {
            "title": "",
            "hook": "",
            "body": "",
            "captions": "",
            "commentary": "",
            "description": "",
            "tags": "",
        }

        # Regex patterns for each section
        # Pattern: [MARKER] followed by content until next [MARKER] or end
        # re.DOTALL allows . to match newlines (for multi-line sections)
        section_patterns = {
            "title":       r"\[TITLE\]\s*\n(.*?)(?=\n\[|$)",
            "hook":        r"\[HOOK\]\s*\n(.*?)(?=\n\[|$)",
            "body":        r"\[BODY\]\s*\n(.*?)(?=\n\[|$)",
            "captions":    r"\[CAPTIONS\]\s*\n(.*?)(?=\n\[|$)",
            "commentary":  r"\[COMMENTARY\]\s*\n(.*?)(?=\n\[|$)",
            "description": r"\[DESCRIPTION\]\s*\n(.*?)(?=\n\[|$)",
            "tags":        r"\[TAGS\]\s*\n(.*?)(?=\n\[|$)",
        }

        for key, pattern in section_patterns.items():
            match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
            if match:
                sections[key] = match.group(1).strip()

        return sections

    def health_check(self) -> bool:
        """
        Check if the LLM API server is reachable and responding.

        Attempts to list available models as a lightweight connectivity test.
        Call this before starting a pipeline run to verify LLM availability.

        Returns:
            True if the API is reachable, False otherwise.
        """
        try:
            self.client.models.list()
            return True
        except Exception as e:
            logger.warning(f"LLM health check failed: {e}")
            return False
