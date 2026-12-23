"""Clear the durable DB model artifact and fall back to models/tsunami_model.pkl.

Use this after shipping a newly trained offline model so the file wins again.

Usage:
  python scripts/reset_model.py
"""

import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import db

db.init()
db.clear_model_artifact()
print("Durable model artifact cleared. The app will load models/tsunami_model.pkl.")
