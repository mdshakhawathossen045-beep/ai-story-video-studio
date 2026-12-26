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
import shutil
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("DREAMVIDEO_DATA", ROOT / "user_data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / "dreamvideo.sqlite3"
SECRET = os.getenv("DREAMVIDEO_SECRET", "")
if not SECRET:
    # Local development only. A stable secret is mandatory for deployment.
    SECRET = "local-dev-" + hashlib.sha256(str(ROOT).encode()).hexdigest()
app = FastAPI(title="DreamVideo AI Studio", docs_url=None, redoc_url=None)
LOCK = threading.Lock()
STYLES = ["documentary", "facts", "history", "mystery", "sleeping-story", "cinematic", "horror", "emotional"]
FORMATS = ["16:9", "9:16"]
MAX_AUDIO = 50 * 1024 * 1024
PROJECT_RETENTION_SECONDS = 48 * 60 * 60
CLEANUP_INTERVAL_SECONDS = 60 * 60
CLEANUP_LOCK = threading.Lock()
_last_cleanup_at = 0.0


def db():
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
          salt TEXT NOT NULL, password_hash TEXT NOT NULL, created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions(
          token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, csrf TEXT NOT NULL,
          expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS projects(
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT NOT NULL,
          script TEXT NOT NULL, style TEXT NOT NULL, video_format TEXT NOT NULL,
          captions INTEGER NOT NULL, music INTEGER NOT NULL, status TEXT NOT NULL,
          output_path TEXT, error TEXT, created_at INTEGER NOT NULL
        );
        """)
init_db()


def cleanup_expired_projects(now: Optional[int] = None) -> int:
    """Delete completed/failed project history and files after 48 hours.

    User accounts are deliberately retained. Active queued/rendering jobs are
    never selected. Files are removed only from the expected per-project folder.
    """
    global _last_cleanup_at
    current = int(time.time() if now is None else now)
    cutoff = current - PROJECT_RETENTION_SECONDS
    with CLEANUP_LOCK:
        with db() as con:
            expired = con.execute(
                "SELECT id,user_id FROM projects WHERE created_at < ? AND status IN ('completed','failed')",
                (cutoff,),
            ).fetchall()
            for row in expired:
                user_dir = (DATA / "users" / row["user_id"]).resolve()
                project_dir = DATA / "users" / row["user_id"] / row["id"]
                try:
                    resolved = project_dir.resolve()
                    if resolved.parent == user_dir and resolved.exists():
                        if resolved.is_dir():
                            shutil.rmtree(resolved)
                        else:
                            resolved.unlink()
                except (OSError, RuntimeError):
                    # Keep the history row if its files could not be safely removed.
                    continue
                con.execute("DELETE FROM projects WHERE id=? AND user_id=?", (row["id"], row["user_id"]))
        _last_cleanup_at = time.monotonic()
        return len(expired)


@app.on_event("startup")
def cleanup_on_startup():
    cleanup_expired_projects()


@app.middleware("http")
async def periodic_project_cleanup(request: Request, call_next):
    global _last_cleanup_at
    if time.monotonic() - _last_cleanup_at >= CLEANUP_INTERVAL_SECONDS:
        cleanup_expired_projects()
    return await call_next(request)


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
    response.set_cookie("dv_session", token, httponly=True, secure=os.getenv("DREAMVIDEO_HTTPS", "0") == "1",
                        samesite="lax", max_age=60*60*24*14, path="/")
    return response


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return RedirectResponse("/studio" if get_user(request) else "/login", status_code=303)


@app.get("/register", response_class=HTMLResponse)
def register_page():
    body = """<section class="auth panel"><h1>Create your account</h1><p>Keep your video projects together in your private studio.</p>
    <form method="post" action="/register"><label>Your name</label><input name="name" required maxlength="60" autocomplete="name">
    <label>Email</label><input name="email" type="email" required maxlength="190" autocomplete="email">
    <label>Password</label><input name="password" type="password" required minlength="10" autocomplete="new-password">
    <button class="btn full">Create account</button></form><p class="hint">Already registered? <a href="/login">Sign in</a></p></section>"""
    return page("Create account", body)


@app.post("/register")
def register(name: str = Form(...), email: str = Form(...), password: str = Form(...)):
    name, email = name.strip()[:60], email.strip().lower()
    if len(password) < 10 or len(password) > 256 or not name or len(email) > 190:
        return page("Account error", '<section class="auth panel"><h2 class="error">Please use a name, valid email and password of at least 10 characters.</h2><a href="/register">Try again</a></section>')
    salt = secrets.token_bytes(16)
    user_id = uuid.uuid4().hex
    try:
        with db() as con:
            con.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                        (user_id, email, name, salt.hex(), hash_password(password, salt), int(time.time())))
    except sqlite3.IntegrityError:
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
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        projects = con.execute("SELECT * FROM projects WHERE user_id=? ORDER BY created_at DESC LIMIT 30", (user["id"],)).fetchall()
    items = []
    for p in projects:
        action = (f'<a href="/projects/{p["id"]}/download">Download MP4</a>' if p["status"] == "completed" and p["output_path"] and Path(p["output_path"]).is_file() else "")
        err = f'<p class="hint error">{html.escape((p["error"] or "")[:240])}</p>' if p["status"] == "failed" else ""
        items.append(f'<div class="project"><div class="row"><strong>{html.escape(p["title"])}</strong><span class="pill">{html.escape(p["status"])}</span></div><p class="hint">{time.strftime("%d %b %Y · %H:%M", time.localtime(p["created_at"]))} · {html.escape(p["video_format"])}</p>{action}{err}</div>')
    list_html = "".join(items) or '<p class="muted">Your saved videos will appear here.</p>'
    visual_notice = (f'<section class="panel"><h2 class="error">AI visuals are not connected</h2><p>{html.escape(AI_VISUALS_SETUP_MESSAGE)}</p></section>' if not ai_visuals_ready() else "")
    body = f"""<div class="row"><div><p class="hint">YOUR PRIVATE WORKSPACE</p><h1>Create your next story.</h1><p class="muted">One simple workspace for scripts, voiceovers and finished videos.</p></div></div>
    {visual_notice}
    <form class="panel" method="post" action="/projects" enctype="multipart/form-data">
    <input type="hidden" name="csrf" value="{user["csrf"]}">
    <h2>New video</h2><label>Script / prompt</label><textarea name="script" required maxlength="6000" placeholder="Paste your documentary, history, facts, mystery or sleeping-story script..."></textarea>
    <div class="grid"><div><label>Voiceover (optional)</label><input type="file" name="voiceover" accept=".mp3,.wav,.m4a,.ogg,.flac,audio/*"><p class="hint">Upload your own narration. Without a file, the built-in voice is used.</p></div>
    <div><label>Video style</label><select name="style">{''.join(f'<option value="{s}">{s.replace("-", " ").title()}</option>' for s in STYLES)}</select>
    <label>Format</label><select name="video_format"><option>16:9</option><option>9:16</option></select></div></div>
    <div class="checks"><label><input type="checkbox" name="captions" checked> Captions</label><label><input type="checkbox" name="music" checked> Background music</label></div>
    <button class="btn" type="submit">Generate video</button></form>
    <section class="panel"><div class="row"><h2>My videos</h2><span class="pill">{len(projects)} projects</span></div><p class="hint">Video files and project history are automatically deleted after 48 hours. Your account is kept.</p>{list_html}</section>"""
    return page("Studio", body, user)


def render_project(project_id: str, user_id: str, script: str, style: str, video_format: str,
                   captions: bool, music: bool, voice_path: Optional[str]):
    try:
        if not ai_visuals_ready():
            raise RuntimeError(AI_VISUALS_SETUP_MESSAGE)
        from app.pipeline import generate_video
        out = DATA / "users" / user_id / project_id
        out.mkdir(parents=True, exist_ok=True)
        with db() as con:
            con.execute("UPDATE projects SET status='rendering' WHERE id=? AND user_id=?", (project_id, user_id))
        def progress(message: str, current: int = 0, total: int = 0):
            return None
        project_dir = generate_video(
            script_input=script, output_dir=str(out), project_name=project_id,
            voice="Male 1 (American)", user_voiceover=voice_path, lang="en",
            style=style, fmt=video_format, captions=captions, music=music,
            use_ai=False, christian=False, progress_callback=progress,
        )
        final = Path(project_dir) / "final.mp4"
        if not final.is_file():
            raise RuntimeError("Render finished but final.mp4 was not created.")
        with db() as con:
            con.execute("UPDATE projects SET status='completed',output_path=?,error=NULL WHERE id=? AND user_id=?",
                        (str(final), project_id, user_id))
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
    if not script or len(script) > 6000 or style not in STYLES or video_format not in FORMATS:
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
                      bool(captions), bool(music), voice_path), daemon=True).start()
    return RedirectResponse("/studio", status_code=303)


@app.get("/projects/{project_id}/download")
def download_project(project_id: str, request: Request):
    user = require_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    with db() as con:
        row = con.execute("SELECT title,output_path,status FROM projects WHERE id=? AND user_id=?",
                          (project_id, user["id"])).fetchone()
    if not row or row["status"] != "completed" or not row["output_path"] or not Path(row["output_path"]).is_file():
        return HTMLResponse("Video is not ready.", status_code=404)
    return FileResponse(row["output_path"], media_type="video/mp4", filename="DreamVideo-" + project_id[:8] + ".mp4")
