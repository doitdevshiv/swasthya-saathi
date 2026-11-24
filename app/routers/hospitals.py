import re
import time
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, models as m, security as sec, services as svc
from ..db import get_db

router = APIRouter(prefix="/api/hospitals", tags=["hospitals"])
OVERPASS = "https://overpass-api.de/api/interpreter"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
UA = {"User-Agent": f"SwasthyaSaathi/1.0 ({config.CONTACT_EMAIL})"}

GROUP = {"govt_hospital": "hospital", "private_hospital": "hospital", "chc": "hospital", "phc": "clinic",
         "clinic": "clinic", "pharmacy": "pharmacy", "ambulance": "ambulance"}
_cache: dict = {}


def _cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    if len(_cache) > 500:
        _cache.clear()
    return val


def fetch_osm(lat: float, lng: float, radius_m: int) -> list:
    """Ask OpenStreetMap (Overpass) for mapped health facilities. Raises on network problems."""
    q = (f'[out:json][timeout:20];(nwr["amenity"~"^(hospital|clinic|doctors|pharmacy)$"](around:{radius_m},{lat},{lng});'
         f'nwr["healthcare"~"^(hospital|centre|clinic|doctor)$"](around:{radius_m},{lat},{lng}););out center 80;')
    r = httpx.post(OVERPASS, data={"data": q}, headers=UA, timeout=25)
    r.raise_for_status()
    out = []
    for el in r.json().get("elements", []):
        tags = el.get("tags", {})
        la = el.get("lat") or (el.get("center") or {}).get("lat")
        lo = el.get("lon") or (el.get("center") or {}).get("lon")
        if la is None or lo is None:
            continue
        amen = tags.get("amenity", "") or tags.get("healthcare", "")
        group = "pharmacy" if amen == "pharmacy" else ("hospital" if amen == "hospital" else "clinic")
        addr = ", ".join(x for x in [tags.get("addr:housename"), tags.get("addr:street"), tags.get("addr:suburb"),
                                     tags.get("addr:city") or tags.get("addr:village"), tags.get("addr:postcode")] if x)
        out.append({"source": "osm", "id": f"{el.get('type', 'n')}{el.get('id')}", "name": tags.get("name") or "",
                    "group": group, "kind": amen, "lat": la, "lng": lo, "address": addr,
                    "phone": tags.get("phone") or tags.get("contact:phone") or "", "open_24x7": tags.get("opening_hours") == "24/7",
                    "verified": False, "verified_on": None})
    return out


def db_row(h: m.Hospital) -> dict:
    return {"source": "verified" if h.verified else "listed", "id": f"h{h.id}", "name": h.name, "group": GROUP.get(h.kind, "clinic"),
            "kind": h.kind, "lat": h.lat, "lng": h.lng,
            "address": ", ".join(x for x in [h.address, h.village, h.district, h.state, h.pincode] if x),
            "phone": h.phone, "emergency_phone": h.emergency_phone, "services": h.services, "open_24x7": h.open_24x7,
            "verified": h.verified, "verified_on": h.verified_on.isoformat() if h.verified_on else None}


@router.get("/nearby")
def nearby(request: Request, lat: float = Query(ge=6, le=38), lng: float = Query(ge=68, le=98),
           radius_km: int = Query(10, ge=1, le=50), type: str = Query("all", pattern="^(all|hospital|clinic|pharmacy)$"),
           db: Session = Depends(get_db)):
    sec.limit("nearby", sec.client_ip(request), 60, 600)
    items = []
    for h in db.scalars(select(m.Hospital).where(m.Hospital.is_active.is_(True))):
        d = svc.haversine_km(lat, lng, h.lat, h.lng)
        if d <= radius_km:
            r = db_row(h)
            r["distance_km"] = round(d, 1)
            items.append(r)
    osm_error = False
    try:
        key = ("osm", round(lat, 2), round(lng, 2), radius_km)
        osm = _cached(key, 600, lambda: fetch_osm(lat, lng, radius_km * 1000))
        for r in osm:
            r = dict(r)
            r["distance_km"] = round(svc.haversine_km(lat, lng, r["lat"], r["lng"]), 1)
            if r["distance_km"] <= radius_km:
                items.append(r)
    except Exception:
        osm_error = True
    if type != "all":
        items = [i for i in items if i["group"] == type or i["group"] == "ambulance"]
    items.sort(key=lambda i: (i["distance_km"], 0 if i["verified"] else 1))
    return {"items": items[:60], "osm_error": osm_error}


@router.get("/search")
def search(request: Request, q: str = Query(min_length=3, max_length=100), db: Session = Depends(get_db)):
    """Turn a PIN code or village name into coordinates."""
    sec.limit("geocode", sec.client_ip(request), 20, 600)
    q = q.strip()
    if re.fullmatch(r"\d{6}", q):
        h = db.scalar(select(m.Hospital).where(m.Hospital.pincode == q, m.Hospital.is_active.is_(True)))
        if h:
            return {"lat": h.lat, "lng": h.lng, "label": q}
    params = {"format": "json", "limit": 1, "countrycodes": "in"}
    params["postalcode" if re.fullmatch(r"\d{6}", q) else "q"] = q

    def go():
        r = httpx.get(NOMINATIM, params=params, headers=UA, timeout=15)
        r.raise_for_status()
        return r.json()

    try:
        data = _cached(("geo", q.lower()), 86400, go)
    except Exception:
        raise HTTPException(502, "Could not look up that place right now. Try 'Use my location'.")
    if not data:
        raise HTTPException(404, "Place not found. Check the PIN code or village name.")
    return {"lat": float(data[0]["lat"]), "lng": float(data[0]["lon"]), "label": data[0].get("display_name", q)[:160]}
