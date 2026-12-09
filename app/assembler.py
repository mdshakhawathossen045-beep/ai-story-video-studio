"""
FFmpeg render engine for auto videos.

Per blueprint:
- every stock clip's audio is removed (only voice + optional music survive)
- each clip is trimmed to EXACTLY its scene duration (which the voice set),
  pulling a varied window from the source instead of always starting at 0
- landscape footage is center-cropped to the target aspect ratio
- hard cuts between scenes by default
- captions are burned in from an .ass file
- background music (optional) is ducked under the voice
- output: H.264 + AAC, 30 fps, faststart
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from app.music_bed import duck_volume_expression

ProgressCb = Callable[[str, int, int], None] | None


def get_ffmpeg() -> str:
    which = shutil.which("ffmpeg")
    if which:
        return which
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:
        raise RuntimeError("FFmpeg not found. Install with: pip install imageio-ffmpeg") from e


def ffmpeg_available() -> bool:
    try:
        get_ffmpeg()
        return True
    except Exception:
        return False


def _run(cmd: list[str], label: str = "ffmpeg") -> None:
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "")[-2000:]
        raise RuntimeError(f"{label} failed (code {proc.returncode}):\n{err}")


def _probe_duration(ffmpeg: str, path: Path) -> float:
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", proc.stderr or "")
    if not m:
        return 0.0
    h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mn * 60 + s


def _prepare_part(
    ffmpeg: str,
    src: Path,
    dest: Path,
    duration: float,
    width: int,
    height: int,
    seed: int,
) -> None:
    """Render one scene to an exact-duration, cropped, silent part file."""
    duration = max(0.5, float(duration))
    is_image = src.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

    if is_image:
        # A still photo cannot become real footage, so add subtle animated
        # underwater bubble rings over the slow camera move.
        frames = max(1, int(duration * 30))
        base_vf = (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='min(zoom+0.0011,1.16)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps=30"
        )
        bubbles = [
            ("0.16", "0.90", "4.5", "24", "68"),
            ("0.31", "0.70", "3.5", "19", "58"),
            ("0.49", "0.98", "5.5", "31", "76"),
            ("0.67", "0.82", "3.0", "22", "54"),
            ("0.83", "0.95", "4.0", "27", "64"),
            ("0.92", "0.60", "2.5", "17", "48"),
        ]
        alphas = []
        for x, phase, radius, speed, opacity in bubbles:
            cx = f"(W*{x}+sin(T*0.7+{phase})*W*0.012)"
            cy = f"(H-mod(T*{speed}+H*{phase},H))"
            dist = f"hypot(X-{cx},Y-{cy})"
            alphas.append(f"if(between({dist},{radius},{float(radius)+1.8}),{opacity},0)")
        alpha_expr = alphas[0]
        for expr in alphas[1:]:
            alpha_expr = f"max({alpha_expr},{expr})"
        filter_complex = (
            f"[0:v]{base_vf}[base];"
            f"color=c=black@0.0:s={width}x{height}:r=30:d={duration:.3f},"
            f"format=rgba,geq=r='255':g='255':b='255':a='{alpha_expr}'[bubbles];"
            f"[base][bubbles]overlay=shortest=1:format=auto,format=yuv420p[outv]"
        )
        cmd = [
            ffmpeg, "-y",
            "-loop", "1", "-i", str(src),
            "-t", f"{duration:.3f}",
            "-filter_complex", filter_complex,
            "-map", "[outv]",
            "-r", "30",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-movflags", "+faststart", str(dest),
        ]
        _run(cmd, label=f"image {src.name}")
        return

    if is_image:
        raise RuntimeError(
            f"Still image rejected in strict video-only render: {src.name}"
        )
    transition = min(0.22, max(0.08, duration / 8.0))
    fade_out_start = max(0.0, duration - transition)
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps=30,"
        f"fade=t=in:st=0:d={transition:.3f},"
        f"fade=t=out:st={fade_out_start:.3f}:d={transition:.3f},"
        "format=yuv420p"
    )
    src_dur = _probe_duration(ffmpeg, src)

    if src_dur > 0 and src_dur <= duration + 0.5:
        # Source shorter than needed → loop the whole thing.
        start_args = ["-stream_loop", "-1"]
        seek_args: list[str] = []
    else:
        # Source longer than needed → pull a varied window near the start.
        fracs = [0.0, 0.14, 0.27, 0.40]
        frac = fracs[seed % len(fracs)]
        max_start = max(0.0, src_dur - duration)
        start = min(max_start, max_start * frac) if max_start else 0.0
        start_args = []
        seek_args = ["-ss", f"{start:.3f}"]

    cmd = [
        ffmpeg, "-y",
        *start_args, *seek_args, "-i", str(src),
        "-t", f"{duration:.3f}",
        "-vf", vf,
        "-r", "30",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-movflags", "+faststart", str(dest),
    ]
    _run(cmd, label=f"clip {src.name}")


def _burn_captions(
    ffmpeg: str, video: Path, ass_path: Path, out: Path, cwd: Path
) -> None:
    """Burn an .ass file. Filename is used bare (relative to cwd) so Windows
    drive colons never appear inside the filtergraph."""
    local_ass = cwd / "captions.ass"
    try:
        shutil.copy2(ass_path, local_ass)
    except Exception:  # noqa: BLE001
        local_ass = ass_path.resolve()
    proc = subprocess.run(
        [
            ffmpeg, "-y",
            "-i", str(video),
            "-vf", f"ass={local_ass.name}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-an",
            "-movflags", "+faststart", str(out),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd),
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "")[-2000:]
        raise RuntimeError(f"burn captions failed (code {proc.returncode}):\n{err}")


def assemble_auto(
    project_dir: str | Path,
    clips: list[dict[str, Any]],
    narration: str | Path | None = None,
    captions_path: str | Path | None = None,
    music_path: str | Path | None = None,
    duck_spans: list | None = None,
    width: int = 1920,
    height: int = 1080,
    output_name: str = "final.mp4",
    progress_callback: ProgressCb = None,
) -> Path:
    """Assemble the finished MP4 from scene rows."""
    project_dir = Path(project_dir)
    out_path = project_dir / output_name

    def progress(msg: str, cur: int = 0, total: int = 0) -> None:
        if progress_callback:
            try:
                progress_callback(msg, cur, total)
            except Exception:
                pass

    usable: list[tuple[Path, float, int]] = []
    for i, row in enumerate(clips):
        if row.get("status") != "downloaded":
            continue
        rel = row.get("file") or ""
        path = project_dir / rel
        if not path.exists():
            continue
        dur = float(row.get("duration_sec_needed") or 3.0)
        usable.append((path, dur, i + 1))

    if not usable:
        raise ValueError("No downloaded clips available to assemble.")

    ffmpeg = get_ffmpeg()

    # The voice is the master clock: never let the visuals end the narration.
    # If scenes/gaps fall short of the voice length, stretch the last shot so
    # -shortest in the mux can never clip spoken words.
    narration = Path(narration) if narration else None
    narration_dur = _probe_duration(ffmpeg, narration) if narration and narration.exists() else 0.0
    if narration_dur > 0:
        want = narration_dur + 0.2
        got = sum(d for _, d, _ in usable)
        if want > got:
            path, dur, seed = usable[-1]
            usable[-1] = (path, dur + (want - got), seed)

    total_steps = len(usable) + 4

    with tempfile.TemporaryDirectory(prefix="svs_assemble_") as tmp:
        tmp_path = Path(tmp)
        parts: list[Path] = []
        for i, (src, dur, seed) in enumerate(usable, start=1):
            part = tmp_path / f"part_{i:03d}.mp4"
            progress(f"Clip {i}/{len(usable)} → {dur:.1f}s", i - 1, total_steps)
            _prepare_part(ffmpeg, src, part, dur, width, height, seed)
            parts.append(part)

        list_file = tmp_path / "concat.txt"
        list_file.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8"
        )
        silent_video = tmp_path / "video_silent.mp4"
        progress("Joining scenes with cinematic fade transitions...", len(usable), total_steps)
        _run(
            [
                ffmpeg, "-y", "-f", "concat", "-safe", "0",
                "-i", str(list_file), "-c", "copy", str(silent_video),
            ],
            label="concat",
        )

        video_for_mux = silent_video
        if captions_path and Path(captions_path).exists():
            progress("Burning captions...", len(usable) + 1, total_steps)
            captioned = tmp_path / "captioned.mp4"
            _burn_captions(ffmpeg, silent_video, Path(captions_path), captioned, tmp_path)
            video_for_mux = captioned

        narration = Path(narration) if narration else None
        if narration and narration.exists():
            progress("Mixing voice + music...", len(usable) + 2, total_steps)
            music = Path(music_path) if music_path else None
            mixed = tmp_path / "mixed_audio.wav"
            _build_audio(
                ffmpeg,
                voice=narration,
                music=music,
                out=mixed,
                duck_spans=duck_spans,
                length=float(sum(d for _, d, _ in usable)),
            )
            _mux(ffmpeg, video_for_mux, mixed, out_path)
        else:
            progress("Exporting (no narration)...", len(usable) + 3, total_steps)
            if video_for_mux != out_path:
                video_for_mux.replace(out_path)

    if not out_path.exists() or out_path.stat().st_size < 1000:
        raise RuntimeError("Assembly finished but output looks empty.")
    progress(f"Done → {out_path.name}", total_steps, total_steps)
    return out_path


def _build_audio(
    ffmpeg: str,
    voice: Path,
    music: Path | None,
    out: Path,
    duck_spans: list | None,
    length: float,
) -> None:
    """Mux voice (+ ducked music) to a full-length PCM track."""
    expr = duck_volume_expression(list(duck_spans or [])) if music else None
    dur = f"{max(0.0, float(length)):.3f}"

    if music:
        filt = (
            f"[1:a]volume='{expr}':eval=frame,"
            "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[m];"
            "[0:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[v];"
            f"[v][m]amix=inputs=2:duration=longest:dropout_transition=0,"
            f"apad,atrim=0:{dur}[aout]"
        )
        inputs = ["-i", str(voice), "-i", str(music)]
    else:
        filt = (
            "[0:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
            f"apad,atrim=0:{dur}[aout]"
        )
        inputs = ["-i", str(voice)]

    _run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            *inputs,
            "-filter_complex", filt,
            "-map", "[aout]",
            "-c:a", "pcm_s16le", str(out),
        ],
        label="audio mix",
    )


def _mux(ffmpeg: str, video: Path, audio: Path, out_path: Path) -> None:
    _run(
        [
            ffmpeg, "-y",
            "-i", str(video),
            "-i", str(audio),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart", str(out_path),
        ],
        label="mux final",
    )