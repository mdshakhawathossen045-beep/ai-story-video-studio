"""Estimate or measure how many seconds each scene needs."""

from __future__ import annotations

from pathlib import Path


# Average narration speed (words per minute)
DEFAULT_WPM = 140
# Minimum / maximum clip length safety bounds
MIN_CLIP_SEC = 2.0
MAX_CLIP_SEC = 30.0


def get_audio_duration_seconds(audio_path: str | Path) -> float:
    """Return duration of a voiceover file in seconds."""
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Voiceover not found: {path}")

    suffix = path.suffix.lower()

    # Try mutagen first (mp3, m4a, ogg, flac, wav, etc.)
    try:
        from mutagen import File as MutagenFile

        audio = MutagenFile(str(path))
        if audio is not None and audio.info is not None and getattr(audio.info, "length", None):
            return float(audio.info.length)
    except Exception:
        pass

    # WAV fallback via stdlib
    if suffix == ".wav":
        import wave

        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate == 0:
                raise ValueError("Invalid WAV sample rate")
            return frames / float(rate)

    raise ValueError(
        f"Could not read duration for {path.name}. "
        "Use mp3, wav, m4a, ogg, or flac."
    )


def count_words(text: str) -> int:
    return len([w for w in text.replace("\n", " ").split(" ") if w.strip()])


def estimate_seconds_from_words(text: str, wpm: float = DEFAULT_WPM) -> float:
    words = count_words(text)
    if words == 0:
        return MIN_CLIP_SEC
    seconds = (words / wpm) * 60.0
    return max(MIN_CLIP_SEC, min(MAX_CLIP_SEC, round(seconds, 2)))


def allocate_scene_durations(
    scenes: list[dict],
    voiceover_path: str | Path | None = None,
    wpm: float = DEFAULT_WPM,
    total_override_sec: float | None = None,
) -> list[dict]:
    """
    Attach `duration_sec` to each scene.

    Priority:
      1) total_override_sec (manual total)
      2) voiceover file duration
      3) per-scene word-count estimate
    """
    if not scenes:
        return scenes

    word_counts = [max(1, count_words(s["text"])) for s in scenes]
    total_words = sum(word_counts)

    if total_override_sec is not None and total_override_sec > 0:
        total_sec = float(total_override_sec)
    elif voiceover_path:
        total_sec = get_audio_duration_seconds(voiceover_path)
    else:
        # Independent estimate per scene
        out = []
        for scene in scenes:
            s = dict(scene)
            s["duration_sec"] = estimate_seconds_from_words(s["text"], wpm=wpm)
            s["words"] = count_words(s["text"])
            out.append(s)
        return out

    # Distribute total audio time by word share
    out = []
    assigned = 0.0
    for i, scene in enumerate(scenes):
        s = dict(scene)
        share = word_counts[i] / total_words
        if i == len(scenes) - 1:
            # last scene gets remainder to avoid rounding drift
            dur = max(MIN_CLIP_SEC, round(total_sec - assigned, 2))
        else:
            dur = max(MIN_CLIP_SEC, round(total_sec * share, 2))
            assigned += dur
        s["duration_sec"] = dur
        s["words"] = word_counts[i]
        out.append(s)
    return out
