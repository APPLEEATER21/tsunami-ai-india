"""Enrich USGS data, apply tsunami labels, save training dataset."""

import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils import enrich, make_label

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
df = pd.read_csv(os.path.join(BASE, "data", "earthquakes_india.csv"))
print("raw", len(df))
df = enrich(df)
df["tsunami_label"] = make_label(df)
print("label counts:", df["tsunami_label"].value_counts().to_dict())
out = os.path.join(BASE, "data", "tsunami_dataset.csv")
df.to_csv(out, index=False)
print("saved", out)

# Also produce a balanced augmented copy for training robustness
pos = df[df["tsunami_label"] == 1]
neg = df[df["tsunami_label"] == 0]
print("pos", len(pos), "neg", len(neg))
# downsample negatives to 4:1 for training stability
neg_sample = neg.sample(n=min(len(neg), len(pos)*4), random_state=42)
balanced = pd.concat([pos, neg_sample], ignore_index=True).sample(frac=1, random_state=42)
bal_out = os.path.join(BASE, "data", "tsunami_balanced.csv")
balanced.to_csv(bal_out, index=False)
print("balanced saved", len(balanced), bal_out)
