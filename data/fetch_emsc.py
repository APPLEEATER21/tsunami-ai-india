"""Fetch historical EMSC earthquakes for the Indian Ocean region."""

import os
import sys
import json
import time
import urllib.request
import urllib.parse
import pandas as pd
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import REGION

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMSC = "https://www.seismicportal.eu/fdsnws/event/1/query"


def fetch_year(year, min_mag=4.5):
    params = {
        "format": "json",
        "starttime": f"{year}-01-01", "endtime": f"{year}-12-31",
        "minlatitude": REGION["min_lat"], "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"], "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag, "limit": 20000, "orderby": "time",
    }
    url = EMSC + "?" + urllib.parse.urlencode(params)
    if not url.startswith("https://"):
        raise ValueError("insecure URL")
    with urllib.request.urlopen(url, timeout=120) as r:  # nosec B310
        return json.loads(r.read().decode()).get("features", [])


def main():
    rows = []
    for y in range(2000, 2025):
        print("EMSC", y, flush=True)
        try:
            feats = fetch_year(y)
        except Exception as e:
            print("  error", e, flush=True)
            time.sleep(2)
            continue
        for f in feats:
            p = f.get("properties", {})
            c = f.get("geometry", {}).get("coordinates", [None, None, None])
            if p.get("mag") is None or c[1] is None:
                continue
            try:
                ts = datetime.fromisoformat(p["time"].replace("Z", "+00:00")).timestamp() * 1000
            except Exception:
                ts = None
            rows.append({
                "id": "emsc-" + str(p.get("unid") or f.get("id")),
                "time_ms": ts, "mag": p.get("mag"), "place": p.get("flynn_region"),
                "depth_km": c[2] if len(c) > 2 else None, "lat": c[1], "lon": c[0],
                "magType": p.get("magtype"), "tsunami_flag_usgs": 0,
                "felt": None, "cdi": None, "mmi": None, "alert": None,
                "status": "reviewed", "type": "earthquake",
            })
        time.sleep(0.3)
    df = pd.DataFrame(rows)
    out = os.path.join(BASE, "data", "emsc_india.csv")
    df.to_csv(out, index=False)
    print("saved", len(df), "to", out)


if __name__ == "__main__":
    main()
