"""Split a story/script into narration scenes and visual search hints."""
from __future__ import annotations
import re
from pathlib import Path

SCENE_HEADER_RE = re.compile(
    r"^\s*(?:"
    r"\[\s*(?:scene|clip|part)\s*\d+\s*[:.\-–—]?\s*(.*?)\s*\]"
    r"|(?:scene|clip|part)\s*\d+\s*[:.\-–—]\s*(.*?)"
    r")\s*$", re.IGNORECASE,
)
DIRECTIVE_TOKEN_RE = re.compile(r"\[(?:subtitles?|captions?)\s*:\s*(?:on|off)\s*\]", re.I)
DIRECTIVE_RE = re.compile(r"^\s*" + DIRECTIVE_TOKEN_RE.pattern + r"\s*$", re.I)

# Production prompts may label narration in several common ways.
# Accept Markdown bold headings and numbered direction sections.
_PROMPT_STOP_NAMES = (
    r"visual\s+storytelling|visual\s+quality|visual\s+direction|visuals?|"
    r"voice(?:\s*/\s*narration)?(?:\s+direction)?|"
    r"caption\s+direction|subtitle(?:s)?(?:\s+direction)?|"
    r"camera(?:\s+and\s+editing)?|audio\s+and\s+editing|"
    r"editing\s+direction|final\s+(?:quality|goal)|output(?:\s+(?:requirements|format))?"
)
PROMPT_SECTION_STOP_RE = re.compile(
    rf"^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:\d+[.)]\s*)?(?:{_PROMPT_STOP_NAMES})"
    r"(?:\s+[—–:-].*)?(?:\*\*)?\s*$",
    re.IGNORECASE,
)
STORY_SCRIPT_HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:story\s+(?:script|/\s*narration)|narration)"
    r"\s*:?(?:\*\*)?\s*$", re.IGNORECASE
)

def _trim_wrapping_quotes(text: str) -> str:
    """Remove one pair of quotation marks around a labeled narration block."""
    value = (text or "").strip()
    pairs = {'"': '"', "'": "'", "“": "”", "‘": "’"}
    if len(value) >= 2 and value[0] in pairs and value[-1] == pairs[value[0]]:
        return value[1:-1].strip()
    return value


def extract_story_script(text: str) -> str:
    """Extract only narration from structured prompts, including flattened UI input."""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = raw.splitlines()
    start = next((i for i, line in enumerate(lines) if STORY_SCRIPT_HEADING_RE.match(line)), None)
    if start is not None:
        body = []
        for line in lines[start + 1:]:
            # Markdown section headings are common in multi-line prompts.
            # Treat a heading as a production-direction boundary even when
            # punctuation/number formatting differs from the strict pattern.
            heading = re.sub(r"^\s*#{1,6}\s*", "", line).strip()
            heading = re.sub(r"^\*\*|\*\*$", "", heading).strip()
            heading = re.sub(r"^\d+[.)]\s*", "", heading).strip()
            if PROMPT_SECTION_STOP_RE.match(line) or re.match(
                r"(?i)^(?:visual|voice|caption|subtitle|camera|audio|editing|final|output)\b",
                heading,
            ):
                break
            body.append(line)
        return _trim_wrapping_quotes("\n".join(body))

    # GitHub's workflow-dispatch form can collapse the entire prompt into one
    # line. In that case the line-based heading checks above cannot see the
    # section labels, so locate the Story Script label inline and stop at the
    # next known production-direction heading.
    story_match = re.search(
        r"(?i)(?:^|\s)(?:#{1,6}\s*)?(?:\*\*)?(?:story\s+"
        r"(?:script|/\s*narration)|narration)\s*:?(?:\*\*)?[ \t]*",
        raw,
    )
    if not story_match:
        return raw.strip()
    body = raw[story_match.end():]
    stop_match = re.search(
        rf"(?i)\s+(?:#{1,6}\s*)?(?:\*\*)?(?:\d+[.)]\s*)?"
        rf"(?:{_PROMPT_STOP_NAMES})(?:\s*[:—–-][^*]*)?(?:\*\*)?(?=\s|$)",
        body,
    )
    if stop_match:
        body = body[:stop_match.start()]
    return _trim_wrapping_quotes(body)

def strip_caption_directives(text: str) -> str:
    """Remove caption control tokens wherever they occur, including flattened input."""
    return re.sub(r"\s*" + DIRECTIVE_TOKEN_RE.pattern + r"\s*", " ", str(text or ""), flags=re.I).strip()

def load_script(path_or_text: str) -> str:
    raw = (path_or_text or "").strip()
    if not raw:
        return ""
    if "\n" not in raw and len(raw) < 240:
        path = Path(raw)
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return raw

def _split_by_paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]

def _split_by_sentences(text: str, max_chars: int = 220) -> list[str]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]
    if not sentences:
        return [text.strip()] if text.strip() else []
    # Each complete sentence is its own visual beat. Combining several
    # short sentences into one scene caused the same generated image to remain
    # on screen for the whole narration (even when the story described new events).
    # Split unusually long sentences into readable chunks without merging beats.
    chunks = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            chunks.append(sentence)
            continue
        words = sentence.split()
        buffer = ""
        for word in words:
            candidate = f"{buffer} {word}".strip()
            if buffer and len(candidate) > max_chars:
                chunks.append(buffer)
                buffer = word
            else:
                buffer = candidate
        if buffer:
            chunks.append(buffer)
    return chunks

def _extract_search_query(scene_text: str, max_words: int = 6) -> str:
    words = re.findall(r"[A-Za-z][A-Za-z'-]{2,}", (scene_text or "").lower())
    stop = {"the","and","for","with","that","this","was","were","are","is","in","on","at","to","of","a","an","as","by","from","it","its","they","their","he","she","his","her","we","you","but","or","be","been","being","have","has","had","will","would","could","should","along","still","also"}
    result = []
    for word in words:
        if word not in stop and word not in result:
            result.append(word)
        if len(result) >= max_words:
            break
    return " ".join(result) or "historical documentary"

def _explicit_scenes(script: str) -> list[tuple[str, str]] | None:
    scenes: list[tuple[str, str]] = []
    current_visual: str | None = None
    current_lines: list[str] = []
    found = False

    # Workflow-dispatch text can be flattened into one line by the UI.
    # Split every bracketed scene heading onto its own line and start the
    # following narration on a new line before using the line-based parser.
    normalized = re.sub(
        r"(\[\s*(?:scene|clip|part)\s*\d+[^\]]*\])",
        lambda match: "\n\n" + match.group(1) + "\n",
        script.replace("\r\n", "\n").replace("\r", "\n"),
        flags=re.IGNORECASE,
    )

    def finish() -> None:
        nonlocal current_visual, current_lines
        if current_visual is not None:
            narration = " ".join(x.strip() for x in current_lines if x.strip())
            scenes.append((current_visual.strip(), narration.strip()))
        current_visual, current_lines = None, []

    for line in normalized.splitlines():
        stripped = line.strip()
        if not stripped or DIRECTIVE_RE.match(stripped):
            continue
        match = SCENE_HEADER_RE.match(stripped)
        if match:
            finish()
            found = True
            current_visual = (match.group(1) or match.group(2) or "").strip()
            continue
        if current_visual is not None and not re.match(r"^query\s*:", stripped, re.I):
            current_lines.append(stripped)
    if not found:
        return None
    finish()
    return scenes

def parse_script(script: str, max_scenes: int | None = None, max_chars_per_scene: int = 220) -> list[dict]:
    """Parse explicit scene headings, blank-line paragraphs, or plain prose.

    Visual headings become search metadata and are never included in narration.
    """
    script = strip_caption_directives(extract_story_script(script or "")).strip()
    if not script:
        return []
    explicit = _explicit_scenes(script)
    if explicit is not None:
        parsed = explicit
    else:
        # Preserve blank lines: they delimit separate narration paragraphs.
        # Filtering empty lines here collapses all paragraphs into one scene.
        lines = [
            line for line in script.replace("\r\n", "\n").replace("\r", "\n").splitlines()
            if not DIRECTIVE_RE.match(line.strip())
        ]
        clean_text = "\n".join(lines).strip()
        paragraphs = _split_by_paragraphs(clean_text)
        chunks = paragraphs if len(paragraphs) >= 2 else _split_by_sentences(clean_text, max_chars_per_scene)
        parsed = [("", chunk) for chunk in chunks]

    result = []
    for visual, narration in parsed:
        if not narration:
            continue
        result.append({
            "index": len(result) + 1,
            "text": narration,
            "narration": narration,
            "visual": visual,
            "search_query": _extract_search_query(f"{visual} {narration}".strip()),
        })
    return result[:max_scenes] if max_scenes is not None else result
