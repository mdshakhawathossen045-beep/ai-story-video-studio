"""DreamVideo AI Studio: first-party web app with accounts and private projects.

Run with: uvicorn webapp:app --host 0.0.0.0 --port 7860
Set DREAMVIDEO_SECRET to a long random secret before public deployment.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.deployment_safety import validate_public_deployment_config
from app.db_backend import connect_database, is_unique_violation
from app.script_writer import MAX_SCRIPT_CHARS, write_script
from app.object_storage import is_remote_video, open_remote_video, persist_video, validate_storage_config

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("DREAMVIDEO_DATA", ROOT / "user_data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("DREAMVIDEO_IMAGE_CACHE", str(DATA / "image_cache"))
DB = DATA / "dreamvideo.sqlite3"
SECRET = os.getenv("DREAMVIDEO_SECRET", "")
if not SECRET:
    # Local development only. A stable secret is mandatory for deployment.
    SECRET = "local-dev-" + hashlib.sha256(str(ROOT).encode()).hexdigest()
app = FastAPI(title="DreamVideo AI Studio", docs_url=None, redoc_url=None)
RENDER_SLOT = threading.Semaphore(1)  # one render at a time on free hosts
PROGRESS: dict[str, str] = {}
STYLES = ["documentary", "facts", "history", "mystery", "sleeping-story", "cinematic", "horror", "emotional"]
FORMATS = ["16:9", "9:16"]
MAX_AUDIO = 50 * 1024 * 1024


def db():
    return connect_database(str(DB))


def init_db():
    statements = [
        """CREATE TABLE IF NOT EXISTS users(
          id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
          salt TEXT NOT NULL, password_hash TEXT NOT NULL, created_at INTEGER NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS sessions(
          token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, csrf TEXT NOT NULL,
          expires_at INTEGER NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS projects(
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT NOT NULL,
          script TEXT NOT NULL, style TEXT NOT NULL, video_format TEXT NOT NULL,
          captions INTEGER NOT NULL, music INTEGER NOT NULL, status TEXT NOT NULL,
          output_path TEXT, error TEXT, created_at INTEGER NOT NULL
        )""",
    ]
    with db() as con:
        for statement in statements:
            con.execute(statement)
init_db()


@app.on_event("startup")
def validate_deployment_safety():
    # Public deployments must explicitly attest that the data directory is durable.
    validate_public_deployment_config()
    validate_storage_config()
    # A process restart cannot resume an in-memory render thread. Mark stale jobs
    # explicitly so users are never shown a permanently-running project.
    with db() as con:
        con.execute(
            "UPDATE projects SET status=?, error=? WHERE status IN (?, ?)",
            ("failed", "Render was interrupted by a server restart. Please submit it again.", "queued", "rendering"),
        )


def page(title: str, body: str, user: Optional[dict] = None) -> HTMLResponse:
    name = html.escape(user["display_name"]) if user else ""
    nav = (f'<div class="nav-user">{name}<form method="post" action="/logout"><input type="hidden" name="csrf" value="{user["csrf"]}"><button class="link">Sign out</button></form></div>' if user else '<a href="/login">Sign in</a>')
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="theme-color" content="#10131d"><title>{html.escape(title)} · DreamVideo AI Studio</title>
    <style>
    :root{{--bg:#0d1018;--panel:#171c28;--line:#2a3142;--muted:#9ba6ba;--text:#f4f6fb;--accent:#f0c64b}}
    *{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(ellipse at 70% -10%,#252c43 0,transparent 48%),var(--bg);color:var(--text);font:15px/1.55 Inter,system-ui,Arial,sans-serif}}
    .wrap{{max-width:1060px;margin:auto;padding:24px 20px 60px}}header{{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--line);padding:12px 0 20px;margin-bottom:32px}}
    .brand{{font-weight:800;letter-spacing:.06em;font-size:17px}}.brand span{{color:var(--accent)}}a{{color:var(--accent);text-decoration:none}}.nav-user{{display:flex;align-items:center;gap:18px;color:var(--muted)}}h1{{font-size:clamp(28px,5vw,42px);line-height:1.1;margin:0 0 10px}}h2{{font-size:20px;margin:0 0 16px}}p,.muted{{color:var(--muted)}}.panel{{background:linear-gradient(145deg,#1a2030,#141925);border:1px solid var(--line);border-radius:18px;padding:22px;margin:20px 0;box-shadow:0 18px 55px #0002}}
    label{{display:block;font-weight:650;margin:15px 0 7px}}input,textarea,select{{width:100%;border:1px solid #394258;background:#0e1320;color:var(--text);border-radius:10px;padding:13px;font:inherit}}textarea{{min-height:190px;resize:vertical}}input[type=checkbox]{{width:auto;accent-color:var(--accent)}}.checks{{display:flex;gap:22px;flex-wrap:wrap;margin:16px 0}}.checks label{{display:flex;gap:8px;align-items:center;margin:0}}
    .grid{{display:grid;grid-template-columns:1.6fr 1fr;gap:18px}}.btn{{display:inline-flex;justify-content:center;align-items:center;background:var(--accent);color:#171717;font-weight:800;border:0;border-radius:11px;padding:13px 20px;cursor:pointer;font-size:15px}}.btn.secondary{{background:#293247;color:#fff}}.btn.full{{width:100%;margin-top:16px}}.link{{border:0;background:none;color:var(--accent);font:inherit;cursor:pointer}}.row{{display:flex;justify-content:space-between;gap:12px;align-items:center}}.project{{border-top:1px solid var(--line);padding:16px 0}}.pill{{font-size:12px;padding:4px 9px;border-radius:99px;background:#2a3142;color:#dbe2f1}}.error{{color:#ff8b8b}}.hint{{font-size:13px;color:var(--muted)}}.auth{{max-width:460px;margin:50px auto}}footer{{text-align:center;color:#737f94;font-size:12px;margin-top:48px}}
    @media(max-width:720px){{.grid{{grid-template-columns:1fr}}.wrap{{padding:16px 14px 40px}}.panel{{padding:17px}}header{{margin-bottom:24px}}}}
    </style></head><body><main class="wrap"><header><div class="brand">DREAMVIDEO <span>AI STUDIO</span></div>{nav}</header>{body}<footer>DreamVideo AI Studio · Create stories worth watching</footer></main></body></html>"""
    return HTMLResponse(doc)


def ai_visuals_ready() -> bool:
    """Return whether the required free-tier AI image provider is configured."""
    try:
        from app.cloudflare_images import is_configured
        return bool(is_configured())
    except Exception:
        return False


AI_VISUALS_SETUP_MESSAGE = (
    "Original AI scene images are not configured yet. Add CLOUDFLARE_API_TOKEN "
    "and CLOUDFLARE_ACCOUNT_ID to the server environment. Video generation will "
    "use the provider only within its available free allocation; free limits may "
    "change. Do not enable paid billing for this zero-cost setup."
)


def hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000).hex()


def get_user(request: Request):
    token = request.cookies.get("dv_session", "")
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as con:
        row = con.execute("""SELECT u.id,u.email,u.display_name,s.csrf FROM sessions s
          JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?""",
          (token_hash, int(time.time()))).fetchone()
    return dict(row) if row else None


def csrf_ok(user: dict, token: str) -> bool:
    return bool(user and hmac.compare_digest(user["csrf"], token or ""))


def session_response(url: str, user_id: str, status: int = 303):
    token, csrf = secrets.token_urlsafe(36), secrets.token_urlsafe(24)
    with db() as con:
        con.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                    (hashlib.sha256(token.encode()).hexdigest(), user_id, csrf, int(time.time()) + 60*60*24*14))
    response = RedirectResponse(url, status_code=status)
    response.set_cookie("dv_session", token, httponly=True, secure=(os.getenv("DREAMVIDEO_PUBLIC_DEPLOYMENT", "0") == "1" or os.getenv("DREAMVIDEO_HTTPS", "0") == "1"),
                        samesite="lax", max_age=60*60*24*14, path="/")
    return response


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return RedirectResponse("/studio" if get_user(request) else "/login", status_code=303)


def registration_open() -> bool:
    """Only the first (owner) account may register unless explicitly opened."""
    if os.getenv("DREAMVIDEO_ALLOW_REGISTRATION", "0").strip() == "1":
        return True
    with db() as con:
        return con.execute("SELECT id FROM users LIMIT 1").fetchone() is None


def registration_closed_page() -> HTMLResponse:
    response = page("Registration closed", '<section class="auth panel"><h2>Registration is closed.</h2><a href="/login">Sign in</a></section>')
    response.status_code = 403
    return response


@app.get("/register", response_class=HTMLResponse)
def register_page():
    if not registration_open():
        return registration_closed_page()
    body = """<section class="auth panel"><h1>Create your account</h1><p>Keep your video projects together in your private studio.</p>
    <form method="post" action="/register"><label>Your name</label><input name="name" required maxlength="60" autocomplete="name">
    <label>Email</label><input name="email" type="email" required maxlength="190" autocomplete="email">
    <label>Password</label><input name="password" type="password" required minlength="10" autocomplete="new-password">
    <button class="btn full">Create account</button></form><p class="hint">Already registered? <a href="/login">Sign in</a></p></section>"""
    return page("Create account", body)


@app.post("/register")
def register(name: str = Form(...), email: str = Form(...), password: str = Form(...)):
    if not registration_open():
        return registration_closed_page()
    name, email = name.strip()[:60], email.strip().lower()
    if len(password) < 10 or len(password) > 256 or not name or len(email) > 190:
        return page("Account error", '<section class="auth panel"><h2 class="error">Please use a name, valid email and password of at least 10 characters.</h2><a href="/register">Try again</a></section>')
    salt = secrets.token_bytes(16)
    user_id = uuid.uuid4().hex
    try:
        with db() as con:
            con.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                        (user_id, email, name, salt.hex(), hash_password(password, salt), int(time.time())))
    except Exception as exc:
        if not is_unique_violation(exc):
            raise
        return page("Account exists", '<section class="auth panel"><h2>This email already has an account.</h2><a href="/login">Sign in</a></section>')
    return session_response("/studio", user_id)


@app.get("/login", response_class=HTMLResponse)
def login_page():
    body = """<section class="auth panel"><h1>Welcome back</h1><p>Sign in to your DreamVideo workspace.</p>
    <form method="post" action="/login"><label>Email</label><input name="email" type="email" required autocomplete="email">
    <label>Password</label><input name="password" type="password" required autocomplete="current-password">
    <button class="btn full">Sign in</button></form><p class="hint">New here? <a href="/register">Create an account</a></p></section>"""
    return page("Sign in", body)


@app.post("/login")
def login(email: str = Form(...), password: str = Form(...)):
    with db() as con:
        row = con.execute("SELECT id,salt,password_hash FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
    valid = False
    if row:
        valid = hmac.compare_digest(hash_password(password, bytes.fromhex(row["salt"])), row["password_hash"])
    if not valid:
        return page("Sign in", '<section class="auth panel"><h2 class="error">Email or password is incorrect.</h2><a href="/login">Try again</a></section>')
    return session_response("/studio", row["id"])


@app.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    user = get_user(request)
    if user and csrf_ok(user, csrf):
        token = request.cookies.get("dv_session", "")
        with db() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("dv_session", path="/")
    return response


def require_user(request: Request):
    return get_user(request)


@app.get("/studio", response_class=HTMLResponse)
def studio(request: Request):
    return studio_page(request)


def studio_page(request: Request, draft: str = "", notice: str = "", topic: str = ""):
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        projects = con.execute("SELECT * FROM projects WHERE user_id=? ORDER BY created_at DESC LIMIT 30", (user["id"],)).fetchall()
    items = []
    for p in projects:
        video_available = bool(p["output_path"]) and (is_remote_video(p["output_path"]) or Path(p["output_path"]).is_file())
        action = ""
        if p["status"] == "completed" and video_available:
            action = (f'<video controls preload="metadata" playsinline style="width:100%;max-height:420px" src="/projects/{p["id"]}/preview"></video>'
                      f'<a href="/projects/{p["id"]}/download">Download MP4</a>')
        elif p["status"] == "failed":
            action = (f'<form method="post" action="/projects/{p["id"]}/retry"><input type="hidden" name="csrf" value="{user["csrf"]}">'
                      '<button class="btn secondary">Try again</button></form>')
        elif p["status"] in ("queued", "rendering"):
            action = f'<p class="hint live" data-id="{p["id"]}">{html.escape(PROGRESS.get(p["id"], "Waiting..."))}</p>'
        err = f'<p class="hint error">{html.escape((p["error"] or "")[:240])}</p>' if p["status"] == "failed" else ""
        items.append(f'<div class="project"><div class="row"><strong>{html.escape(p["title"])}</strong><span class="pill">{html.escape(p["status"])}</span></div><p class="hint">{time.strftime("%d %b %Y · %H:%M", time.localtime(p["created_at"]))} · {html.escape(p["video_format"])}</p>{action}{err}</div>')
    list_html = "".join(items) or '<p class="muted">Your saved videos will appear here.</p>'
    visual_notice = (f'<section class="panel"><h2 class="error">AI visuals are not connected</h2><p>{html.escape(AI_VISUALS_SETUP_MESSAGE)}</p></section>' if not ai_visuals_ready() else "")
    body = f"""<div class="row"><div><p class="hint">YOUR PRIVATE WORKSPACE</p><h1>Create your next story.</h1><p class="muted">One simple workspace for scripts, voiceovers and finished videos.</p></div></div>
    {visual_notice}
    {f'<p class="error">{html.escape(notice)}</p>' if notice else ""}
    <form class="panel" method="post" action="/script">
    <input type="hidden" name="csrf" value="{user["csrf"]}">
    <h2>1. Draft a script from a topic (optional)</h2><label>Topic</label><input name="topic" required maxlength="300" value="{html.escape(topic)}">
    <div class="grid"><div><label>Style</label><select name="style">{''.join(f'<option value="{s}">{s.replace("-", " ").title()}</option>' for s in STYLES)}</select></div>
    <div><label>Length (approximate)</label><select name="minutes">{''.join(f'<option value="{m}">{m} min</option>' for m in range(1, 11))}</select></div></div>
    <button class="btn secondary full">Write draft</button><p class="hint">Check the facts before making the video. AI can be wrong.</p></form>
    <form class="panel" method="post" action="/projects" enctype="multipart/form-data">
    <input type="hidden" name="csrf" value="{user["csrf"]}">
    <h2>2. Make the video</h2><label>Narration script (read aloud exactly as written)</label><textarea name="script" required maxlength="{MAX_SCRIPT_CHARS}" placeholder="Paste or draft your narration...">{html.escape(draft)}</textarea>
    <div class="grid"><div><label>Voiceover (optional)</label><input type="file" name="voiceover" accept=".mp3,.wav,.m4a,.ogg,.flac,audio/*"><p class="hint">Upload your own narration. Without a file, the built-in voice is used.</p></div>
    <div><label>Video style</label><select name="style">{''.join(f'<option value="{s}">{s.replace("-", " ").title()}</option>' for s in STYLES)}</select>
    <label>Format</label><select name="video_format"><option>16:9</option><option>9:16</option></select></div></div>
    <div class="checks"><label><input type="checkbox" name="captions" checked> Captions</label><label><input type="checkbox" name="music" checked> Background music</label></div>
    <button class="btn" type="submit">Generate video</button></form>
    <section class="panel"><div class="row"><h2>My videos</h2><span class="pill">{len(projects)} projects</span></div>{list_html}</section>"""
    body += """<script>
    const live = [...document.querySelectorAll('.live')];
    if (live.length) setInterval(async () => {
      const r = await fetch('/projects/status'); if (!r.ok) return;
      const data = await r.json(); let done = false;
      for (const el of live) { const d = data[el.dataset.id]; if (!d) continue;
        el.textContent = d.progress; if (d.status === 'completed' || d.status === 'failed') done = true; }
      const box = document.querySelector('textarea[name=script]');
      if (done && !box.value.trim()) location.reload();
    }, 5000);
    </script>"""
    return page("Studio", body, user)


@app.post("/script", response_class=HTMLResponse)
def draft_script(request: Request, topic: str = Form(...), style: str = Form("documentary"),
                 minutes: int = Form(1), csrf: str = Form("")):
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if not csrf_ok(user, csrf) or style not in STYLES:
        return HTMLResponse("Invalid form session. Refresh and try again.", status_code=403)
    try:
        return studio_page(request, draft=write_script(topic, style, minutes), topic=topic)
    except (ValueError, RuntimeError) as exc:
        return studio_page(request, notice=str(exc), topic=topic)


@app.get("/projects/status")
def project_status(request: Request):
    user = require_user(request)
    if not user:
        return JSONResponse({}, status_code=401)
    with db() as con:
        rows = con.execute("SELECT id,status FROM projects WHERE user_id=? ORDER BY created_at DESC LIMIT 30", (user["id"],)).fetchall()
    return JSONResponse({r["id"]: {"status": r["status"], "progress": PROGRESS.get(r["id"], r["status"])} for r in rows})


def render_project(project_id: str, user_id: str, script: str, style: str, video_format: str,
                   captions: bool, music: bool, voice_path: Optional[str]):
    PROGRESS[project_id] = "Waiting for the current render to finish..."
    with RENDER_SLOT:
        _run_render(project_id, user_id, script, style, video_format, captions, music, voice_path)
    PROGRESS.pop(project_id, None)


def _run_render(project_id, user_id, script, style, video_format, captions, music, voice_path):
    try:
        if not ai_visuals_ready():
            raise RuntimeError(AI_VISUALS_SETUP_MESSAGE)
        from app.pipeline import generate_video
        out = DATA / "users" / user_id / project_id
        out.mkdir(parents=True, exist_ok=True)
        with db() as con:
            con.execute("UPDATE projects SET status='rendering' WHERE id=? AND user_id=?", (project_id, user_id))
        def progress(message: str, current: int = 0, total: int = 0):
            PROGRESS[project_id] = message[:200]
        project_dir = generate_video(
            script_input=script, output_dir=str(out), project_name=project_id,
            voice="Male 1 (American)", user_voiceover=voice_path, lang="en",
            style=style, fmt=video_format, captions=captions, music=music,
            use_ai=(os.getenv("DREAMVIDEO_ENABLE_AI_DIRECTOR", "0").strip() == "1"),
            christian=False, progress_callback=progress,
        )
        final = Path(project_dir) / "final.mp4"
        if not final.is_file():
            raise RuntimeError("Render finished but final.mp4 was not created.")
        saved_video_path = persist_video(final, user_id, project_id)
        with db() as con:
            con.execute("UPDATE projects SET status='completed',output_path=?,error=NULL WHERE id=? AND user_id=?",
                        (saved_video_path, project_id, user_id))
    except Exception as exc:
        with db() as con:
            con.execute("UPDATE projects SET status='failed',error=? WHERE id=? AND user_id=?",
                        (str(exc)[:2000], project_id, user_id))


@app.post("/projects")
async def create_project(request: Request, script: str = Form(...), style: str = Form("documentary"),
                         video_format: str = Form("16:9"), captions: Optional[str] = Form(None),
                         music: Optional[str] = Form(None), csrf: str = Form(""),
                         voiceover: Optional[UploadFile] = File(None)):
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if not csrf_ok(user, csrf):
        return HTMLResponse("Invalid form session. Refresh and try again.", status_code=403)
    if not ai_visuals_ready():
        response = page(
            "AI visuals not configured",
            f'<section class="panel"><h2 class="error">Video generation is not ready</h2><p>{html.escape(AI_VISUALS_SETUP_MESSAGE)}</p><a href="/studio">Back to studio</a></section>',
            user,
        )
        response.status_code = 503
        return response
    script = script.strip()
    if not script or len(script) > MAX_SCRIPT_CHARS or style not in STYLES or video_format not in FORMATS:
        return HTMLResponse("Please check your script and video settings.", status_code=400)
    if voiceover and voiceover.filename:
        ext = Path(voiceover.filename).suffix.lower()
        if ext not in {".mp3", ".wav", ".m4a", ".ogg", ".flac"}:
            return HTMLResponse("Unsupported voice file. Use MP3, WAV, M4A, OGG or FLAC.", status_code=400)
        raw = await voiceover.read(MAX_AUDIO + 1)
        if len(raw) > MAX_AUDIO:
            return HTMLResponse("Voiceover must be 50 MB or smaller.", status_code=413)
    else:
        raw, ext = None, ""
    project_id = uuid.uuid4().hex
    title = " ".join(script.split())[:58] or "Untitled video"
    project_dir = DATA / "users" / user["id"] / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    voice_path = None
    if raw is not None:
        voice_path = str(project_dir / ("voiceover" + ext))
        Path(voice_path).write_bytes(raw)
    with db() as con:
        con.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (project_id, user["id"], title, script, style, video_format,
                     int(bool(captions)), int(bool(music)), "queued", None, None, int(time.time())))
    threading.Thread(target=render_project, args=(project_id, user["id"], script, style, video_format,
                      bool(captions), bool(music), voice_path), daemon=False).start()
    return RedirectResponse("/studio", status_code=303)


@app.post("/projects/{project_id}/retry")
def retry_project(project_id: str, request: Request, csrf: str = Form("")):
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if not csrf_ok(user, csrf):
        return HTMLResponse("Invalid form session. Refresh and try again.", status_code=403)
    with db() as con:
        # Conditional update so a double tap cannot start two renders.
        claimed = con.execute("UPDATE projects SET status='queued',error=NULL WHERE id=? AND user_id=? AND status='failed'",
                              (project_id, user["id"])).rowcount
        row = con.execute("SELECT * FROM projects WHERE id=? AND user_id=?", (project_id, user["id"])).fetchone()
    if claimed:
        voices = sorted((DATA / "users" / user["id"] / project_id).glob("voiceover.*"))
        threading.Thread(target=render_project, args=(project_id, user["id"], row["script"], row["style"],
                         row["video_format"], bool(row["captions"]), bool(row["music"]),
                         str(voices[0]) if voices else None), daemon=False).start()
    return RedirectResponse("/studio", status_code=303)


@app.get("/projects/{project_id}/preview")
def preview_project(project_id: str, request: Request):
    response = download_project(project_id, request)
    if "content-disposition" in response.headers:
        response.headers["content-disposition"] = "inline"
    return response


@app.get("/projects/{project_id}/download")
def download_project(project_id: str, request: Request):
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        row = con.execute("SELECT title,output_path,status FROM projects WHERE id=? AND user_id=?",
                          (project_id, user["id"])).fetchone()
    if not row or row["status"] != "completed" or not row["output_path"] or (not is_remote_video(row["output_path"]) and not Path(row["output_path"]).is_file()):
        return HTMLResponse("Video is not ready.", status_code=404)
    filename = "DreamVideo-" + project_id[:8] + ".mp4"
    if is_remote_video(row["output_path"]):
        from fastapi.responses import StreamingResponse
        body = open_remote_video(row["output_path"])
        return StreamingResponse(
            body.iter_chunks(chunk_size=1024 * 1024),
            media_type="video/mp4",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    return FileResponse(row["output_path"], media_type="video/mp4", filename=filename)
