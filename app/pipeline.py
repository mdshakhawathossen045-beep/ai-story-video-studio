"""
One-click pipeline: script → voice → timed scenes → footage → render.

  1. Scene planning  (OpenRouter AI director if key set, else local parser)
  2. TTS narration with word-level timestamps          (Edge-TTS)
  3. Voice → scene alignment (the voice is the master clock)
  4. Stock search + download                           (multi-provider)
  5. Captions (styled .ass + .srt)                     (word-accurate)
  6. Background music + ducking                        (file or ambient)
  7. FFmpeg render → final.mp4
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.assembler import assemble_auto, ffmpeg_available, get_ffmpeg
from app.multi_source import MultiSourceClient
from app.paths import make_unique_run_dir
from app.script_parser import load_script, parse_script
from app.timing import allocate_scene_durations, get_audio_duration_seconds

ProgressCb = Callable[[str, int, int], None] | None

# Manual clip picker: given (scene, top candidates, stock client, total scenes)
# it returns the chosen candidate dict (one of the list) or None to let the
# pipeline auto-pick the best (e.g. user pressed "Auto" / cancelled).
Picker = Callable[
    [dict[str, Any], list[dict[str, Any]], Any, int], dict[str, Any] | None
]

FORMATS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}

# Style "christian": every stock search is restricted to Jesus/Christian
# footage. Keywords are appended to every query (primary, enriched, keyword,
# content, generic) so no other content sneaks in, and each scene also leads
# with a rotating, explicitly-Christian visual subject (cross / Jesus / church /
# bible / prayer) so stock providers only ever return Christian-looking clips.
CHRISTIAN_KEYWORDS = "jesus christ god holy spirit bible gospel christian prayer worship church cross"
CHRISTIAN_TERMS = [
    "jesus christ on the cross",
    "jesus light holy spirit",
    "church interior worship service",
    "praying hands believer faith",
    "open holy bible reading",
    "cross silhouette sunrise",
    "gospel worship choir",
    "communion candles altar",
]


class GenerationCancelled(Exception):
    """Raised when the user stops a run through the UI stop button."""


def _checkpoint(stop_event=None, pause_event=None) -> None:
    """Cooperative pause/resume/stop, checked between long operations.

    pause_event SET → worker runs (Event.wait() returns immediately); UNSET →
    worker blocks (paused). So: pause = clear(), resume = set(). stop_event SET
    → raises GenerationCancelled (and must be set while pause_event is SET so a
    paused worker can reach a checkpoint).
    """
    if stop_event is not None and stop_event.is_set():
        raise GenerationCancelled()
    if pause_event is not None:
        pause_event.wait()
    if stop_event is not None and stop_event.is_set():
        raise GenerationCancelled()


def format_dims(fmt: str, width: int | None = None, height: int | None = None) -> tuple[int, int]:
    if width and height:
        return int(width), int(height)
    return FORMATS.get(fmt, FORMATS["16:9"])


def _safe_name(text: str, max_len: int = 40) -> str:
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[-\s]+", "_", text).strip("_")
    return (text[:max_len] or "clip").lower()


def _progress(cb: ProgressCb, msg: str, current: int = 0, total: int = 0) -> None:
    if cb:
        try:
            cb(msg, current, total)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Stage 1 + 2: plan scenes, then speak them.
# ---------------------------------------------------------------------------

def plan_scenes(
    script_input: str,
    max_scenes: int | None = None,
    use_ai: bool = True,
    style: str = "cinematic",
    progress_callback: ProgressCb = None,
    language_hint: str = "auto",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (script_text, scenes). Scenes have search_query + emotions."""
    script_text = load_script(script_input)
    ai_meta: dict[str, Any] | None = None
    scenes: list[dict[str, Any]] | None = None

    if use_ai:
        try:
            from app.consistency import apply_consistency_to_queries
            from app.openrouter_ai import ai_story_to_video_plan, openrouter_configured

            if openrouter_configured():
                _progress(progress_callback, "AI Director: story understanding + scenes...", 0, 1)
                plan = ai_story_to_video_plan(
                    script_text, max_scenes=max_scenes, camera_style=style or "cinematic",
                    language_hint=language_hint,
                )
                scenes = apply_consistency_to_queries(scenes_list(plan), plan.get("consistency"))
                ai_meta = plan
                _progress(progress_callback, f"AI: {len(scenes)} natural scenes", 1, 1)
            else:
                _progress(progress_callback, "AI off (no OPENROUTER_API_KEY) — local scenes", 0, 1)
        except Exception as e:  # noqa: BLE001
            _progress(progress_callback, f"AI plan failed ({e}) — local scenes", 0, 1)
        if scenes is None:
            scenes = parse_script(script_text, max_scenes=max_scenes)
    else:
        scenes = parse_script(script_text, max_scenes=max_scenes)

    # If the AI director collapses a multi-sentence short story into one scene,
    # recover sentence-level visual beats with the deterministic parser. This
    # guarantees each narrated event can receive its own image/clip.
    if ai_meta and len(scenes) == 1:
        fallback_scenes = parse_script(script_text, max_scenes=max_scenes)
        if len(fallback_scenes) > 1:
            scenes = fallback_scenes
            _progress(
                progress_callback,
                f"AI scene plan was too broad; split story into {len(scenes)} visual beats",
                len(scenes), len(scenes),
            )

    if not scenes:
        raise ValueError("No scenes found in script.")

    from app.query_writer import enrich_scenes_with_queries
    from app.emotion_director import apply_voice_profiles

    if scenes:
        scenes = enrich_scenes_with_queries(scenes, use_llm=False)
        # Infer each scene's delivery profile from its story meaning, even when
        # no paid AI provider is configured. The narration stage consumes these
        # profiles in the upcoming scene-by-scene audio synthesis stage.
        scenes = apply_voice_profiles(scenes)
    for s in scenes:
        s.setdefault("search_query", "cinematic nature")

    return ai_meta or {}, scenes


def scenes_list(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return list(plan.get("scenes") or [])


def speak_scenes(
    scenes: list[dict[str, Any]],
    project_dir: Path,
    voice: str | None = None,
    lang: str | None = None,
    user_voiceover: str | Path | None = None,
    wpm: float = 140.0,
    part_tag: str = "",
    progress_callback: ProgressCb = None,
) -> tuple[Path | None, float]:
    """
    Build narration audio + voice-driven scene timing.

    Mutates the caller's `scenes` list in place (aligned timings are synced
    back) and returns (narration_path, narration_total_sec). narration_path is
    None when only a user voiceover file is used. `part_tag` (e.g. "_3") is
    appended to generated filenames so long scripts can be spoken in parts.
    """
    from app import alignment, tts

    def _sync(aligned: list[dict]) -> None:
        for orig, new in zip(scenes, aligned):
            orig.clear()
            orig.update(new)

    assets = project_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    narration_text = tts.build_narration_text(scenes)
    (assets / f"narration{part_tag}.txt").write_text(narration_text, encoding="utf-8")
    label = f"part {part_tag.strip('_')}: " if part_tag else ""

    if user_voiceover:
        src = Path(user_voiceover)
        if not src.is_file():
            raise FileNotFoundError(f"Uploaded voiceover not found: {src}")
        allowed_audio = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
        if src.suffix.lower() not in allowed_audio:
            raise ValueError("Upload an MP3, WAV, M4A, AAC, FLAC, or OGG voiceover.")
        from app.voiceover_alignment import transcribe_and_align

        voice_path = assets / f"user_voiceover{src.suffix.lower()}"
        shutil.copy2(src, voice_path)
        narr = transcribe_and_align(voice_path, narration_text, progress_callback)
        aligned, total = alignment.align_scenes(scenes, narr)
        _sync(aligned)
        (assets / f"word_timings{part_tag}.json").write_text(
            json.dumps(
                [
                    {"text": w.text, "start": w.start, "end": w.end}
                    for w in narr.words
                ],
                indent=2,
            ),
            encoding="utf-8",
        )
        for scene in scenes:
            _progress(
                progress_callback,
                f"Scene {scene['index']}: {scene['duration_sec']:.1f}s — "
                f"{scene.get('search_query', '')}",
                0, 0,
            )
        return voice_path, float(total)

    if narration_text:
        # Long stories are spoken in ~20 parts across a multi-hour run; each
        # call is a fresh network request, so retry transient Edge-TTS errors
        # instead of silently producing a video with no voice for that part.
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                _progress(
                    progress_callback,
                    f"Edge-TTS ({label.strip(': ')}): generating narration (try {attempt + 1}/3)...",
                    0,
                    1,
                )
                narr = tts.synthesize_scenes(
                    scenes, assets / f"narration{part_tag}.mp3",
                    voice=voice, lang=lang,
                )
                _progress(
                    progress_callback,
                    f"Edge-TTS ({label.strip(': ')}): {narr.duration:.1f}s voice with word timestamps",
                    1,
                    1,
                )
                if narr.words:
                    aligned, total = alignment.align_scenes(scenes, narr)
                    _sync(aligned)
                    (assets / f"word_timings{part_tag}.json").write_text(
                        json.dumps(
                            [
                                {"text": w.text, "start": w.start, "end": w.end}
                                for w in narr.words
                            ],
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    for s in scenes:
                        _progress(
                            progress_callback,
                            f"Scene {s['index']}: {s['duration_sec']:.1f}s — {s.get('search_query', '')}",
                            0,
                            0,
                        )
                    return narr.path, float(total)
                raise RuntimeError(
                    "Edge-TTS generated audio but returned no word timestamps. "
                    "Exact subtitles cannot be guaranteed, so this render is stopped."
                )
            except Exception as e:  # noqa: BLE001
                last_exc = e
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(
            f"Edge-TTS failed after 3 attempts ({last_exc}). "
            "No silent or approximate-caption video will be exported."
        )


# ---------------------------------------------------------------------------
# Stage 3: footage
# ---------------------------------------------------------------------------

def _make_client(
    source: str,
    api_key: str | None,
    pexels_key: str | None,
    enable_fallbacks: bool = True,
    pace_sec: float = 0.75,
):
    from app import keychain

    def merged(explicit: str | None, provider: str) -> list[str]:
        out = [explicit] if explicit else []
        out += [k for k in keychain.keys(provider) if k not in out]
        return out

    px = merged(pexels_key, "pexels")
    pix = merged(api_key, "pixabay")
    uns = keychain.keys("unsplash")

    if (source or "auto") in ("auto", "multi", "fallback"):
        return "multi", MultiSourceClient(
            pexels_keys=px,
            pixabay_keys=pix,
            unsplash_keys=uns,
            enable_coverr=enable_fallbacks,
            enable_pexels=enable_fallbacks,
            min_interval_sec=pace_sec,
        )
    if source == "pixabay":
        from app.pixabay import PixabayClient

        return "pixabay", PixabayClient((pix or [""])[0])
    if source == "pexels":
        from app.pexels import PexelsClient

        return "pexels", PexelsClient(api_key=(px or [""])[0])
    if source == "coverr":
        from app.coverr import CoverrClient

        return "coverr", CoverrClient()
    from app.mixkit import MixkitClient

    return "mixkit", MixkitClient()


def _content_words(text: str, n: int = 5) -> str:
    stop = {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
        "with", "by", "from", "as", "is", "are", "was", "were", "be", "been",
        "being", "this", "that", "these", "those", "it", "its", "we", "you",
        "they", "he", "she", "i", "my", "your", "our", "their", "his", "her",
        "not", "no", "so", "if", "then", "than", "into", "about", "just", "like",
        "can", "will", "would", "could", "should", "have", "has", "had", "do",
        "does", "did", "very", "more", "most", "also", "there", "here", "when",
        "where", "what", "which", "who", "how", "while", "after", "before",
        "over", "under", "again", "once", "old", "new",
    }
    import re as _re

    words = [w for w in _re.findall(r"[A-Za-zÀ-ÿ']{3,}", (text or "").lower()) if w not in stop]
    seen, out = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            out.append(w)
        if len(out) >= n:
            break
    return " ".join(out)


# Words that stock libraries (Mixkit/Pexels/Pixabay/Coverr) index well.
_STOCK_WORDS = frozenset(
    """lighthouse light lamp lantern candle fire flame storm rain snow ice fog mist
    sea ocean coast cliff island beach shore wave boat ship harbor harbour port shipwreck
    compass map sailor captain fisherman marriage family father mother grandfather
    grandmother door window kitchen room house cottage cabin hall tower stairs cellar
    roof wall table chair bed fireplace book books paper letter photo picture drawing
    clock key lock street town village city road path forest mountain valley field meadow
    garden tree trees leaves river lake water bridge castle church market war soldier
    sword flag crown king queen prince princess knight dragon treasure horse dog cat bird
    crow seagull whale fish sky cloud moon stars star sun rainbow lightning thunder
    tornado hurricane desert sand cactus blizzard aurora firework celebration party
    wedding funeral grave cemetery ghost shadow dark mysterious empty lonely abandoned
    quiet peaceful cozy warm cold journey adventure winter summer spring autumn flower
    flowers rose moonlight sunlight firelight face hands eyes tears smile portrait
    silhouette stormy rainy gloomy night dawn morning desk window seat shelf stairs
    cliff ocean horizon storm clouds lighthouse beam lighthouse lantern keeper""".split()
)


def _scene_keywords(text: str, n: int = 2) -> str:
    """Concrete stock-friendly words from a scene (location/weather/objects)."""
    import re as _re

    seen: set[str] = set()
    out: list[str] = []
    for w in _re.findall(r"[A-Za-zÀ-ÿ']{3,}", (text or "").lower()):
        if w in seen:
            continue
        seen.add(w)
        for cand in {w, w.rstrip("s")}:
            if cand in _STOCK_WORDS and cand not in out:
                out.append(cand)
                break
        if len(out) >= n:
            break
    return " ".join(out)


def _download_with_timeout(
    client: Any, url: str, dest: Path, seconds: int = 150
) -> bool:
    """Download a clip but never let a slow link stall the whole run."""
    import threading as _threading

    result: dict[str, Any] = {}

    def _target() -> None:
        try:
            client.download(str(url), str(dest))
            result["ok"] = True
        except Exception as e:  # noqa: BLE001
            result["err"] = e

    t = _threading.Thread(target=_target, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
        raise TimeoutError(f"download exceeded {seconds}s")
    if "err" in result:
        raise result["err"]
    return bool(result.get("ok"))


def query_chain(scene: dict[str, Any]) -> list[str]:
    scene_text = str(
        scene.get("narration") or scene.get("text") or ""
    ).strip()

    primary = str(scene.get("search_query") or "").strip()

    metadata = " ".join(
        str(scene.get(field) or "").strip()
        for field in ("visual", "location", "objects", "actions")
        if scene.get(field)
    )

    queries = []

    if primary:
        queries.append(primary)

    if metadata:
        queries.append(metadata)

    if scene_text:
        keywords = _scene_keywords(scene_text, n=4)
        if keywords:
            queries.append(keywords)

    # Underwater-city footage is rare in free stock libraries. If the exact
    # palace/ruins query returns nothing, broaden progressively to genuine
    # underwater moving footage while keeping every fallback underwater.
    if scene.get("is_underwater_city") or scene.get("is_atlantis"):
        queries.extend([
            "underwater ocean blue water bubbles",
            "underwater fish swimming blue ocean",
            "underwater coral reef wide shot",
            "submerged underwater ruins ocean",
        ])

    return list(dict.fromkeys(q for q in queries if q))[:6]

def _clip_sig(cand: dict[str, Any]) -> str:
    """Stable fingerprint for one clip (provider + id, else provider + url hash)."""
    prov = str(cand.get("source") or "?").strip()
    cid = cand.get("id")
    if cid is not None:
        return f"{prov}:{cid}"
    url = str(cand.get("url") or "").strip()
    if url:
        return f"{prov}:{hashlib.sha1(url.encode('utf-8')).hexdigest()[:12]}"
    return ""


def _load_used_registry(root: Path) -> set[str]:
    """Previously-downloaded clip signatures for a downloads root."""
    reg = root / ".used_clips.json"
    try:
        if reg.exists():
            data = json.loads(reg.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return {str(x) for x in data if str(x)}
    except Exception:  # noqa: BLE001
        pass
    return set()


def _save_used_registry(root: Path, used: set[str]) -> None:
    try:
        reg = root / ".used_clips.json"
        reg.write_text(
            json.dumps(sorted(used), indent=0, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Local clip library (keyword -> reusable footage)
#
# When a clip is downloaded for a search query it is copied into
# downloads/library/ and indexed under every query keyword that produced the
# scene. Later projects needing the SAME keyword reuse that file from disk
# (no internet search / no re-download); fresh footage is still pulled for any
# query with no local hit. The index lives at downloads/.clipsdb.json and is
# never deleted by "Clear cache".
# ---------------------------------------------------------------------------


def _norm_key(kw: str) -> str:
    """Canonical keyword form used for library lookup (store & search equal)."""
    return " ".join(re.findall(r"[a-z0-9']{1,}", (kw or "").lower())).strip()


def _load_clip_library(root: Path) -> dict[str, list[dict[str, Any]]]:
    idx = root / ".clipsdb.json"
    try:
        if idx.exists():
            data = json.loads(idx.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): (v if isinstance(v, list) else []) for k, v in data.items()}
    except Exception:  # noqa: BLE001
        pass
    return {}


def _save_clip_library(root: Path, lib: dict[str, list[dict[str, Any]]]) -> None:
    try:
        idx = root / ".clipsdb.json"
        idx.write_text(json.dumps(lib, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def fetch_and_download(
    project_dir: Path,
    scenes: list[dict[str, Any]],
    source: str = "auto",
    api_key: str | None = None,
    pexels_key: str | None = None,
    enable_fallbacks: bool = True,
    pace_sec: float = 0.75,
    christian: bool = False,
    style: str = "cinematic",
    picker: Picker | None = None,
    stop_event=None,
    pause_event=None,
    progress_callback: ProgressCb = None,
) -> list[dict[str, Any]]:
    """Search + rank + download the best clip for each scene.

    Fallback chain per scene (each scene gets its OWN clip — no duplicating
    another scene's footage):
      primary query → content-word query → stock keyword query → generic.
    With christian=True every query is restricted to Jesus/Christian footage.
    """
    # This project must use original, scene-specific AI visuals only. Never
    # silently switch to unrelated stock footage when the image provider is absent.
    try:
        from app.cloudflare_images import is_configured
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "AI-only visual mode requires the Cloudflare image provider module."
        ) from exc
    if not is_configured():
        raise RuntimeError(
            "AI-only visual mode is not configured. Add CLOUDFLARE_API_TOKEN and "
            "CLOUDFLARE_ACCOUNT_ID; stock footage fallback is disabled."
        )

    source_name, client = _make_client(source, api_key, pexels_key, enable_fallbacks, pace_sec)
    videos_dir = project_dir / "videos"
    videos_dir.mkdir(parents=True, exist_ok=True)

    # Previously downloaded stock clips may be reused in later renders.
    # Deduplication is still enforced within this render by run_picked/used_ids.
    used_root = project_dir.parent
    historic: set[str] = set()
    lib = _load_clip_library(used_root)
    lib_dir = used_root / "library"
    rows: list[dict[str, Any]] = []
    used_ids: set[str] = set()  # ids handed to providers this run for dedup
    run_picked: set[str] = set()  # clips ALREADY given to a scene this run
    usage: dict[str, int] = {}  # how many scenes used each clip this run
    MAX_REPEAT = 1  # use a distinct clip for every scene; avoid repetitive visuals
    picked_count = 0  # rotation index (spreads variety across hot queries)
    generated_ai_images = 0  # hard cap for Cloudflare image generation per render
    # Real moving footage only. Image-generation fallbacks are intentionally disabled.
    force_ai_images = False

    def _usable(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Candidates that are fresh across projects AND unused this run AND
        not over the per-clip repeat cap (no more 150 copies of one clip)."""
        out: list[dict[str, Any]] = []
        for c in cands or []:
            # Never select provider photo results or image URLs as scene footage.
            media_type = str(c.get("media_type") or "").lower()
            url_path = str(c.get("url") or "").lower().split("?", 1)[0]
            if media_type in {"image", "photo", "still", "still_image"}:
                continue
            if url_path.endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")):
                continue
            sig = _clip_sig(c)
            if (
                sig
                and sig not in historic
                and sig not in run_picked
                and usage.get(sig, 0) < MAX_REPEAT
            ):
                out.append(c)
        return out

    def _sig_of(cand: dict[str, Any]) -> str:
        return str(cand.get("_sig") or "") or _clip_sig(cand)

    def _local_for(query: str) -> list[dict[str, Any]]:
        # Disable cached footage reuse.
        return []
      
    def _bump_library_usage(sig: str, query: str) -> None:
        """Increment a library entry's reuse counter (metadata only)."""
        kw = _norm_key(query)
        for e in lib.get(kw) or []:
            if str(e.get("sig") or "") == sig:
                e["used"] = int(e.get("used", 0)) + 1
                e["last_used"] = datetime.now(timezone.utc).isoformat()
                _save_clip_library(used_root, lib)
                break

    chain_kws: list[str] = []

    def _register_in_library(sig: str, src_file: Path) -> None:
        """Copy a freshly-downloaded clip into downloads/library/ and index it
        under every keyword this scene was searched by, so same-keyword scenes
        in future projects reuse it from disk."""
        if not sig or not chain_kws:
            return
        try:
            lib_dir.mkdir(parents=True, exist_ok=True)
            target = lib_dir / f"{_safe_name(sig)}{src_file.suffix.lower()}"
            if not target.exists():
                shutil.copy2(str(src_file), str(target))
            entry = {
                "sig": sig,
                "id": picked.get("id"),
                "source": picked.get("source", source_name),
                "file": f"library/{target.name}",
                "quality_score": picked.get("quality_score"),
                "duration": picked.get("duration"),
                "used": 0,
                "added": datetime.now(timezone.utc).isoformat(),
            }
            for kw in chain_kws:
                kws = lib.setdefault(kw, [])
                if not any(str(e.get("sig") or "") == sig for e in kws):
                    kws.append(dict(entry))
            _save_clip_library(used_root, lib)
        except Exception:  # noqa: BLE001
            pass

    def _mark_picked(cand: dict[str, Any]) -> str:
        nonlocal picked_count
        sig = _sig_of(cand)
        if sig:
            run_picked.add(sig)
            usage[sig] = usage.get(sig, 0) + 1
        picked_count += 1
        return sig

    def _rollback_pick(sig: str) -> None:
        if sig:
            run_picked.discard(sig)
            usage[sig] = max(0, usage.get(sig, 0) - 1)

    def _open_so_far(cands: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Pick the first available candidate."""
        return cands[0] if cands else None

    for i, scene in enumerate(scenes):
        _checkpoint(stop_event, pause_event)
        idx = scene["index"]
        duration = float(scene.get("duration_sec_needed") or scene.get("duration_sec") or 3)

        picked: Any | None = None

        # Prefer a fresh, scene-specific AI image whenever Cloudflare Workers AI
        # credentials are configured. Do not silently substitute unrelated stock
        # footage if image generation fails.
        try:
            from app.cloudflare_images import is_configured, generate_scene_image
            cloudflare_ready = is_configured()
        except Exception:
            cloudflare_ready = False

        if cloudflare_ready:
            from app.visual_director import build_scene_image_prompt
            image_prompt = build_scene_image_prompt(scene, scenes, style=style or "cinematic")
            image_path = videos_dir / f"{idx:02d}_ai_scene.png"
            try:
                _progress(
                    progress_callback,
                    f"Scene {idx}/{len(scenes)} generating original AI image...",
                    i, len(scenes),
                )
                generate_scene_image(image_prompt, image_path)
                row = {
                    "index": idx,
                    "file": f"videos/{image_path.name}",
                    "search_query": "AI generated scene",
                    "duration_sec_needed": duration,
                    "timeline_start_sec": scene.get("timeline_start_sec", 0),
                    "timeline_end_sec": scene.get("timeline_end_sec", duration),
                    "scene_text": scene.get("text", ""),
                    "status": "downloaded",
                    "source": "cloudflare_ai",
                    "media_type": "generated_image",
                    "generated_still": True,
                }
                rows.append(row)
                scene["search_query"] = "AI generated scene"
                scene["candidates"] = []
                scene["selected_index"] = None
                _progress(
                    progress_callback,
                    f"Scene {idx}: original AI image ready",
                    i + 1, len(scenes),
                )
            except Exception as e:  # noqa: BLE001
                _progress(
                    progress_callback,
                    f"Scene {idx} AI image generation failed: {type(e).__name__}: {e}",
                    i + 1, len(scenes),
                )
                rows.append({
                    "index": idx,
                    "file": "",
                    "search_query": "AI image generation failed",
                    "duration_sec_needed": duration,
                    "timeline_start_sec": scene.get("timeline_start_sec", 0),
                    "timeline_end_sec": scene.get("timeline_end_sec", duration),
                    "scene_text": scene.get("text", ""),
                    "status": "missing",
                    "source": "cloudflare_ai",
                    "media_type": "generated_image",
                })
            continue

        # If Cloudflare credentials are absent, preserve the existing stock-video path
        # but make the reason visible instead of implying AI images were generated.
        if not cloudflare_ready and i == 0:
            _progress(
                progress_callback,
                "Cloudflare AI image generation is not configured; using stock-video mode.",
                0, len(scenes),
            )
        chain = [] if force_ai_images else query_chain(scene)
        if christian:
            term = CHRISTIAN_TERMS[idx % len(CHRISTIAN_TERMS)]
            chain = [f"{term} {q} {CHRISTIAN_KEYWORDS}" for q in chain]
            # Pure christian-subject fallback when scene keywords turn up nothing.
            chain.append(f"{term} {CHRISTIAN_KEYWORDS}")
        chain_kws[:] = [_norm_key(q) for q in chain]
        for attempt, query in enumerate(chain):
            # LOCAL LIBRARY TIER: this keyword was downloaded before → reuse the
            # saved file from disk instead of searching the internet again.
            local = _local_for(query)
            if local:
                picked = _open_so_far(local)
                scene["search_query"] = query
                _mark_picked(picked)
                _bump_library_usage(_sig_of(picked), query)
                _progress(
                    progress_callback,
                    f"Scene {idx} reuse local {Path(str(picked['_local_file'])).name}",
                    i,
                    len(scenes),
                )
                break
            _progress(
                progress_callback,
                f"Scene {idx}/{len(scenes)} search ({attempt + 1}): {query}",
                i,
                len(scenes),
            )
            cands = []
            try:
                if hasattr(client, "find_candidates_for_scene"):
                    scene_d = dict(scene, search_query=query)
                    cands = client.find_candidates_for_scene(
                        scene_d, count=12, used_ids=used_ids, lang="en"
                    )
                elif hasattr(client, "find_candidates"):
                    cands = client.find_candidates(query, count=12, used_ids=used_ids, lang="en")
                else:
                    one = client.find_clip(query, used_ids=used_ids, lang="en")
                    cands = [one] if one else []
            except Exception as e:  # noqa: BLE001
                _progress(progress_callback, f"Scene {idx} search error: {type(e).__name__}: {e}", i + 1, len(scenes))
            if not cands and hasattr(client, "diagnostics"):
                _progress(progress_callback, f"Scene {idx} provider diagnostics: {client.diagnostics()}", i + 1, len(scenes))
            for c in cands or []:
                if c.get("id") is not None:
                    used_ids.add(str(c["id"]))
            usable = _usable(cands)
            if usable:
                if picker is not None:
                    # Manual mode: the user picks one of the top 3 clips.
                    chosen: dict[str, Any] | None = None
                    try:
                        chosen = picker(scene, usable[:3], client, len(scenes))
                    except Exception as e:  # noqa: BLE001
                        _progress(progress_callback,
                                  f"Scene {idx} pick error: {e}", i + 1, len(scenes))
                    picked = chosen if (chosen and chosen in usable) else _open_so_far(usable)
                else:
                    picked = _open_so_far(usable)
                scene["search_query"] = query
                _mark_picked(picked)
                break
            # One quiet retry for the final fallback query (transient API blips).
            if attempt == len(chain) - 1 and hasattr(client, "find_clip"):
                time.sleep(0.5)
                try:
                    one = client.find_clip(query, used_ids=used_ids, lang="en")
                    usable = _usable([one] if one else [])
                    if usable:
                        picked = usable[0]
                        scene["search_query"] = query
                        _mark_picked(picked)
                        if one.get("id") is not None:
                            used_ids.add(str(one["id"]))
                except Exception:  # noqa: BLE001
                    pass
                if picked:
                    break

        # Whole pool pinned by other scenes? Relax: search every query again for
        # a clip not yet used THIS run and never past MAX_REPEAT — a DISTINCT
        # still is always preferred over handing one clip to a second scene.
        if not picked:
            for query in list(dict.fromkeys(chain)):
                local = _local_for(query)
                if local:
                    picked = _open_so_far(local)
                    scene["search_query"] = query
                    _mark_picked(picked)
                    _bump_library_usage(_sig_of(picked), query)
                    break
                try:
                    if hasattr(client, "find_candidates_for_scene"):
                        cands = client.find_candidates_for_scene(
                            dict(scene, search_query=query), count=12,
                            used_ids=set(), lang="en",
                        )
                    elif hasattr(client, "find_candidates"):
                        cands = client.find_candidates(query, count=12,
                                                       used_ids=set(), lang="en")
                    else:
                        one = client.find_clip(query, used_ids=set(), lang="en")
                        cands = [one] if one else []
                except Exception:  # noqa: BLE001
                    cands = []
                usable = _usable(cands)
                if usable:
                    picked = _open_so_far(usable)
                    scene["search_query"] = query
                    _mark_picked(picked)
                    break

        scene_text = str(scene.get("narration") or scene.get("text") or "")

        # Strict video-only mode: no stock photos or generated still images.
        # If moving footage is unavailable, the scene remains missing and the
        # render-level validator below stops the export.
        if not picked:
            _progress(progress_callback, f"Scene {idx} has no matching moving footage", i + 1, len(scenes))

        row: dict[str, Any] = {
            "index": idx,
            "file": "",
            "search_query": scene.get("search_query") or _content_words(scene_text),
            "duration_sec_needed": duration,
            "timeline_start_sec": scene.get("timeline_start_sec", 0),
            "timeline_end_sec": scene.get("timeline_end_sec", duration),
            "scene_text": scene.get("text", ""),
            "status": "missing",
            "source": source_name,
        }

        if not picked:
            _progress(progress_callback, f"Scene {idx} no footage found", i + 1, len(scenes))
            rows.append(row)
            continue

        ext = ".mp4"
        local_src = picked.get("_local_file")
        if local_src:
            ext = Path(str(local_src)).suffix.lower() or ".mp4"
        else:
            low = str(picked.get("url") or "").lower().split("?")[0]
            for e in (".jpg", ".jpeg", ".png", ".webp", ".webm"):
                if low.endswith(e):
                    ext = ".jpg" if e == ".jpeg" else e
                    break

        filename = f"{idx:02d}_{_safe_name(scene.get('search_query') or idx)}{ext}"
        dest = videos_dir / filename
        try:
            _progress(
                progress_callback,
                f"Scene {idx}/{len(scenes)} download {dest.name}",
                i + 1,
                len(scenes),
            )
            if local_src:
                # Library reuse: the file already exists on disk — just bring it
                # into this project, no network call.
                try:
                    shutil.copy2(str(local_src), str(dest))
                except Exception as e:  # noqa: BLE001
                    _progress(progress_callback, f"Scene {idx} library copy failed: {e}",
                              i + 1, len(scenes))
            else:
                _download_with_timeout(client, str(picked.get("url") or ""), dest)
            if dest.exists():
                row.update(
                    {
                        "file": f"videos/{filename}",
                        "clip_id": picked.get("id"),
                        "quality_score": picked.get("quality_score"),
                        "source": picked.get("source", source_name),
                        "source_clip_duration": picked.get("duration"),
                        "status": "downloaded",
                    }
                )
                sig = _sig_of(picked)
                if sig:
                    historic.add(sig)
                    _save_used_registry(used_root, historic)
                    if not local_src:
                        _register_in_library(sig, dest)
            else:
                row["status"] = "download_empty"
                _rollback_pick(_sig_of(picked))
        except Exception as e:  # noqa: BLE001
            row["status"] = f"download_error: {e}"
            _rollback_pick(_sig_of(picked))
            _progress(progress_callback, f"Scene {idx} download failed: {e}", i + 1, len(scenes))

        rows.append(row)
        scene["candidates"] = [picked] if picked else []
        scene["selected_index"] = 0 if picked else None

    return rows


# ---------------------------------------------------------------------------
# Full one-click run
# ---------------------------------------------------------------------------

def _split_script(text: str, max_words: int = 550) -> list[str]:
    """Split a long script into parts on paragraph/sentence boundaries."""
    import re as _re

    text = (text or "").strip()
    words = _re.findall(r"\S+", text)
    if len(words) <= max_words:
        return [text]
    paras = [p.strip() for p in _re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) <= 1:
        paras = [s.strip() for s in _re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    parts: list[str] = []
    cur: list[str] = []
    cur_w = 0
    for p in paras:
        w = len(_re.findall(r"\S+", p))
        if cur and cur_w + w > max_words:
            parts.append(" ".join(cur))
            cur, cur_w = [], 0
        cur.append(p)
        cur_w += w
    if cur:
        parts.append(" ".join(cur))
    if len(parts) == 1 and len(_re.findall(r"\S+", parts[0])) > max_words:
        # No usable paragraph/sentence boundaries → greedy word chunks.
        parts = [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]
    return parts or [text]


def _shift_scenes(scenes: list[dict[str, Any]], offset: float) -> None:
    """Move a part's timeline so it continues after the previous part."""
    if not offset:
        return
    for s in scenes:
        for k in ("start_sec", "end_sec", "timeline_start_sec", "timeline_end_sec",
                  "_raw_start", "_raw_end"):
            v = s.get(k)
            if isinstance(v, (int, float)):
                s[k] = round(float(v) + offset, 3)
        for w in s.get("word_timings") or []:
            w["start"] = round(float(w["start"]) + offset, 3)
            w["end"] = round(float(w["end"]) + offset, 3)


def _rescale_scenes(scenes: list[dict[str, Any]], factor: float) -> None:
    """Compress/expand absolute scene times (used when scenes are missing so
    the video always spans the full narration — captions stay synchronized)."""
    if factor == 1.0:
        return
    for s in scenes:
        for k in ("start_sec", "end_sec", "duration_sec", "duration_sec_needed",
                  "timeline_start_sec", "timeline_end_sec", "_raw_start", "_raw_end"):
            v = s.get(k)
            if isinstance(v, (int, float)):
                s[k] = round(float(v) * factor, 3)
        for w in s.get("word_timings") or []:
            w["start"] = round(float(w["start"]) * factor, 3)
            w["end"] = round(float(w["end"]) * factor, 3)


def _concat_narration(ffmpeg: str, parts: list[Path], out: Path) -> bool:
    """Concatenate per-part narration mp3s into one file."""
    import subprocess

    if len(parts) == 1:
        shutil.copy2(parts[0], out)
        return True
    inputs: list[str] = []
    for p in parts:
        inputs += ["-i", str(p)]
    chain = [
        f"[{i}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[a{i}]"
        for i in range(len(parts))
    ]
    chain.append("".join(f"[a{i}]" for i in range(len(parts)))
                 + f"concat=n={len(parts)}:v=0:a=1[outa]")
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        *inputs, "-filter_complex", ";".join(chain),
        "-map", "[outa]", "-c:a", "libmp3lame", "-q:a", "2", str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode == 0 and out.exists()


def _plan_and_speak(
    text: str,
    project_dir: Path,
    voice: str | None,
    lang: str | None,
    user_voiceover: str | Path | None,
    wpm: float,
    use_ai: bool,
    style: str,
    max_scenes: int | None,
    part_tag: str,
    progress_callback: ProgressCb = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], Path | None, float]:
    """Plan scenes for one script part, then generate + align its narration."""
    ai_meta, scenes = plan_scenes(
        text, max_scenes=max_scenes, use_ai=use_ai, style=style,
        progress_callback=progress_callback,
        language_hint=str(lang or "auto"),
    )
    narr_path, total = speak_scenes(
        scenes, project_dir, voice=voice, lang=lang, user_voiceover=user_voiceover,
        wpm=wpm, part_tag=part_tag, progress_callback=progress_callback,
    )
    return ai_meta, scenes, narr_path, total


def _script_caption_setting(script: str) -> tuple[str, bool]:
    """Read and remove subtitle directives even when workflow input is flattened."""
    text = str(script or "")
    directive = re.compile(r"\[(?:SUBTITLES?|CAPTIONS?)\s*:\s*(ON|OFF)\s*\]", re.I)
    matches = list(directive.finditer(text))
    enabled = not matches or matches[-1].group(1).upper() == "ON"
    cleaned = directive.sub(" ", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned).strip()
    return cleaned, enabled

def generate_video(
    script_input: str,
    output_dir: str | Path,
    project_name: str | None = None,
    voice: str | None = None,
    style: str = "cinematic",
    fmt: str = "16:9",
    captions: bool = True,
    music: bool = True,
    source: str = "auto",
    api_key: str | None = None,
    pexels_key: str | None = None,
    max_scenes: int | None = None,
    use_ai: bool = True,
    wpm: float = 140.0,
    user_voiceover: str | Path | None = None,
    enable_fallbacks: bool = True,
    pace_sec: float = 0.75,
    max_part_words: int = 550,
    lang: str | None = None,
    christian: bool = False,
    caption_style: str = "Parrot Pop",
    caption_size: int = 100,
    picker: Picker | None = None,
    stop_event=None,
    pause_event=None,
    progress_callback: ProgressCb = None,
) -> Path:
    """Paste a script → finished MP4. Returns the run folder."""
    downloads_root = Path(output_dir)
    downloads_root.mkdir(parents=True, exist_ok=True)
    project_dir = make_unique_run_dir(downloads_root, project_name)
    (project_dir / "videos").mkdir(parents=True, exist_ok=True)

    width, height = format_dims(fmt)
    _progress(progress_callback, f"Run folder: {project_dir.name}", 0, 1)

    script_text = load_script(script_input)
    script_text, captions = _script_caption_setting(script_text)
    from app.language import LANG_LABELS, detect_language

    if not lang:
        lang = detect_language(script_text)
    lang_label = LANG_LABELS.get(lang, lang)
    _progress(progress_callback, f"Language: {lang_label}", 0, 1)

    # 1 + 2 + 3. Plan scenes + generate narration + align timing.
    # Long scripts (> max_part_words) are split internally: each part is
    # planned and spoken separately, then its timeline is shifted to follow
    # the previous part, and the narration parts are concatenated into one file.
    _checkpoint(stop_event, pause_event)
    script_words = len(re.findall(r"\S+", script_text or ""))
    parts = _split_script(script_text, max_part_words) if not user_voiceover else [script_text]
    part_count = len(parts)
    _progress(
        progress_callback,
        f"Script analysis → scenes ({part_count} part{'s' if part_count != 1 else ''}, "
        f"{script_words} words)...", 0, 6,
    )
    try:
        if part_count == 1:
            ai_meta, scenes, narration_path, total_sec = _plan_and_speak(
                parts[0], project_dir, voice, lang, user_voiceover, wpm, use_ai, style,
                max_scenes, "", progress_callback,
            )
        else:
            scenes_all: list[dict[str, Any]] = []
            narr_parts: list[Path] = []
            ai_meta: dict[str, Any] = {}
            total_sec = 0.0
            for k, part in enumerate(parts):
                _checkpoint(stop_event, pause_event)
                tag = f"_{k + 1}"
                _progress(progress_callback, f"Part {k + 1}/{part_count}: scenes + voice...",
                          0, 6)
                meta_k, scenes_k, nar_k, total_k = _plan_and_speak(
                    part, project_dir, voice, lang, None, wpm, use_ai, style,
                    max_scenes, tag, progress_callback,
                )
                if k == 0 and meta_k:
                    ai_meta = meta_k
                _shift_scenes(scenes_k, total_sec)
                scenes_all.extend(scenes_k)
                if nar_k:
                    narr_parts.append(Path(nar_k))
                else:
                    _progress(
                        progress_callback,
                        f"WARNING: part {k + 1} has NO voice (TTS failed) — "
                        "that stretch will be silent",
                        0,
                        6,
                    )
                total_sec += total_k
            scenes = scenes_all
            for i, s in enumerate(scenes, start=1):
                s["index"] = i
            narration_path = None
            if narr_parts:
                _progress(progress_callback, "Joining narration parts...", 1, 6)
                combined = project_dir / "assets" / "narration.mp3"
                if _concat_narration(get_ffmpeg(), narr_parts, combined):
                    narration_path = combined
                else:
                    _progress(
                        progress_callback,
                        "ERROR joining narration parts — voice would only cover "
                        "the first part",
                        1,
                        6,
                    )
                    narration_path = narr_parts[0]
            else:
                # Every part failed TTS: never quietly ship an hour-long silent
                # video — fail loudly so the user knows the voice is missing.
                raise RuntimeError(
                    "Edge-TTS could not generate voice for ANY part of this "
                    "story (network / provider issue). No narration was added."
                )
            ai_meta.setdefault("parts", part_count)
    except Exception as e:  # noqa: BLE001
        _progress(progress_callback, f"Scene planning failed: {e}", 0, 6)
        raise
    (project_dir / "script.txt").write_text(script_text, encoding="utf-8")
    (project_dir / "ai_plan.json").write_text(
        json.dumps(ai_meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )

    # 4. Footage
    _checkpoint(stop_event, pause_event)
    _progress(progress_callback, "Stock search + download...", 2, 6)
    rows = fetch_and_download(
        project_dir,
        scenes,
        source=source,
        api_key=api_key,
        pexels_key=pexels_key,
        enable_fallbacks=enable_fallbacks,
        pace_sec=pace_sec,
        christian=False,
        style=style or "cinematic",
        picker=picker,
        stop_event=stop_event,
        pause_event=pause_event,
        progress_callback=progress_callback,
    )
    _checkpoint(stop_event, pause_event)
    rows = rows or []
    ok = sum(1 for r in rows if r.get("status") == "downloaded")
    if ok == 0:
        raise RuntimeError("No scene visuals could be generated or downloaded. Check Cloudflare credentials and image-generation logs.")
    video_exts = {".mp4", ".webm", ".mov", ".mkv", ".m4v"}
    image_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    # Cloudflare-generated images are an explicitly supported visual source:
    # assembler.py animates these approved stills with a gentle camera move.
    # Continue rejecting every other still image and every missing scene.
    def _approved_ai_still(row: dict[str, Any]) -> bool:
        suffix = Path(str(row.get("file") or "")).suffix.lower()
        return bool(
            row.get("generated_still") is True
            and row.get("source") == "cloudflare_ai"
            and suffix in image_exts
        )

    invalid_visuals = [
        str(r.get("index"))
        for r in rows
        if r.get("status") != "downloaded"
        or (
            Path(str(r.get("file") or "")).suffix.lower() not in video_exts
            and not _approved_ai_still(r)
        )
    ]
    if invalid_visuals or ok != len(rows):
        raise RuntimeError(
            "Strict render stopped. Every scene needs moving footage or an approved "
            "Cloudflare AI scene image. Missing/unsupported scene numbers: "
            + ", ".join(invalid_visuals)
        )
    _progress(progress_callback, f"{ok}/{len(rows)} scenes have visuals", 3, 6) 
    # voice. Scale the downloaded scenes (and scene/caption timings) uniformly
    # to exactly span the full narration — the voice is the master clock, and
    # no single clip is stretched into a repeated tail.
    if narration_path and ok < len(rows):
        sum_ok = sum(
            float(r.get("duration_sec_needed") or 0)
            for r in rows if r.get("status") == "downloaded"
        )
        if sum_ok > 0 and total_sec > sum_ok:
            scale = total_sec / sum_ok
            for r in rows:
                if r.get("status") == "downloaded":
                    r["duration_sec_needed"] = round(float(r["duration_sec_needed"]) * scale, 3)
            _rescale_scenes(scenes, scale)
            for r, s in zip(rows, scenes):
                if r.get("status") == "downloaded":
                    r["timeline_start_sec"] = s.get("timeline_start_sec", r["timeline_start_sec"])
                    r["timeline_end_sec"] = s.get("timeline_end_sec", r["timeline_end_sec"])
            _progress(progress_callback, f"Timing rescaled to match voice length ({scale:.2f}x)",
                      3, 6)

    # 5. Captions
    _checkpoint(stop_event, pause_event)
    caption_path = None
    if captions:
        _progress(progress_callback, "Captions (word-accurate)...", 4, 6)
        from app.captions import make_hook_title, write_captions
        from app.language import font_for_lang

        write_captions(
            project_dir, scenes, width, height, font=font_for_lang(lang),
            style=caption_style, size_pct=int(caption_size or 100),
            title=make_hook_title(script_text),
        )
        caption_path = project_dir / "captions.ass"

    # 6. Music — mandatory for every Cinematic Story render.
    # Keep the legacy parameter for UI/API compatibility, but never silently
    # export a Cinematic Story without its background music.
    from app.music_bed import find_music, synthesize_ambient

    music_path = find_music(project_dir)
    if music_path:
        _progress(progress_callback, f"Music: using {music_path.name}", 4, 6)
    else:
        _progress(progress_callback, "Music: creating a free ambient soundtrack...", 4, 6)
        if not ffmpeg_available():
            raise RuntimeError("Background music is required, but FFmpeg is unavailable.")
        mood = "neutral"
        if ai_meta and ai_meta.get("story"):
            mood = str((ai_meta["story"].get("emotions") or ["neutral"])[0] or "neutral")
        try:
            music_path = synthesize_ambient(
                get_ffmpeg(), project_dir / "assets" / "music.mp3", max(total_sec, 1.0), mood
            )
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"Required background music could not be created: {e}") from e

    if not music_path or not Path(music_path).is_file() or Path(music_path).stat().st_size < 1000:
        raise RuntimeError("Required background music is missing or invalid; render stopped.");

    # 7. Render
    _checkpoint(stop_event, pause_event)
    _progress(progress_callback, "Rendering with FFmpeg...", 5, 6)
    if not ffmpeg_available():
        raise RuntimeError("FFmpeg not found — install with: pip install imageio-ffmpeg")

    from app.alignment import voice_active_spans

    final = assemble_auto(
        project_dir,
        rows,
        narration=narration_path,
        captions_path=caption_path,
        music_path=music_path,
        duck_spans=voice_active_spans(scenes) if narration_path else None,
        width=width,
        height=height,
        progress_callback=progress_callback,
    )

    _write_manifest(project_dir, rows, scripts_context={
        "script_text": load_script(script_input),
        "ai_meta": ai_meta,
        "scenes": scenes,
        "narration": str(narration_path) if narration_path else None,
        "voice": voice,
        "language": lang,
        "style": style,
        "format": fmt,
        "captions": captions,
        "music": bool(music_path),
        "total_seconds": total_sec,
        "final": str(final),
    })

    _progress(progress_callback, f"Complete → {final}", 6, 6)
    return project_dir


def _write_manifest(project_dir: Path, rows: list[dict[str, Any]], scripts_context: dict) -> None:
    data = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        **scripts_context,
        "clips": rows,
    }
    (project_dir / "timing.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    lines = ["AI STORY VIDEO STUDIO — RENDER", "=" * 50]
    lines.append(f"Total scenes: {len(rows)}")
    lines.append(f"Required duration: {scripts_context.get('total_seconds', 0):.1f}s")
    lines += ["", f"{'#':<4}{'Need(s)':<10}{'Start':<10}{'End':<10}{'Query':<28}{'File'}"]
    for r in rows:
        lines.append(
            f"{r['index']:<4}{r['duration_sec_needed']:<10}"
            f"{r['timeline_start_sec']:<10}{r['timeline_end_sec']:<10}"
            f"{str(r['search_query'])[:26]:<28}{r['file'] or r['status']}"
        )
    (project_dir / "timing.txt").write_text("\n".join(lines), encoding="utf-8")
