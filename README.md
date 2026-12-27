# AI Story Video Studio

> **Render online, free — Actions tab:** this repo ships a **Render video**
> workflow (`.github/workflows/render.yml`). Click **Actions → Render video →
> Run workflow**, paste a story, and the run downloads `final.mp4` as an
> artifact. Free (2,000 min/month, public repos), no extra accounts.
>
> A **Gradio web wrapper** (`app.py`) is also included — deployable to any
> Gradio host (note: Hugging Face free-tier Gradio Spaces now require PRO).

Paste a story script → get a finished narrated MP4, fully automatically.

The voice is the master clock. Edge-TTS (free neural voices, no API key) reads
the script and returns word-level timestamps. Those timestamps drive the whole
production: every scene gets its exact real duration, stock footage is trimmed
to fit, captions highlight words as they are spoken, and background music is
ducked under the narration.

## What it does

1. **Scene planning** — optional AI "director" that understands the story and
   splits it into natural scenes. Providers: OpenAI, Anthropic Claude, Google
   Gemini, Groq Llama, DeepSeek, Mistral, Together, OpenRouter, NVIDIA —
   pick one,
   several or ALL in **Settings → API Keys** (auto-failover on auth / credit /
   rate-limit). Without AI a local parser splits the story into scenes.
2. **Narration + word timing** — Edge-TTS synthesizes the voiceover and emits
   word timestamps (handles the Edge-TTS v7 `SentenceBoundary` API by
   interpolating per-word timing). 324 voices available (curated favorites
   first, then every Edge-TTS voice by id). **Multi-language**: set a language
   (or leave "Auto") and the app detects the script's script, chooses a
   matching neural voice (Spanish, German, Hindi, Arabic, Chinese, Japanese,
   Korean, Russian, Thai, Hebrew, Greek…) and a caption font that covers it.
   Pauses between sentences are absorbed so the video always covers the full
   narration. Long scripts (> ~550 words) are **auto-split internally** into
   parts — each part is planned and spoken separately (reliable, no TTS
   timeouts), then the scene timelines are merged and the narration parts
   joined into one file.
3. **Voice → scene alignment** — each scene gets an exact start/end on the master
   clock from the words it contains; scenes that can't be matched fall back to a
   word-count estimate.
4. **Stock footage** — searches Mixkit / Pexels / Pixabay / Coverr (whichever
   works), ranks clips, downloads the best one per scene. Fallback chain: primary
   query → stock keyword query (e.g. "storm night") → content words → generic,
   so each scene gets its **own distinct clip** — footage is never silently
   duplicated. Downloads are time-capped so one slow link can't stall the run.
   If a scene's video searches come up empty it still gets a **stock still
   image** (Ken Burns in the render); genuine no-footage scenes are marked
   `missing` in `timing.json` and skipped — and remaining visuals are rescaled
   so the video always spans the full narration (never a repeated last clip).
5. **Captions** — word-accurate `.ass` karaoke (word-by-word highlight) burned in,
   plus `.srt` for editors.
6. **Music** — uses a track in `music/` if present, otherwise synthesizes an
   ambient bed matched to the story mood, ducked under the voice.
7. **Render** — FFmpeg (bundled via `imageio-ffmpeg`): center-crop to the target
   ratio, hard cuts, muted stock audio, last scene extended so transitions never
   clip the narration.

## Install

```powershell
pip install -r requirements.txt
```

`requirements.txt`:
- `edge-tts>=7.2.8` (v6.x is blocked by Microsoft — 403)
- `imageio-ffmpeg` (bundles FFmpeg)
- `customtkinter`, `pillow` (desktop UI)
- `requests`, `python-dotenv`, `mutagen`

## CLI

```powershell
python main.py -s my_story.txt --format 9:16
python main.py -s examples\sample_script.txt --voice "Female 1 (American)" --style horror
python main.py -s mi_historia.txt --lang es   # Spanish voice + captions
python main.py --list-voices
```

Options: `-s/--script  -o/--output  --name  --voice  --style  --format 16:9|9:16|1:1
--no-captions  --no-music  --voiceover <file>  --source auto|mixkit|pixabay|coverr|pexels
--lang auto|en|es|de|fr|it|pt|ru|ar|hi|zh|ja|ko|tr|nl|pl|vi|id|sv|el|uk|cs|ro|hu
--api-key (pixabay)  --pexels-key  --no-ai  --pace  --no-fallbacks`.

## Desktop app (one-click)

```powershell
python ui.py
```

Paste the script, pick a voice / style / format / language, toggle music &
captions, and press **Generate**. The **Language** dropdown defaults to "Auto
(detect from script)" — the app reads the script's script (Latin, Cyrillic,
Arabic, Devanagari, CJK, Greek, Hebrew, Thai…) and picks a matching Edge-TTS
voice plus a font that covers it (e.g. Microsoft YaHei for Chinese/Japanese/
Korean). The voice menu has a **Search voices…** dialog that filters all 324
voices live as you type, with a fully scrollable list. While a run is active
you can **Pause/Resume** (pauses between clips/parts) or **Stop** (cancels and
keeps the partial run folder). After a successful run, **Open folder** and
**Open video** do exactly what they say. **API Keys…** opens Backend Settings:
an "AI director — which providers to use" section picks ONE / SEVERAL / ALL of
the available AI providers (OpenAI, Anthropic, Gemini, Groq, DeepSeek, Mistral,
   Together, OpenRouter, NVIDIA), below it per-provider key panels let you add / remove /
change any number of keys — and at runtime the app auto-switches to the next
key (and next provider) on auth, credit or rate-limit errors. **Clear cache**
deletes all run folders in `downloads/` (footage + finished videos) to free
disk space — the reusable **clip library** (`downloads/library/`) is always
kept. A live progress log shows each stage; the finished video lands in
`downloads/<timestamp>_<name>/final.mp4` (with `timing.json`, `timing.txt`,
`assets/`, `videos/`).

### Newer features

- **Tabbed options bar** — Video (voice / style / format / language / manual
  clip picking), Captions, Audio and AI tabs keep the layout compact.
- **Caption styles & size** — Classic, Cinematic, Minimal, Bold Pop, Neon and
  Serif caption styles, plus a 50%–200% size slider (burned-in `.ass` with
  word-by-word highlight).
- **Christian footage style** — a "christian" style that only searches
  Jesus / cross / church / Bible themes for every scene and still-image
  fallback.
- **Manual clip picker** — switch on "Choose clip manually (3 options per
  scene)": a panel shows three thumbnails per scene (source, duration, title);
  click one and press **Next**, or **Auto (best)** / **Cancel**. Works in batch
  queues too.
- **Local clip library** — previously downloaded clips are indexed by keyword
  and reused instantly (zero network, same dedup guarantees) instead of
  re-searching every time.
- **Batch queue** — paste several scripts (or **Split + Add** on `---`
  separators), they render back-to-back automatically, each failure logged
  without stopping the rest.

## API keys (all optional)

| Key | Where | Used for |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | `.env` or Settings | AI scene director (OpenRouter) |
| `OPENAI_API_KEY` | `.env` or Settings | AI scene director (OpenAI) |
| `ANTHROPIC_API_KEY` | `.env` or Settings | AI scene director (Anthropic Claude) |
| `GEMINI_API_KEY` | `.env` or Settings | AI scene director (Google Gemini) |
| `GROQ_API_KEY` | `.env` or Settings | AI scene director (Groq Llama) |
| `DEEPSEEK_API_KEY` | `.env` or Settings | AI scene director (DeepSeek) |
| `MISTRAL_API_KEY` | `.env` or Settings | AI scene director (Mistral) |
| `TOGETHER_API_KEY` | `.env` or Settings | AI scene director (Together AI) |
| `NVIDIA_API_KEY` | `.env` or Settings | AI scene director (NVIDIA build.nvidia.com) |
| `NVIDIA_MODEL` | `.env` | NVIDIA model override (default `deepseek-ai/deepseek-v4-pro-0813`) |
| `PIXABAY_API_KEY` | `.env` or Settings | Pixabay stock footage |
| `PEXELS_API_KEY` | `.env` or Settings | Pexels stock footage |
| `UNSPLASH_ACCESS_KEY` | `.env` or Settings | Unsplash stock images (scene still-image fallback) |

In the app, **Settings → API Keys** stores any number of keys per provider in
`settings.json` (keep that file private). The **AI director** section chooses
which AI providers to use — ONE, SEVERAL or ALL — and at runtime the app tries
them in that order, auto-switching to the next key / provider on auth, credit
or rate-limit errors, so a dead key never stalls a run.

Create `.env` from `.env.example` (or use `settings.example.json` in the app's
Settings dialog). Voice and music need no keys.

> **Security:** `.env` and `settings.json` contain your real keys and are
> excluded from git. The repository ships only placeholder templates.

## Running from source

```powershell
git clone <this-repo-url>
cd ai-story-video-studio
python -m pip install -r requirements.txt
copy .env.example .env   # optional — add your keys
python ui.py             # desktop app
# or headless:
python main.py -s examples/sample_script.txt --style cinematic
```

Requires Python 3.10+ on Windows (target platform); FFmpeg is bundled via
`imageio-ffmpeg`.

## Screenshots

*(Add a screenshot here, e.g. `docs/screenshot.png`)*

## Contributing

- Report issues and feature ideas in the Issues tab.
- Keep changes small and documented; run the smoke tests in
  `tests/` (see `app/` for the pipeline test suites) before opening a PR.

## License

MIT — see [LICENSE](LICENSE).

## Run folder layout

```
downloads/20260827_162537_lighthouse_v3/
├── final.mp4            finished video
├── timing.json          machine-readable manifest (clips, timings, scenes)
├── timing.txt           human-readable table
├── script.txt           normalized script
├── ai_plan.json         AI director plan (if used)
├── captions.ass/.srt    word-accurate captions
├── assets/              narration.mp3, music.mp3, word_timings.json
└── videos/              downloaded per-scene clips
```

## How alignment works

`app/alignment.py` finds each scene's dialogue inside the TTS word stream
(`_find_run`), takes `PRE_PAD` before and `POST_PAD` after the spoken words,
enforces minimum gaps, then absorbs inter-sentence pauses into the preceding
scene and stretches the final scene to the full narration length. The video is
assembled so visual length ≥ narration length — narration is never cut.

## DreamVideo web studio (account-based)

The repository includes a first-party FastAPI web app with email/password accounts, private project records, script entry, optional external voice upload, render status, and MP4 downloads. It is separate from the legacy Gradio demo.

Run locally:

```bash
python -m pip install -r requirements.txt
# Set a unique, long random value for DREAMVIDEO_SECRET before public deployment.
uvicorn webapp:app --host 0.0.0.0 --port 7860
```

Set `DREAMVIDEO_DATA` to a persistent writable directory. For a public HTTPS deployment, set `DREAMVIDEO_SECRET` to a strong random secret and `DREAMVIDEO_HTTPS=1`. The SQLite database and user files are stored under `DREAMVIDEO_DATA`; use persistent storage and backups. Do not deploy with the development fallback secret or ephemeral storage.

 
### Zero-cost render setup

The account-based web studio uses Edge-TTS for narration and Cloudflare Workers AI
for original scene images. Before accepting a render, the app checks that
`CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` are configured on the server.
If they are missing, the studio explains what is needed instead of starting a
job that is guaranteed to fail. Use the provider only within its available free
allocation and do not enable paid billing; free quotas and terms can change.
The web app does not silently switch to stock footage.


## Public deployment data-safety guard

The account-based web studio uses SQLite and stores uploaded voiceovers and rendered
MP4 files under `DREAMVIDEO_DATA`. Do not deploy it to an ephemeral filesystem:
restarts, redeploys, or scale-to-zero events can erase both the database and files.

Before enabling public deployment, set all of the following only after confirming
the hosting provider actually preserves the configured directory across restarts
and redeploys:

- `DREAMVIDEO_PUBLIC_DEPLOYMENT=1`
- `DREAMVIDEO_SECRET` to a unique random secret of at least 32 characters
- `DREAMVIDEO_DATA` to the durable data directory
- `DREAMVIDEO_STORAGE_PERSISTENT=1` as an explicit operator confirmation

When public-deployment mode is enabled, the app refuses to start if these checks
are missing. This is a configuration guard, not proof that a host's storage is
durable. Render Free web services have ephemeral filesystems and must not be
marked persistent. No automatic deletion or paid billing is enabled by this guard.


### Optional hosted PostgreSQL database

By default, the web studio uses local SQLite. To use a hosted PostgreSQL database
such as a free Neon project, install the requirements and set `DATABASE_URL`
to the provider's PostgreSQL connection string (keep it private and use the
provider's SSL-enabled URL). Leave it blank for local SQLite.

This switches the account, session and project *metadata* database only.
Uploaded voiceovers and rendered MP4 files still live under `DREAMVIDEO_DATA`;
a PostgreSQL connection does not make those files durable. Public deployment
still requires a host with persistent file storage or a separately configured
object-storage adapter. No automatic migration of an existing SQLite database
is performed, so do not point a live site at a new database until its records
have been safely migrated and verified. Free database quotas and availability
can change; do not enable paid billing.


### Optional private video object storage

The default storage backend remains local. To persist finished MP4s in a private
S3-compatible bucket (for example, Cloudflare R2), set
`DREAMVIDEO_STORAGE_BACKEND=s3` and provide `S3_ENDPOINT_URL`, `S3_BUCKET`,
`S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY`. R2 uses an account-specific
endpoint and S3-compatible credentials. Keep the bucket private: the app streams
downloads only after checking the signed-in user's ownership of the project.

This stores the final MP4, not every temporary render asset. The uploaded
voiceover and working render directory still use `DREAMVIDEO_DATA` while a job
runs. If object upload fails, the project is not marked completed. The local
backend remains the default until the storage provider is configured and tested.
Do not add a payment method or enable paid billing to activate storage; confirm
the selected account's free-tier setup first. Free allowances can change.


### GitHub Actions render workflow retention

The manual GitHub Actions render workflow stores its downloadable MP4 artifact for
90 days (subject to the repository's GitHub Actions retention policy). This is a
longer temporary download window, not permanent video storage. GitHub Actions
artifacts expire and must not be treated as the user's video archive. Permanent
history requires a separately configured persistent disk or private object-storage
account with verified free-tier limits. The repository does not create provider
accounts, add payment methods, or enable billing. The web studio's optional S3
adapter remains disabled unless its owner explicitly configures credentials.

### Optional AI scene director in the web studio

The web studio keeps deterministic local scene parsing as its zero-cost default.
To use the AI scene director, set DREAMVIDEO_ENABLE_AI_DIRECTOR=1 only after
verifying that the selected configured provider/model is genuinely free for the
intended usage. Provider pricing and free quotas can change; this flag does not
make a paid model free. If the provider is absent or fails, the pipeline falls
back to local scene parsing and reports the fallback in render progress.


### Optional private storage for GitHub Actions renders

The manual render workflow can also copy a finished MP4 to a private S3-compatible
bucket when the repository owner explicitly adds `S3_ENDPOINT_URL`, `S3_BUCKET`,
`S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY` as GitHub Actions secrets. The
workflow skips this step when those secrets are absent and keeps the 90-day
artifact instead. The bucket must remain private; the workflow writes the
private `s3://` object location to the Actions run summary. This integration
does not create a bucket or verify that the provider's free allowance is
sufficient. Configure it only after confirming the provider's free tier and
never enable paid billing.