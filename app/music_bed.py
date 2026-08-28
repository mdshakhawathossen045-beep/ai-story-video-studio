"""
Background music for auto videos.

Priority:
  1. Any track the user drops in <project>/music/  or  ./music/  (mp3/wav/ogg/m4a)
  2. A synthesized ambient pad (FFmpeg lavfi) tuned to the story mood.

Ducking: music is loud in the silent gaps between narration and ducks under
the voice automatically (deterministic volume expression).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

MUSIC_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"}

_MOODS: dict[str, dict] = {
    "neutral": {"note_offsets": [0, 7, 12, 16], "depth": 0.35},
    "calm": {"note_offsets": [0, 7, 12, 16], "depth": 0.25},
    "sad": {"note_offsets": [-2, 5, 10, 12], "depth": 0.30},
    "emotional": {"note_offsets": [-2, 5, 10, 12], "depth": 0.40},
    "suspense": {"note_offsets": [-12, -7, 0, 7], "depth": 0.60},
    "horror": {"note_offsets": [-12, -7, 0, 5], "depth": 0.75},
    "epic": {"note_offsets": [-5, 0, 7, 12], "depth": 0.25},
    "happy": {"note_offsets": [0, 7, 12, 16], "depth": 0.15},
    "romantic": {"note_offsets": [-2, 5, 10, 12], "depth": 0.30},
}
DEFAULT_MOOD = "neutral"


def find_music(project_dir: str | Path | None = None) -> Path | None:
    """Return the first usable music file, or None."""
    dirs: list[Path] = []
    if project_dir:
        dirs.append(Path(project_dir) / "music")
    dirs.append(Path("music"))
    found: list[Path] = []
    for d in dirs:
        if not d.exists():
            continue
        for f in sorted(d.iterdir()):
            if f.suffix.lower() in MUSIC_EXTS and f.is_file():
                found.append(f)
    return found[0] if found else None


def _freq(base: float, semitone: int) -> float:
    return base * (2 ** (semitone / 12.0))


def synthesize_ambient(
    ffmpeg: str, out_path: str | Path, duration: float, mood: str = DEFAULT_MOOD
) -> Path:
    """Render a soft chord-pad bed of the requested length."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(2.0, float(duration))

    cfg = _MOODS.get((mood or "").lower(), _MOODS[DEFAULT_MOOD])
    base = 110.0  # A2

    filt = (
        "[0:a][1:a][2:a][3:a]amix=inputs=4:normalize=0:dropout_transition=0,"
        f"volume=0.16,tremolo=f=0.11:d={cfg['depth']},"
        "lowpass=f=900,aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
        f"afade=t=in:st=0:d=1.6,afade=t=out:st={max(0.0, duration - max(1.0, duration * 0.08)):.3f}:"
        f"d={max(1.0, duration * 0.08):.3f}[aout]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"sine=frequency={_freq(base, cfg['note_offsets'][0]):.3f}:duration={duration:.3f}",
        "-f", "lavfi", "-i", f"sine=frequency={_freq(base, cfg['note_offsets'][1]):.3f}:duration={duration:.3f}",
        "-f", "lavfi", "-i", f"sine=frequency={_freq(base, cfg['note_offsets'][2]):.3f}:duration={duration:.3f}",
        "-f", "lavfi", "-i", f"sine=frequency={_freq(base, cfg['note_offsets'][3]):.3f}:duration={duration:.3f}",
        "-filter_complex", filt,
        "-map", "[aout]",
        "-c:a", "libmp3lame", "-b:a", "128k", str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"Music synth failed: {(proc.stderr or '')[-800:]}")
    return out_path


def duck_volume_expression(
    spans: list, base: float = 0.09, lift: float = 0.20, edge: float = 0.10
) -> str:
    """
    Build an ffmpeg `volume` eval expression: base (ducked) everywhere,
    lifted in the silence between narration spans.

    spans: voice-active (start, end) seconds.
    """
    if not spans:
        return str(round(base, 4))
    gaps: list[tuple[float, float]] = []
    sorted_spans = sorted((float(s.start), float(s.end)) for s in spans)
    prev_end = sorted_spans[0][1]
    for s, e in sorted_spans[1:]:
        if s > prev_end:
            gaps.append((prev_end, s))
        prev_end = max(prev_end, e)

    expr = f"{base:.4f}"
    for gs, ge in gaps:
        gs = max(0.0, gs + edge)
        ge = max(gs + 0.1, ge - edge)
        expr += f"+{lift:.4f}*if(between(t,{gs:.3f},{ge:.3f}),1,0)"
    return expr


def mix_with_ducking(ffmpeg: str, voice_path: Path, music_path: Path, out_path: Path, expr: str) -> None:
    """Mix voice (full) + ducked music into a PCM wav for the final mux."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    filt = (
        f"[1:a]volume='{expr}':eval=frame,"
        "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[m];"
        "[0:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[v];"
        "[v][m]amix=inputs=2:duration=first:dropout_transition=0[aout]"
    )
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(voice_path),
        "-i", str(music_path),
        "-filter_complex", filt,
        "-map", "[aout]",
        "-c:a", "pcm_s16le", str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"Music mix failed: {(proc.stderr or '')[-800:]}")