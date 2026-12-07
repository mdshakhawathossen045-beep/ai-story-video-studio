"""Split a story/script into ordered scenes for video search."""

from __future__ import annotations

import re
from pathlib import Path


SCENE_MARKERS = re.compile(
    r"(?im)^(?:scene\s*\d+\s*[:.\-]|clip\s*\d+\s*[:.\-]|#\s*\d+\s*[:.\-]|---+\s*$)"
)



def load_script(path_or_text: str) -> str:
    """Load script from a file path, or treat input as raw text."""
    raw = path_or_text.strip()
    if not raw:
        return ""
    if "\n" not in raw and len(raw) < 240:
        p = Path(raw)
        try:
            if p.is_file():
                return p.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return raw
    


def _split_by_paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n+", text)
    return [p.strip() for p in parts if p.strip()]


def _split_by_sentences(text: str, max_chars: int = 220) -> list[str]:
    """Group sentences into scene-sized chunks."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    sentences = [s.strip() for s in sentences if s.strip()]
    if not sentences:
        return [text.strip()] if text.strip() else []

    chunks: list[str] = []
    buf = ""
    for sent in sentences:
        if not buf:
            buf = sent
        elif len(buf) + 1 + len(sent) <= max_chars:
            buf = f"{buf} {sent}"
        else:
            chunks.append(buf)
            buf = sent
    if buf:
        chunks.append(buf)
    return chunks


def _extract_search_query(scene_text: str, max_words: int = 6) -> str:
    """
    Build a short stock-video search query from scene text.
    Prefer concrete nouns; drop filler words.
    """
    stop = {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
        "been", "being", "this", "that", "these", "those", "it", "its", "we",
        "you", "they", "he", "she", "i", "my", "your", "our", "their", "his",
        "her", "not", "no", "so", "if", "then", "than", "into", "about",
        "just", "like", "can", "will", "would", "could", "should", "have",
        "has", "had", "do", "does", "did", "very", "more", "most", "also",
        "there", "here", "when", "where", "what", "which", "who", "how",
        "while", "after", "before", "over", "under", "again", "once", "el",
        "la", "los", "las", "un", "una", "y", "o", "de", "del", "en", "con",
        "por", "para", "que", "es", "son", "se", "al", "lo", "su", "sus",
        "mi", "tu", "nos", "les", "una", "como", "más", "mas", "muy",
    }

    # If user provided "query: ..." line, use it
    m = re.search(r"(?im)^\s*query\s*:\s*(.+)$", scene_text)
    if m:
        return m.group(1).strip()

    # First line often is the visual description
    first_line = scene_text.strip().splitlines()[0]
    # Drop leading labels like "Scene 1:"
    first_line = re.sub(r"(?i)^(scene|clip|part)\s*\d+\s*[:.\-]\s*", "", first_line)

    words = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+", first_line)
    kept = [w for w in words if w.lower() not in stop and len(w) > 2]
    if not kept:
        kept = words[:max_words]
    return " ".join(kept[:max_words]).strip() or "nature landscape"


def parse_script(
    script: str,
    max_scenes: int | None = None,
    max_chars_per_scene: int = 220,
) -> list[dict]:
    """
    Parse a story into ordered scenes.

    Supported formats:
      1) Explicit markers:
            Scene 1: city skyline at night
            Narration text...

            Scene 2: laptop on desk
            ...

      2) Blank-line paragraphs (each paragraph = one scene)

      3) Plain text (auto-chunk by sentences)
    """
    script = script.strip()
    if not script:
        return []

    scenes: list[str] = []

    # Explicit scene markers
    if SCENE_MARKERS.search(script):
        # Split while keeping content after markers
        parts = re.split(
            r"(?im)^(?:scene\s*\d+\s*[:.\-]\s*|clip\s*\d+\s*[:.\-]\s*|#\s*\d+\s*[:.\-]\s*|---+\s*$)",
            script,
        )
        # If script starts with marker, first part may be empty
        for part in parts:
            part = part.strip()
            if part:
                scenes.append(part)
    else:
        paras = _split_by_paragraphs(script)
        if len(paras) >= 2:
            scenes = paras
        else:
            scenes = _split_by_sentences(script, max_chars=max_chars_per_scene)

    if max_scenes is not None:
        scenes = scenes[:max_scenes]

    result = []
    for i, text in enumerate(scenes, start=1):
        query = _extract_search_query(text)
        result.append(
            {
                "index": i,
                "text": text,
                "search_query": query,
            }
        )
    return result
