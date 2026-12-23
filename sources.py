"""Multi-source real-time ingestion: USGS, EMSC, GDACS, NOAA tsunami.gov."""

import os
import sys
import json
import time
import math
import urllib.request
import urllib.parse
import defusedxml.ElementTree as ET
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import REGION, USGS_API
from utils import is_offshore, nearest_coast_km

UA = {"User-Agent": "TsunamiAI-India/2.0 (research; contact: local)"}
STATUS = {}


def _get(url, timeout=30):
    if not url.startswith("https://"):
        raise ValueError("only https sources are allowed")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310 - https validated
        return r.read()


def _in_region(lat, lon, pad=0.0):
    return (REGION["min_lat"] - pad <= lat <= REGION["max_lat"] + pad and
            REGION["min_lon"] - pad <= lon <= REGION["max_lon"] + pad)


def _iso_to_ms(s):
    if not s:
        return None
    try:
        s = s.replace("Z", "+00:00")
        return int(datetime.fromisoformat(s).timestamp() * 1000)
    except Exception:  # nosec B110 - unparseable optional timestamp
        return None


def _rss_time(s):
    if not s:
        return None
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            return int(datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp() * 1000)
        except Exception:  # nosec B110 - try next timestamp format
            pass
    return None


def fetch_usgs(days=30, min_mag=4.0):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    params = {
        "format": "geojson",
        "starttime": start.strftime("%Y-%m-%d"),
        "endtime": end.strftime("%Y-%m-%d"),
        "minlatitude": REGION["min_lat"], "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"], "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag, "limit": 200, "orderby": "time",
    }
    data = json.loads(_get(USGS_API + "?" + urllib.parse.urlencode(params)).decode())
    out = []
    for f in data.get("features", []):
        p = f["properties"]; c = f["geometry"]["coordinates"]
        out.append({
            "id": "usgs-" + f["id"], "source": "USGS", "time_ms": p.get("time"),
            "mag": p.get("mag"), "depth_km": c[2] if len(c) > 2 else None,
            "lat": c[1], "lon": c[0], "place": p.get("place"),
            "url": p.get("url"), "alert_level": p.get("alert") or "green",
            "tsunami_flag": int(p.get("tsunami", 0) or 0),
        })
    return out


def fetch_emsc(days=30, min_mag=4.0):
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    params = {
        "format": "json", "starttime": start.strftime("%Y-%m-%d"),
        "endtime": end.strftime("%Y-%m-%d"),
        "minlatitude": REGION["min_lat"], "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"], "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag, "limit": 200, "orderby": "time",
    }
    data = json.loads(_get("https://www.seismicportal.eu/fdsnws/event/1/query?" +
                           urllib.parse.urlencode(params)).decode())
    out = []
    for f in data.get("features", []):
        p = f.get("properties", {}); c = f.get("geometry", {}).get("coordinates", [None, None, None])
        mag = p.get("mag")
        if mag is None or c[0] is None:
            continue
        out.append({
            "id": "emsc-" + str(p.get("unid") or f.get("id")), "source": "EMSC",
            "time_ms": _iso_to_ms(p.get("time")), "mag": mag,
            # EMSC reports depth as negative below sea level; the model expects
            # the positive-down convention used by USGS and the training set.
            "depth_km": abs(c[2]) if c[2] is not None else None, "lat": c[1], "lon": c[0],
            "place": p.get("flynn_region"), "url": None,
            "alert_level": "green", "tsunami_flag": 0,
        })
    return out


def fetch_gdacs():
    root = ET.fromstring(_get("https://www.gdacs.org/xml/rss.xml", timeout=45))
    ns = {"gdacs": "http://www.gdacs.org", "georss": "http://www.georss.org/georss",
          "dc": "http://purl.org/dc/elements/1.1/"}
    out = []
    for it in root.findall(".//item"):
        etype = (it.findtext("gdacs:eventtype", default="", namespaces=ns) or "").upper()
        if etype not in ("EQ", "TS"):
            continue
        point = (it.findtext("georss:point", default="", namespaces=ns) or "").split()
        if len(point) < 2:
            continue
        lat, lon = float(point[0]), float(point[1])
        if not _in_region(lat, lon):
            continue
        sev = it.findtext("gdacs:severity", default="", namespaces=ns) or ""
        mag = None
        try:
            if "Magnitude" in sev:
                mag = float(sev.split("Magnitude")[1].split("M")[0].strip().split(",")[0])
        except Exception:  # nosec B110 - severity string is optional
            pass
        alert = (it.findtext("gdacs:alertlevel", default="Green", namespaces=ns) or "Green").lower()
        out.append({
            "id": "gdacs-" + (it.findtext("guid", default="") or str(time.time())),
            "source": "GDACS", "time_ms": _rss_time(it.findtext("pubDate", default="")),
            "mag": mag, "depth_km": None, "lat": lat, "lon": lon,
            "place": it.findtext("title", default=""), "url": it.findtext("link", default=""),
            "alert_level": alert, "tsunami_flag": 1 if etype == "TS" else 0,
        })
    return out


def fetch_noaa_tsunami():
    root = ET.fromstring(_get("https://www.tsunami.gov/events/xml/PAAQAtom.xml"))
    ns = {"a": "http://www.w3.org/2005/Atom", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}
    out = []
    for e in root.findall("a:entry", ns):
        try:
            lat = float(e.findtext("geo:lat", default="0", namespaces=ns))
            lon = float(e.findtext("geo:long", default="0", namespaces=ns))
        except Exception:  # nosec B112 - skip malformed feed entry
            continue
        if not _in_region(lat, lon, pad=2):
            continue
        title = e.findtext("a:title", default="", namespaces=ns)
        summary = e.findtext("a:summary", default="", namespaces=ns)
        category = "information"
        low = (summary + " " + title).lower()
        if "warning" in low:
            category = "warning"
        elif "advisory" in low:
            category = "advisory"
        elif "watch" in low:
            category = "watch"
        out.append({
            "id": "noaa-" + (e.findtext("a:id", default="") or str(time.time())),
            "source": "NOAA tsunami.gov",
            "time_ms": _iso_to_ms(e.findtext("a:updated", default="")),
            "mag": None, "depth_km": None, "lat": lat, "lon": lon,
            "place": title, "url": None, "alert_level": category,
            "tsunami_flag": 1 if category in ("warning", "advisory", "watch") else 0,
        })
    return out


def _dedup(events):
    """Deduplicate across sources by time (1h) + location (0.7 deg) + magnitude (0.6)."""
    events = sorted(events, key=lambda e: e.get("time_ms") or 0, reverse=True)
    kept = []
    for e in events:
        if e.get("mag") is None or e.get("lat") is None or e.get("lon") is None:
            kept.append(e)
            continue
        dup = False
        for k in kept:
            if k.get("mag") is None:
                continue
            dt = abs((e.get("time_ms") or 0) - (k.get("time_ms") or 0)) / 1000.0
            dist = math.hypot(e["lat"] - k["lat"], e["lon"] - k["lon"])
            if dt < 3600 and dist < 0.7 and abs(e["mag"] - k["mag"]) < 0.6:
                dup = True
                # prefer higher-priority source
                priority = {"USGS": 4, "EMSC": 3, "GDACS": 2, "NOAA tsunami.gov": 1}
                if priority.get(e["source"], 0) > priority.get(k["source"], 0):
                    k.update(e)
                break
        if not dup:
            kept.append(e)
    return kept


_CACHE = {"at": 0, "events": [], "errors": {}}


def fetch_all(force=False):
    now = time.time()
    if not force and _CACHE["events"] and now - _CACHE["at"] < 120:
        return _CACHE["events"], _CACHE["errors"]
    all_events = []
    errors = {}
    for name, fn in [("USGS", fetch_usgs), ("EMSC", fetch_emsc),
                     ("GDACS", fetch_gdacs), ("NOAA tsunami.gov", fetch_noaa_tsunami)]:
        t0 = time.time()
        try:
            evs = fn()
            STATUS[name] = {"ok": True, "count": len(evs), "latency_ms": int((time.time()-t0)*1000),
                            "checked_at": datetime.now(timezone.utc).isoformat()}
            all_events.extend(evs)
        except Exception as e:
            STATUS[name] = {"ok": False, "error": str(e), "latency_ms": int((time.time()-t0)*1000),
                            "checked_at": datetime.now(timezone.utc).isoformat()}
            errors[name] = str(e)
    merged = _dedup(all_events)
    # annotate geography
    for e in merged:
        try:
            e["offshore"] = bool(is_offshore(e["lat"], e["lon"]))
            e["coast_km"] = round(nearest_coast_km(e["lat"], e["lon"]), 1)
        except Exception:
            e["offshore"] = None; e["coast_km"] = None
    _CACHE.update(at=now, events=merged, errors=errors)
    return merged, errors


def cached():
    """Return the current source snapshot without any network access."""
    return _CACHE["events"], _CACHE["errors"], bool(_CACHE["events"])


def cache_age():
    return round(time.time() - _CACHE["at"], 1) if _CACHE["at"] else None


def status():
    return STATUS


if __name__ == "__main__":
    evs, err = fetch_all()
    print("merged", len(evs), "errors", err)
    from collections import Counter
    print(Counter(e["source"] for e in evs))
    for e in evs[:10]:
        print(e["source"], e["mag"], e["place"], e["alert_level"], e["offshore"])
