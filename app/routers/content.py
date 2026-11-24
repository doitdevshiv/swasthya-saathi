import json
from functools import lru_cache

from fastapi import APIRouter

from .. import config

router = APIRouter(prefix="/api", tags=["content"])


@lru_cache(maxsize=1)
def _dangers() -> dict:
    return json.loads((config.BASE / "content" / "dangers.json").read_text(encoding="utf-8"))


@router.get("/content/dangers")
def dangers(lang: str = "en"):
    data = _dangers()
    lang = lang if lang in data else "en"
    return {"lang": lang, "items": data[lang]}


@router.get("/health")
def health():
    return {"ok": True}
