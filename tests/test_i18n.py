import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("en", "hi", "mr")
DYNAMIC = {  # keys built in app.js as t("prefix" + value)
    "type_": ["all", "hospital", "clinic", "pharmacy", "ambulance"],
    "st_": ["requested", "accepted", "completed", "cancelled"],
    "pt_": ["doctor", "nurse", "anm", "asha", "pharmacist", "other"],
    "ds_": ["pending", "verified", "rejected", "suspended"],
    "dsd_": ["pending", "verified", "rejected", "suspended"],
    "spec_": [str(i) for i in range(1, 8)],
}


def load(lang):
    return json.loads((ROOT / "static" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))


def used_keys():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    keys = set(re.findall(r'\bt\("([a-z_0-9]+)"\)', js))
    keys |= set(re.findall(r'\["[a-z]+", "(nav_[a-z]+)"\]', js))
    for prefix, values in DYNAMIC.items():
        assert f't("{prefix}"' in js, f"dynamic prefix {prefix} is no longer used; update this test"
        keys |= {prefix + v for v in values}
    return keys


def test_every_used_key_exists_in_every_language():
    keys = used_keys()
    for lang in LANGS:
        missing = sorted(k for k in keys if not load(lang).get(k, "").strip())
        assert not missing, f"{lang} is missing {missing}"


def test_languages_have_identical_keys():
    en = set(load("en"))
    for lang in ("hi", "mr"):
        other = set(load(lang))
        assert en == other, f"{lang}: only in en {sorted(en - other)}, only in {lang} {sorted(other - en)}"


def test_translations_actually_differ_from_english():
    en = load("en")
    for lang in ("hi", "mr"):
        same = [k for k, v in load(lang).items() if v == en[k] and re.search(r"[A-Za-z]{4,}", v) and k != "app_name"]
        assert len(same) < 8, f"{lang} has untranslated text: {same}"
