import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import ai, config, models  # noqa: F401  (models must be imported so the tables are known)
from . import security as sec
from .db import Base, engine, get_db
from .routers import admin, auth, chat, consult, content, doctors, hospitals

logger = logging.getLogger("swasthya_saathi")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Log database target without leaking credentials
    db_target = config.DATABASE_URL.split("@")[-1] if "@" in config.DATABASE_URL else config.DATABASE_URL[:20]
    logger.info("Initializing database schema on target: %s", db_target)
    Base.metadata.create_all(engine)
    logger.info("Database ready.")
    yield


# API docs are switched off so the admin API is not advertised.
app = FastAPI(title="Swasthya Saathi", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

CSP = (
    "default-src 'self'; "
    "img-src 'self' data: https://*.tile.openstreetmap.org https://*.basemaps.cartocdn.com https://server.arcgisonline.com https://unpkg.com https://*.googleusercontent.com; "
    "style-src 'self' 'unsafe-inline' https://unpkg.com https://accounts.google.com/gsi/style; "
    "script-src 'self' https://unpkg.com https://accounts.google.com/gsi/client; "
    "connect-src 'self' https://*.tile.openstreetmap.org https://*.basemaps.cartocdn.com https://server.arcgisonline.com https://accounts.google.com/gsi/; "
    "frame-src 'self' https://accounts.google.com/gsi/; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


@app.middleware("http")
async def guard(request: Request, call_next):
    # Browsers cannot add this header from another site, which blocks cross-site form posts.
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api") \
            and request.headers.get("x-requested-with") != "fetch":
        return JSONResponse({"detail": "Bad request"}, status_code=403)
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Permissions-Policy"] = "geolocation=(self), microphone=(self), camera=()"
    if request.url.path.startswith("/api"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


for r in (auth.router, chat.router, hospitals.router, doctors.router, consult.router, content.router, admin.router):
    app.include_router(r)


@app.get("/api/db-status")
def db_status_check(probe_ai: bool = False, db: Session = Depends(get_db)):
    import os
    is_sqlite = config.DATABASE_URL.startswith("sqlite")
    target = "sqlite (local file)" if is_sqlite else (config.DATABASE_URL.split("@")[-1] if "@" in config.DATABASE_URL else "postgresql")
    user_count = db.scalar(select(func.count(models.User.id)))
    admin_count = db.scalar(select(func.count(models.User.id)).where(models.User.role == "admin"))
    relevant_env_keys = [k for k in os.environ.keys() if any(w in k.upper() for w in ["DATA", "URL", "DB", "POSTGRES", "SUPA", "PROXY", "COOKIE", "SMTP", "RESEND", "BREVO", "GOOGLE", "ELEVEN", "GEMINI", "ANTHROPIC", "GROQ", "OPENAI"])]
    smtp_ok = bool(config.SMTP_USER and config.SMTP_PASSWORD)
    ai_info = {
        "available": ai.available(),
        "gemini_configured": bool(config.GEMINI_API_KEY),
        "gemini_model": config.GEMINI_MODEL,
        "groq_configured": bool(config.GROQ_API_KEY),
        "openai_configured": bool(config.OPENAI_API_KEY),
        "anthropic_configured": bool(config.ANTHROPIC_API_KEY),
        "last_error": ai.last_error(),
    }
    if probe_ai and ai.available():
        try:
            ai.ask("Reply with OK.", [{"role": "user", "content": "OK"}], 20)
            ai_info["probe"] = "ok"
        except Exception as e:
            ai_info["probe"] = f"failed: {getattr(e, 'reason', type(e).__name__)} - {str(e)[:200]}"
    return {
        "status": "online",
        "database_type": "sqlite" if is_sqlite else "postgresql",
        "database_target": target,
        "users_in_database": user_count,
        "admins_in_database": admin_count,
        "ai": ai_info,
        "voice": {
            "elevenlabs_configured": bool(config.ELEVENLABS_API_KEY),
            "model": config.ELEVENLABS_MODEL,
            "default_voice": config.ELEVENLABS_DEFAULT_VOICE
        },
        "smtp": {
            "is_configured": smtp_ok,
            "host": config.SMTP_HOST,
            "port": config.SMTP_PORT,
            "user": (config.SMTP_USER[:2] + "***@" + config.SMTP_USER.split("@")[1]) if "@" in config.SMTP_USER else (config.SMTP_USER or "Not configured"),
            "has_brevo": bool(config.BREVO_API_KEY),
            "has_resend_fallback": bool(config.RESEND_API_KEY)
        },
        "has_DATABASE_URL_env": bool(os.getenv("DATABASE_URL") or os.getenv("database_url")),
        "detected_env_keys": relevant_env_keys,
    }


app.mount("/static", StaticFiles(directory=config.BASE / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(config.BASE / "static" / "index.html")


# The admin screen files live outside /static and honour the optional IP allow-list.
ADMIN_FILES = {"": "index.html", "app.js": "admin.js"}


@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
def admin_page(request: Request):
    if not sec.admin_ip_ok(request):
        raise HTTPException(404, "Not found")
    return FileResponse(config.BASE / "admin_ui" / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/admin/app.js", include_in_schema=False)
@app.get("/admin/admin.js", include_in_schema=False)
def admin_js(request: Request):
    if not sec.admin_ip_ok(request):
        raise HTTPException(404, "Not found")
    return FileResponse(config.BASE / "admin_ui" / "admin.js", headers={"Cache-Control": "no-store"})


@app.get("/admin/admin.css", include_in_schema=False)
def admin_css(request: Request):
    if not sec.admin_ip_ok(request):
        raise HTTPException(404, "Not found")
    return FileResponse(config.BASE / "admin_ui" / "admin.css", headers={"Cache-Control": "no-store"})
