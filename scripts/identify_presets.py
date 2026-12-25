"""Identify and store step-response predictors for every preset. Run after any physics or preset change."""
import glob, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import Scenario
from app.control.identify import DIR, identify, key_for
from app.presets import presets
keep = {"residual_heat_v1.json"} | {key_for(Scenario(**v["scenario"])) + ".json" for v in presets().values()}
for f in glob.glob(os.path.join(DIR, "*.json")):
    if os.path.basename(f) not in keep: os.remove(f); print("removed stale", os.path.basename(f))
for k, v in presets().items():
    t = time.time(); m = identify(Scenario(**v["scenario"])); print(k, m["key"], round(time.time() - t, 1), "s", flush=True)
