"""Step-response identification from authorised SIMULATION tests, and the convolution predictor built from it."""
from __future__ import annotations
import hashlib
import json
import os
import numpy as np
from ..config import Event, Scenario, SimSpec
from ..engine.meta import CV, MV

CVS = list(CV); MVS = list(MV); DVS = ["moisture", "loss_mw"]
STEP = {"kiln_mw": 1.0, "ef_mw": 1.0, "carbon_tph": 0.3, "wet_tph": 4.0}
TS = 10.0            # min
NID = 48             # 8 h of step response
DIR = os.path.join(os.path.dirname(__file__), "..", "..", "config", "models")


def key_for(sc: Scenario) -> str:
    d = sc.model_dump(mode="json")
    k = {"plant": d["plant"], "materials": d["materials"], "operation": d["operation"]}
    return hashlib.sha256(json.dumps(k, sort_keys=True).encode()).hexdigest()[:16]


def identify(sc: Scenario, use_cache=True, progress=None) -> dict:
    key = key_for(sc); path = os.path.join(DIR, key + ".json")
    if use_cache and os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    from ..engine.run import run, warm_state
    base = Scenario(plant=sc.plant, materials=sc.materials, operation=sc.operation, sim=SimSpec(hours=NID * TS / 60, dt_s=60, out_min=10))
    def sim(ev, hidden=None):
        q = base.model_copy(deep=True); q.events = ev
        s = warm_state(base); s.events = ev; s.ev_i = 0
        if hidden:
            s.hid.update(hidden)
        return run(q, sim=s)["series"]
    y0 = sim([])
    o = sc.operation; cur = {"kiln_mw": o.kiln_mw, "ef_mw": o.ef_mw, "carbon_tph": o.carbon_tph, "wet_tph": o.wet_tph}
    def diff(a, b, d):
        out = {}
        for c in CVS:
            x = np.array([np.nan if v is None else v for v in a[c]]); z = np.array([np.nan if v is None else v for v in b[c]])
            v = np.nan_to_num((x - z) / d)
            # tap start/stop leaves short pulses in differences: 3-point median
            w = v.copy(); w[1:-1] = np.median(np.stack([v[:-2], v[1:-1], v[2:]]), 0)
            out[c] = np.round(w, 5).tolist()
        return out
    G, Gd = {}, {}
    for j, m in enumerate(MVS):
        up = sim([Event(t_min=0, kind="set", target=m, value=cur[m] + STEP[m])]); dn = sim([Event(t_min=0, kind="set", target=m, value=cur[m] - STEP[m])])
        a, b = diff(up, y0, STEP[m]), diff(dn, y0, -STEP[m])
        G[m] = {c: [round((p + q) / 2, 5) for p, q in zip(a[c], b[c])] for c in CVS}
        G[m]["_up_final"] = {c: a[c][-1] for c in CVS}; G[m]["_down_final"] = {c: b[c][-1] for c in CVS}
        if progress:
            progress((j + 1) / (len(MVS) + 1))
    a = sim([Event(t_min=0, kind="ore", target="moisture", value=min(sc.materials.moisture_pct + 2, 55))]); Gd["moisture"] = diff(a, y0, 2.0)
    # an unexplained heat shortfall of 1 MW acts like 1 MW less fuel (applied once, at the heat balance)
    Gd["loss_mw"] = {c: [-x for x in G["kiln_mw"][c]] for c in CVS}
    model = dict(key=key, ts_min=TS, G=G, Gd=Gd, base={c: y0[c][0] for c in CVS}, op=cur, moisture=sc.materials.moisture_pct, product=o.product,
                 method="finite step tests +/- on the high-fidelity simulator, central gain", test_steps=STEP)
    if use_cache:
        os.makedirs(DIR, exist_ok=True)
        try:
            with open(path, "w") as f:
                json.dump(model, f)
        except OSError:
            pass
    return model


def gain_table(model) -> list[dict]:
    """Final gains, dead time and controllability notes per MV/CV pair."""
    out = []
    for m in MVS:
        for c in CVS:
            v = np.array(model["G"][m][c]); f = float(np.mean(v[-3:])); pk = float(np.max(np.abs(v)))
            rng = MV[m][1] - MV[m][0]; eff = pk * rng / CV[c]["scale"]
            d = next((i for i, x in enumerate(np.abs(v)) if x > 0.1 * pk), None) if pk > 0 else None
            up, dn = model["G"][m]["_up_final"][c], model["G"][m]["_down_final"][c]
            out.append(dict(mv=m, cv=c, gain_8h=f, dead_time_min=None if d is None else d * TS, t63_min=None if pk == 0 else float(next((i for i, x in enumerate(np.abs(v)) if x > 0.63 * abs(f)), len(v)) * TS),
                            up_gain=up, down_gain=dn, sensitive=bool(eff > 1.0), nonlinear=bool(abs(up - dn) > 0.5 * max(abs(up), abs(dn), 1e-9))))
    return out
