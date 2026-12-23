"""Generate synthetic tsunami / non-tsunami seismic events to augment sparse real labels."""

import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import is_land, haversine, nearest_coast_km, region_of, INDIA_COAST
from config import REGION

rng = np.random.default_rng(42)
N = 6000
rows = []

# Sea sampling helper: random lat/lon in region, keep if offshore
def random_sea_point():
    while True:
        lat = rng.uniform(REGION["min_lat"], REGION["max_lat"])
        lon = rng.uniform(REGION["min_lon"], REGION["max_lon"])
        if not is_land(lat, lon):
            return lat, lon

def random_land_point():
    while True:
        lat = rng.uniform(REGION["min_lat"], REGION["max_lat"])
        lon = rng.uniform(REGION["min_lon"], REGION["max_lon"])
        if is_land(lat, lon):
            return lat, lon

# Positives: offshore shallow strong
n_pos = 1200
for _ in range(n_pos):
    lat, lon = random_sea_point()
    mag = rng.uniform(6.5, 9.2)
    # depth distribution: shallow
    depth = float(np.clip(rng.exponential(25) + 5, 5, 70))
    if rng.random() < 0.1:
        depth = rng.uniform(5, 30)
    month = int(rng.integers(1, 13))
    year = int(rng.integers(2000, 2025))
    # time_ms approx
    time_ms = pd.Timestamp(year=year, month=month, day=int(rng.integers(1, 28))).value // 10**6
    rows.append(dict(time_ms=time_ms, mag=round(mag, 2), depth_km=round(depth, 1), lat=round(lat, 4),
                     lon=round(lon, 4), magType="Mw", tsunami_flag_usgs=0, place="synthetic",
                     felt=None, cdi=None, mmi=None, alert=None, status="reviewed", type="earthquake",
                     tsunami_label=1))

# Negatives: various
n_neg = 4800
for _ in range(n_neg):
    kind = rng.random()
    if kind < 0.35:
        # inland earthquakes (any mag/depth)
        lat, lon = random_land_point()
        mag = rng.uniform(4.0, 8.5)
        depth = rng.uniform(5, 300)
    elif kind < 0.6:
        # offshore but too small
        lat, lon = random_sea_point()
        mag = rng.uniform(4.0, 6.4)
        depth = rng.uniform(5, 200)
    elif kind < 0.78:
        # offshore but too deep
        lat, lon = random_sea_point()
        mag = rng.uniform(6.5, 8.5)
        depth = rng.uniform(71, 300)
    else:
        # offshore moderate
        lat, lon = random_sea_point()
        mag = rng.uniform(5.0, 7.0)
        depth = rng.uniform(30, 150)
    month = int(rng.integers(1, 13))
    year = int(rng.integers(2000, 2025))
    time_ms = pd.Timestamp(year=year, month=month, day=int(rng.integers(1, 28))).value // 10**6
    rows.append(dict(time_ms=time_ms, mag=round(mag, 2), depth_km=round(depth, 1), lat=round(lat, 4),
                     lon=round(lon, 4), magType="Mw", tsunami_flag_usgs=0, place="synthetic",
                     felt=None, cdi=None, mmi=None, alert=None, status="reviewed", type="earthquake",
                     tsunami_label=0))

syn = pd.DataFrame(rows)
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "synthetic.csv")
syn.to_csv(out, index=False)
print("synthetic saved", len(syn), syn["tsunami_label"].value_counts().to_dict())
