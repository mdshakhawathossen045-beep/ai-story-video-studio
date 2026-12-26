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


def _camera_motion_expressions(seed: int) -> tuple[str, str, str]:
    """Return varied, restrained Ken-Burns zoom and drift expressions."""
    mode = int(seed) % 4
    if mode == 0:  # Slow push in with a gentle diagonal drift.
        return (
            "min(1.0+on*0.0012,1.16)",
            "iw/2-(iw/zoom/2)+sin(on/48)*iw*0.010",
            "ih/2-(ih/zoom/2)+cos(on/62)*ih*0.007",
        )
    if mode == 1:  # Slow pull back with the drift moving the opposite way.
        return (
            "max(1.16-on*0.0012,1.0)",
            "iw/2-(iw/zoom/2)-sin(on/48)*iw*0.010",
            "ih/2-(ih/zoom/2)-cos(on/62)*ih*0.007",
        )
    if mode == 2:  # Gentle left-to-right documentary pan.
        return (
            "1.12+0.008*sin(on/55)",
            "iw/2-(iw/zoom/2)+on*0.10",
            "ih/2-(ih/zoom/2)+sin(on/70)*ih*0.006",
        )
    # Gentle vertical reveal with subtle breathing zoom.
    return (
        "1.10+0.010*sin(on/60)",
        "iw/2-(iw/zoom/2)+sin(on/65)*iw*0.006",
        "ih/2-(ih/zoom/2)+on*0.08",
    )


def _prepare_part(
    ffmpeg: str,
    src: Path,
    dest: Path,
    duration: float,
    width: int,
    height: int,
    seed: int,
    allow_generated_still: bool = False,
    fade_in: bool = True,
    fade_out: bool = True,
) -> None:
    """Render one scene to an exact-duration, cropped, silent part file."""
    duration = max(0.5, float(duration))
    is_image = src.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

    if is_image and not allow_generated_still:
        raise RuntimeError(
            f"Unapproved still image rejected in strict render: {src.name}"
        )
    # Longer, softer fades read as deliberate cinematic transitions rather than flashes.
    transition = min(0.40, max(0.20, duration * 0.08))
    fade_out_start = max(0.0, duration - transition)
    fade_in_filter = f"fade=t=in:st=0:d={transition:.3f}," if fade_in else ""
    fade_out_filter = (
        f"fade=t=out:st={fade_out_start:.3f}:d={transition:.3f},"
        if fade_out else ""
    )
    if is_image:
        # Alternate cinematic camera movement so consecutive AI scenes do not
        # all feel like the same still-image push: odd scenes push in, even scenes
        # gently pull back, with a restrained drifting camera.
        frames = max(1, int(round(duration * 30)))
        scaled_width = int(round(width * 1.22))
        scaled_height = int(round(height * 1.22))
        zoom_expr, x_expr, y_expr = _camera_motion_expressions(seed)
        vf = (
            f"scale={scaled_width}:{scaled_height}:force_original_aspect_ratio=increase,"
            f"crop={scaled_width}:{scaled_height},"
            f"zoompan=z='{zoom_expr}':"
            f"x='{x_expr}':"
            f"y='{y_expr}':"
            f"d={frames}:s={width}x{height}:fps=30,"
            "setsar=1,"
            f"{fade_in_filter}{fade_out_filter}"
            "format=yuv420p"
        )
    else:
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps=30,"
            f"{fade_in_filter}{fade_out_filter}"
            "format=yuv420p"
        )
    src_dur = 0.0 if is_image else _probe_duration(ffmpeg, src)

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

    input_args = ["-loop", "1", "-i", str(src)] if is_image else ["-i", str(src)]
    cmd = [
        ffmpeg, "-y",
        *start_args, *seek_args, *input_args,
        "-t", f"{duration:.3f}",
        "-vf", vf,
        "-r", "30",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-movflags", "+faststart", str(dest),
    ]
    _run(cmd, label=f"clip {src.name}")


def _join_with_transitions(
    ffmpeg: str,
    parts: list[Path],
    durations: list[float],
    out: Path,
) -> None:
    """Join scene clips with short cross-dissolves and preserve total runtime."""
    if not parts or len(parts) != len(durations):
        raise ValueError("Scene parts and durations must be non-empty and match.")

    scene_durations = [max(0.5, float(value)) for value in durations]
    total = sum(scene_durations)
    if len(parts) == 1:
        fade = min(0.30, scene_durations[0] / 2)
        graph = (
            f"[0:v]settb=AVTB,setpts=PTS-STARTPTS,"
            f"fade=t=out:st={max(0.0, total - fade):.3f}:d={fade:.3f},"
            "format=yuv420p[vout]"
        )
        inputs = ["-i", str(parts[0])]
    else:
        transition = min(0.28, max(0.12, min(scene_durations) * 0.12))
        inputs: list[str] = []
        filters: list[str] = []
        for index, part in enumerate(parts):
            inputs.extend(["-i", str(part)])
            filters.append(
                f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS,fps=30,"
                f"format=yuv420p[v{index}]"
            )
        previous = "[v0]"
        for index in range(1, len(parts)):
            offset = sum(scene_durations[:index]) - transition * index
            label = f"[x{index}]"
            filters.append(
                f"{previous}[v{index}]xfade=transition=fade:"
                f"duration={transition:.3f}:offset={max(0.0, offset):.3f}{label}"
            )
            previous = label
        overlap = transition * (len(parts) - 1)
        fade = min(0.30, scene_durations[-1] / 2)
        filters.append(
            f"{previous}tpad=stop_mode=clone:stop_duration={overlap:.3f},"
            f"trim=duration={total:.3f},setpts=PTS-STARTPTS,"
            f"fade=t=out:st={max(0.0, total - fade):.3f}:d={fade:.3f},"
            "format=yuv420p[vout]"
        )
        graph = ";".join(filters)

    _run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            *inputs, "-filter_complex", graph, "-map", "[vout]",
            "-an", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-movflags", "+faststart", str(out),
        ],
        label="cinematic scene cross-dissolves",
    )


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

    usable: list[tuple[Path, float, int, bool]] = []
    for i, row in enumerate(clips):
        if row.get("status") != "downloaded":
            continue
        rel = row.get("file") or ""
        path = project_dir / rel
        if not path.exists():
            continue
        dur = float(row.get("duration_sec_needed") or 3.0)
        usable.append((path, dur, i + 1, bool(row.get("generated_still") and row.get("source") == "cloudflare_ai")))

    if not usable:
        raise ValueError("No downloaded clips available to assemble.")

    ffmpeg = get_ffmpeg()

    # The voice is the master clock: never let the visuals end the narration.
    # If scenes/gaps fall short of the voice length, stretch the last shot so
    # -shortest in the mux can never clip spoken words.
    narration = Path(narration) if narration else None
    narration_dur = _probe_duration(ffmpeg, narration) if narration and narration.exists() else 0.0
    if narration_dur > 0:
        want = narration_dur + 1.4  # leave room for the final caption hold
        got = sum(d for _, d, _, _ in usable)
        if want > got:
            path, dur, seed, generated_still = usable[-1]
            usable[-1] = (path, dur + (want - got), seed, generated_still)

    total_steps = len(usable) + 4

    with tempfile.TemporaryDirectory(prefix="svs_assemble_") as tmp:
        tmp_path = Path(tmp)
        parts: list[Path] = []
        for i, (src, dur, seed, generated_still) in enumerate(usable, start=1):
            part = tmp_path / f"part_{i:03d}.mp4"
            progress(f"Clip {i}/{len(usable)} → {dur:.1f}s", i - 1, total_steps)
            _prepare_part(
                ffmpeg, src, part, dur, width, height, seed,
                allow_generated_still=generated_still,
                fade_in=False,
                fade_out=False,
            )
            parts.append(part)

        silent_video = tmp_path / "video_silent.mp4"
        progress("Joining scenes with cinematic cross-dissolves...", len(usable), total_steps)
        _join_with_transitions(
            ffmpeg, parts, [duration for _, duration, _, _ in usable], silent_video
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
                length=float(sum(d for _, d, _, _ in usable)),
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