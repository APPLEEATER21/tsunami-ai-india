"""Shared utilities: geo helpers, land mask, feature engineering."""

import math
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import INDIA_COAST, RISK_ZONES, HISTORICAL_TSUNAMIS, REGION


def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def nearest_coast_km(lat, lon):
    return min(haversine(lat, lon, c[0], c[1]) for c in INDIA_COAST)


# Coarse land polygons (lat, lon) for the region
LAND_POLYGONS = [
    # Indian subcontinent
    [(37.5,68),(37.5,97.5),(28,97.5),(24,92),(21,87),(16,82),(13,80),(8,77.5),(6,76),(6,74),(10,74),(14,73),(18,72.5),(22,72),(24,68),(28,68),(37.5,68)],
    # Pakistan
    [(37.5,60),(37.5,72),(28,72),(25,68),(25,60),(37.5,60)],
    # China / Tibet
    [(37.5,72),(37.5,110),(27,110),(27,97),(24,92),(28,88),(30,78),(37.5,72)],
    # Myanmar / SE Asia
    [(28,92),(28,106),(10,106),(10,98),(14,92),(20,92),(28,92)],
    # Sumatra
    [(6,95.5),(5,95.0),(4,96.0),(3,97.5),(2,98.5),(1,99.5),(0,100.5),(-1,101.5),(-2,102.5),(-3,103.0),(-4,103.5),(-5,104.0),(-6,104.5),(-6,106),(-4,107),(-2,107.5),(0,107),(2,106.5),(4,106),(6,105.5),(6,95.5)],
    # Java
    [(-8.5,105),(-8.5,114),(-6,114),(-6,105),(-8.5,105)],
    # Sri Lanka
    [(5.5,79),(10,82),(10,79),(5.5,79)],
]


def point_in_polygon(lat, lon, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        yi, xi = poly[i]
        yj, xj = poly[j]
        if ((xi > lon) != (xj > lon)) and (lat < (yj - yi) * (lon - xi) / (xj - xi) + yi):
            inside = not inside
        j = i
    return inside


def is_land(lat, lon):
    for poly in LAND_POLYGONS:
        if point_in_polygon(lat, lon, poly):
            return True
    return False


def is_offshore(lat, lon):
    return not is_land(lat, lon)


def nearest_hist_tsunami_km(lat, lon):
    return min(haversine(lat, lon, ev["lat"], ev["lon"]) for ev in HISTORICAL_TSUNAMIS)


# Major subduction trenches relevant to Indian Ocean tsunamis
TRENCHES = {
    "sunda": [(6.0, 94.0), (3.0, 95.5), (0.0, 98.5), (-3.0, 101.5),
              (-6.0, 104.5), (-9.0, 108.0), (-11.0, 112.0)],
    "makran": [(25.5, 57.0), (25.0, 60.0), (24.0, 63.0), (23.0, 66.5)],
}


def _dist_point_segment_km(lat, lon, a, b):
    # approximate with local equirectangular projection
    import math
    R = 6371.0
    lat0 = math.radians((a[0] + b[0]) / 2)
    def xy(p):
        return (math.radians(p[1] - lon) * math.cos(lat0) * R,
                math.radians(p[0] - lat) * R)
    ax, ay = xy(a)
    bx, by = xy(b)
    px, py = 0.0, 0.0
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def distance_to_trench(lat, lon, trench):
    pts = TRENCHES[trench]
    return min(_dist_point_segment_km(lat, lon, pts[i], pts[i + 1])
               for i in range(len(pts) - 1))


def nearest_zone_km(lat, lon):
    return min(haversine(lat, lon, z["lat"], z["lon"]) for z in RISK_ZONES)


def tsunami_density_500km(lat, lon):
    return sum(1 for ev in HISTORICAL_TSUNAMIS if haversine(lat, lon, ev["lat"], ev["lon"]) <= 500)


def region_of(lat, lon):
    if lon < 72:
        return "Arabian Sea / Makran"
    if lon < 80 and lat < 15:
        return "Arabian Sea"
    if 80 <= lon < 92 and lat >= 5:
        return "Bay of Bengal"
    if lon >= 92:
        return "Andaman / Nicobar"
    if lat < 5:
        return "Southern Indian Ocean"
    return "Indian Mainland"


def risk_zone_for(lat, lon):
    best = None
    for z in RISK_ZONES:
        d = haversine(lat, lon, z["lat"], z["lon"])
        if d <= z["radius"]:
            if best is None or d < best[1]:
                best = (z["name"], d)
    return best[0] if best else "Open Ocean / None"


def enrich(df):
    df = df.copy()
    df["coast_km"] = df.apply(lambda r: nearest_coast_km(r["lat"], r["lon"]), axis=1)
    df["offshore"] = df.apply(lambda r: int(is_offshore(r["lat"], r["lon"])), axis=1)
    df["region"] = df.apply(lambda r: region_of(r["lat"], r["lon"]), axis=1)
    df["nearest_hist_tsunami_km"] = df.apply(lambda r: nearest_hist_tsunami_km(r["lat"], r["lon"]), axis=1)
    df["dist_sunda_km"] = df.apply(lambda r: distance_to_trench(r["lat"], r["lon"], "sunda"), axis=1)
    df["dist_makran_km"] = df.apply(lambda r: distance_to_trench(r["lat"], r["lon"], "makran"), axis=1)
    df["min_trench_km"] = df[["dist_sunda_km", "dist_makran_km"]].min(axis=1)
    df["nearest_zone_km"] = df.apply(lambda r: nearest_zone_km(r["lat"], r["lon"]), axis=1)
    df["tsunami_density_500km"] = df.apply(lambda r: tsunami_density_500km(r["lat"], r["lon"]), axis=1)
    # time features
    ts = pd.to_datetime(df["time_ms"], unit="ms", errors="coerce")
    df["month"] = ts.dt.month.fillna(1).astype(int)
    df["year"] = ts.dt.year.fillna(2000).astype(int)
    # energy
    df["log_energy"] = 1.5 * df["mag"] + 4.8  # ~log10 energy proxy
    df["depth_cat"] = pd.cut(df["depth_km"], bins=[-1, 30, 70, 300, 1000], labels=["shallow", "moderate", "intermediate", "deep"]).astype(str)
    df["shallow"] = (df["depth_km"] <= 70).astype(int)
    df["strong"] = (df["mag"] >= 6.5).astype(int)
    return df


def make_label(df):
    """Physically-motivated tsunami label."""
    def lab(r):
        # known events
        for ev in HISTORICAL_TSUNAMIS:
            d = haversine(r["lat"], r["lon"], ev["lat"], ev["lon"])
            if d < 150 and abs(r["mag"] - ev["mag"]) < 0.7:
                return 1
        if not is_offshore(r["lat"], r["lon"]):
            return 0
        if r["mag"] < 6.5:
            return 0
        if r["depth_km"] > 70:
            return 0
        return 1
    return df.apply(lab, axis=1).astype(int)


if __name__ == "__main__":
    pass
