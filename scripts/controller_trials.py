"""Closed-loop comparison on one hidden simulator and identical disturbances: fixed, local PI, physics MPC, hybrid MPC."""
import json, os, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import Event, Scenario
from app.control.identify import identify
from app.control.trials import build_controller, metrics
from app.engine.run import run
from app.ml.generator import weather_with_truth
from app.presets import presets

def cases():
    P = presets()
    f = P["feni_42"]["scenario"]; n = P["npi_42"]["scenario"]
    return {
        "Monsoon front": (f, 24, [], (511, 0.75, 170)),
        "Wet ore, 32 to 40 % in 2 h": (f, 16, [Event(t_min=90, kind="ore", target="moisture", value=40, duration_min=120)], None),
        "Feed raised 12 %": (f, 16, [Event(t_min=60, kind="set", target="wet_tph", value=112)], None),
        "Power curtailed to 22 MW for 4 h": (f, 16, [Event(t_min=180, kind="power_cap", value=22, duration_min=240)], None),
        "Monsoon front, NPI": (n, 24, [], (733, 0.8, 120)),
    }

if __name__ == "__main__":
    out = {}
    for nm, (raw, hrs, ev, wx) in cases().items():
        out[nm] = {}
        for pol in ("fixed", "local_pid", "mpc_physics", "mpc_hybrid"):
            sc = Scenario(**raw); sc.sim.hours = hrs; sc.sim.dt_s = 60; sc.events = ev; sc.sim.seed = 11
            w = weather_with_truth(wx[0], hrs + 8, wx[1], wx[2])[1] if wx else None
            c = build_controller(sc, pol, campaign_day=wx[2] if wx else 60)
            r = run(sc, controller=c, weather=w); m = metrics(r, sc); out[nm][pol] = m
            print(f"{nm[:34]:34s} {pol:12s}", {k: (round(m[k], 2) if isinstance(m[k], float) else m[k]) for k in ("calcine_T_out_h","calcine_T_iae","slag_T_iae","bin_t_out_h","bin_t_iae","ni_made_t","kwh_t_calcine","fuel_gj","tv_kiln","tv_ef","bin_end","moves","holds","abstain","solve_ms_max","hybrid_active")}, flush=True)
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "data", "synthetic", "controller_trials.json"), "w"), indent=1)
