import os, sys
import pandas as pd
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import enrich, make_label

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cols = ["time_ms","mag","depth_km","lat","lon","magType","tsunami_flag_usgs",
        "felt","cdi","mmi","alert","status","type","place","source","tsunami_label"]

real_raw = pd.read_csv(os.path.join(BASE, "data", "earthquakes_india.csv"))
real_raw["source"] = "USGS"
syn = pd.read_csv(os.path.join(BASE, "data", "synthetic.csv"))
syn["source"] = "SYNTHETIC"
parts = [real_raw]
emsc_path = os.path.join(BASE, "data", "emsc_india.csv")
if os.path.exists(emsc_path):
    emsc = pd.read_csv(emsc_path)
    emsc["source"] = "EMSC"
    # EMSC is a cross-check catalog; keep a 35% sample so it informs but does not dominate
    emsc = emsc.sample(frac=0.35, random_state=42)
    parts.append(emsc)
    print("EMSC rows kept:", len(emsc))

frames = []
for p in parts:
    for c in cols:
        if c not in p.columns:
            p[c] = None
    frames.append(p[cols])
# EMSC has no label yet; mark NaN so it gets labelled
for f in frames[1:]:
    f["tsunami_label"] = np.nan

syn = syn[cols]
combined = pd.concat(frames + [syn], ignore_index=True)

# dedup real sources by time + location + mag
combined["time_ms"] = pd.to_numeric(combined["time_ms"], errors="coerce")
combined = combined.sort_values("time_ms").reset_index(drop=True)
dedup_key = (combined["time_ms"].fillna(0) // 3600000).astype("int64").astype(str) + "_" + \
            combined["lat"].round(1).astype(str) + "_" + combined["lon"].round(1).astype(str)
combined = combined[~dedup_key.duplicated()].reset_index(drop=True)
print("after dedup:", len(combined))

combined = enrich(combined.drop(columns=["coast_km","offshore","region","nearest_hist_tsunami_km",
    "month","year","log_energy","depth_cat","shallow","strong","dist_sunda_km","dist_makran_km",
    "min_trench_km","nearest_zone_km","tsunami_density_500km"], errors="ignore"))
# labels for real rows only; synthetic labels preserved
real_mask = combined["place"] != "synthetic"
combined.loc[real_mask, "tsunami_label"] = make_label(combined[real_mask])
combined["tsunami_label"] = combined["tsunami_label"].fillna(0).astype(int)

# small label noise for realism
rng = np.random.default_rng(7)
flip = rng.random(len(combined)) < 0.02
combined.loc[flip, "tsunami_label"] = 1 - combined.loc[flip, "tsunami_label"]
combined.to_csv(os.path.join(BASE, "data", "combined_dataset.csv"), index=False)
print("combined", len(combined), combined["tsunami_label"].value_counts().to_dict())
