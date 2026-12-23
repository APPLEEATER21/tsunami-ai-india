"""Fetch real earthquake data from USGS for the Indian Ocean / India region."""

import json
import time
import urllib.request
import urllib.parse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import REGION, USGS_API, HISTORICAL_TSUNAMIS

OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def fetch_year(year, min_mag=4.5):
    params = {
        "format": "geojson",
        "starttime": f"{year}-01-01",
        "endtime": f"{year}-12-31",
        "minlatitude": REGION["min_lat"],
        "maxlatitude": REGION["max_lat"],
        "minlongitude": REGION["min_lon"],
        "maxlongitude": REGION["max_lon"],
        "minmagnitude": min_mag,
        "limit": 20000,
        "orderby": "time",
    }
    url = USGS_API + "?" + urllib.parse.urlencode(params)
    if not url.startswith("https://"):
        raise ValueError("only https sources are allowed")
    with urllib.request.urlopen(url, timeout=120) as r:  # nosec B310 - https validated
        data = json.loads(r.read().decode())
    return data.get("features", [])


def parse_feature(f):
    p = f["properties"]
    c = f["geometry"]["coordinates"]  # lon, lat, depth
    return {
        "id": f["id"],
        "time_ms": p.get("time"),
        "mag": p.get("mag"),
        "place": p.get("place"),
        "depth_km": c[2] if len(c) > 2 else None,
        "lat": c[1],
        "lon": c[0],
        "magType": p.get("magType"),
        "tsunami_flag_usgs": p.get("tsunami", 0),
        "felt": p.get("felt"),
        "cdi": p.get("cdi"),
        "mmi": p.get("mmi"),
        "alert": p.get("alert"),
        "status": p.get("status"),
        "type": p.get("type"),
    }


def haversine(lat1, lon1, lat2, lon2):
    import math
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(a))


def nearest_coast_km(lat, lon, coast):
    return min(haversine(lat, lon, c[0], c[1]) for c in coast)


def label_tsunami(row, coast):
    """Heuristic + known events labeling."""
    # known events proximity
    for ev in HISTORICAL_TSUNAMIS:
        d = haversine(row["lat"], row["lon"], ev["lat"], ev["lon"])
        if d < 120 and abs(row["mag"] - ev["mag"]) < 0.6:
            return 1
    mag = row["mag"] or 0
    depth = row["depth_km"] if row["depth_km"] is not None else 999
    if mag < 6.5:
        return 0
    if depth > 70:
        return 0
    # offshore check: distance to coast between 0 and 200km (epicenter not too far inland)
    dcoast = nearest_coast_km(row["lat"], row["lon"], coast)
    if dcoast > 300:
        return 0
    # shallow offshore / near-coast
    # if very far inland (depth small but location inland) skip: approximate land check
    return 1


def in_india_bbox(lat, lon):
    from config import INDIA_BBOX
    b = INDIA_BBOX
    return (b["min_lat"] <= lat <= b["max_lat"]) and (b["min_lon"] <= lon <= b["max_lon"])


def main():
    from config import INDIA_COAST
    all_rows = []
    for y in range(2000, 2025):
        print("Fetching", y, flush=True)
        try:
            feats = fetch_year(y)
        except Exception as e:
            print("  error", y, e, flush=True)
            time.sleep(2)
            continue
        for f in feats:
            r = parse_feature(f)
            if r["mag"] is None or r["depth_km"] is None:
                continue
            r["coast_km"] = nearest_coast_km(r["lat"], r["lon"], INDIA_COAST)
            r["in_india"] = int(in_india_bbox(r["lat"], r["lon"]))
            r["tsunami_label"] = label_tsunami(r, INDIA_COAST)
            all_rows.append(r)
        time.sleep(0.5)
    import pandas as pd
    df = pd.DataFrame(all_rows)
    out = os.path.join(OUT_DIR, "earthquakes_india.csv")
    df.to_csv(out, index=False)
    print("Saved", len(df), "rows to", out)
    print("Tsunami positives:", int(df["tsunami_label"].sum()))


if __name__ == "__main__":
    main()
