import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(BASE / ".env")
    load_dotenv(BASE.parent / ".env")
except Exception:
    pass


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes")


_raw_db_url = (os.getenv("DATABASE_URL") or os.getenv("database_url") or "").strip().strip("'\"")
if not _raw_db_url:
    _raw_db_url = f"sqlite:///{BASE / 'data' / 'app.db'}"

if _raw_db_url.startswith("postgresql://"):
    DATABASE_URL = _raw_db_url.replace("postgresql://", "postgresql+psycopg://", 1)
elif _raw_db_url.startswith("postgres://"):
    DATABASE_URL = _raw_db_url.replace("postgres://", "postgresql+psycopg://", 1)
else:
    DATABASE_URL = _raw_db_url

# Google OAuth settings
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")

# Gemini API settings
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")

# CARTO Map settings
CARTO_API_KEY = os.getenv("CARTO_API_KEY", "")

# Anthropic Claude (alternative / fallback)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

# ElevenLabs Neural Voice Pack settings
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_DEFAULT_VOICE = os.getenv("ELEVENLABS_DEFAULT_VOICE", "EXAVITQu4vr4xnSDxMaL")  # Sarah
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")

COOKIE_SECURE = _flag("COOKIE_SECURE")
TRUST_PROXY = _flag("TRUST_PROXY")
ADMIN_IP_ALLOWLIST = [
    item.strip()
    for item in os.getenv("ADMIN_IP_ALLOWLIST", "").split(",")
    if item.strip()
]

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BASE / "data" / "uploads")))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "5"))
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "72"))
ADMIN_SESSION_HOURS = int(os.getenv("ADMIN_SESSION_HOURS", "4"))
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "admin@example.org")
MASTER_ADMIN_EMAIL = os.getenv("MASTER_ADMIN_EMAIL", "shivxmu@gmail.com")

# Email / SMTP settings for password resets & alerts
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "admin@example.org"))
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "Swasthya Saathi Security")
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")

LANGS = ("en", "hi", "mr")