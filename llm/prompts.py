"""
=============================================================================
LLM PROMPTS — Template strings for YouTube script generation
=============================================================================

Contains all prompt templates used by the ScriptGenerator to communicate
with the local LLM (Ollama/LM Studio/OpenAI-compatible API).

TEMPLATE STRUCTURE:
  • SYSTEM_PROMPT          — Sets the LLM persona and behavior rules
  • SCRIPT_GENERATION_PROMPT — Main template for single-article scripts
  • MULTI_NEWS_PROMPT       — Template for multi-story roundup scripts

OUTPUT FORMAT:
  The LLM is instructed to return structured output with section markers:
    [TITLE], [HOOK], [BODY], [CAPTIONS], [COMMENTARY], [DESCRIPTION], [TAGS]

  These markers are parsed by ScriptGenerator._parse_script() using regex.

CUSTOMIZATION:
  • Modify prompts here to change script style, length, or tone
  • The {placeholders} are filled by Python's str.format() at runtime
  • Keep section markers exactly as [SECTION_NAME] for parsing compatibility
=============================================================================
"""

# ─── System Prompt ────────────────────────────────────────────────────────────
# This is sent as the "system" message in every LLM API call.
# It establishes the LLM's persona and universal behavior rules.
SYSTEM_PROMPT = """You are a professional YouTube scriptwriter specializing in news commentary.
Your scripts are engaging, transformative, and original — suitable for YouTube monetization.
You never copy content verbatim; instead, you analyze, explain, and add commentary.
Your tone is conversational yet authoritative."""

# ─── Single-Article Script Generation ─────────────────────────────────────────
# Used for generating a script from one news article.
# Placeholders: {title}, {source}, {summary}, {full_text}
SCRIPT_GENERATION_PROMPT = """Create an engaging YouTube script based on the following news article.

=== NEWS ARTICLE ===
Title: {title}
Source: {source}
Summary: {summary}
Full Text:
{full_text}
====================

Generate a YouTube script with the following structure. Return your response in this EXACT format:

[TITLE]
An engaging, clickable YouTube video title (max 70 characters)

[HOOK]
A 2-3 sentence attention-grabbing opening that hooks the viewer immediately.
Use questions, surprising facts, or bold statements.

[BODY]
The main script body (300-600 words). Include:
- Clear explanation of the news
- Your unique commentary and analysis
- Analogies or examples to help viewers understand
- Transitions between points
Write this as spoken dialogue — natural, conversational, with pauses indicated by "..."

[CAPTIONS]
Key phrases for on-screen captions/text overlays (one per line, max 8):
- Caption 1
- Caption 2
...

[COMMENTARY]
2-3 sentences of closing commentary summarizing your perspective.
End with a call to action (subscribe, comment, etc.)

[DESCRIPTION]
A YouTube video description (2-3 sentences) with relevant context.

[TAGS]
Comma-separated tags relevant to this video (max 15 tags)

IMPORTANT RULES:
- Script must be TRANSFORMATIVE — add analysis, opinion, and context
- Never copy text verbatim from the source
- Keep language natural and conversational
- Script must be safe for YouTube monetization (no hate, violence, misinformation)
- Include natural pauses (...) and emphasis (*word*) markers
"""

# ─── Multi-News Roundup Script ────────────────────────────────────────────────
# Used for generating a script that covers multiple news stories.
# Placeholder: {stories} (pre-formatted multi-story text)
MULTI_NEWS_PROMPT = """Create a YouTube script that covers multiple news stories in a news roundup format.

=== NEWS STORIES ===
{stories}
====================

Generate a script covering all stories with smooth transitions between them.
Use the same format as above: [TITLE], [HOOK], [BODY], [CAPTIONS], [COMMENTARY], [DESCRIPTION], [TAGS].
"""
