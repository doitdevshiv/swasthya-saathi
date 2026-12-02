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

def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip().strip("'\"")


# Google OAuth settings
GOOGLE_CLIENT_ID = _env("GOOGLE_CLIENT_ID")

# Gemini API settings
GEMINI_API_KEY = _env("GEMINI_API_KEY")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-flash-lite-latest") or "gemini-flash-lite-latest"

# CARTO Map settings
CARTO_API_KEY = _env("CARTO_API_KEY")

# Anthropic Claude (alternative / fallback)
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY")
CLAUDE_MODEL = _env("CLAUDE_MODEL", "claude-sonnet-4-5") or "claude-sonnet-4-5"

# Groq / OpenAI-compatible fallback (works in all Render regions including EU)
GROQ_API_KEY = _env("GROQ_API_KEY")
GROQ_MODEL = _env("GROQ_MODEL", "llama-3.3-70b-versatile") or "llama-3.3-70b-versatile"
OPENAI_API_KEY = _env("OPENAI_API_KEY")
OPENAI_BASE_URL = (_env("OPENAI_BASE_URL", "https://api.openai.com/v1") or "https://api.openai.com/v1").rstrip("/")
OPENAI_MODEL = _env("OPENAI_MODEL", "gpt-4o-mini") or "gpt-4o-mini"

# ElevenLabs Neural Voice Pack settings
ELEVENLABS_API_KEY = _env("ELEVENLABS_API_KEY")
ELEVENLABS_DEFAULT_VOICE = _env("ELEVENLABS_DEFAULT_VOICE", "EXAVITQu4vr4xnSDxMaL") or "EXAVITQu4vr4xnSDxMaL"  # Sarah
ELEVENLABS_MODEL = _env("ELEVENLABS_MODEL", "eleven_multilingual_v2") or "eleven_multilingual_v2"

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