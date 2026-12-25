"""Controller factory and like-for-like metrics."""
from __future__ import annotations
import numpy as np
from ..engine.meta import CV
from .identify import CVS, identify
from .mpc import MPC, LocalPI


def resolve_model(sc, exact=False, progress=None):
    """Exact identified model when stored; a same-plant preset model re-based to this operating point when close; otherwise identify."""
    import json, os
    from ..config import Scenario
    from ..presets import presets
    from .identify import DIR, key_for
    p = os.path.join(DIR, key_for(sc) + ".json")
    if os.path.exists(p):
        with open(p) as f:
            m = json.load(f)
        m["basis"] = "identified at this operating point"; return m
    if not exact:
        for q in presets().values():
            r = Scenario(**q["scenario"])
            if r.plant == sc.plant and r.operation.product == sc.operation.product:
                a, b = r.operation, sc.operation
                if all(abs(getattr(a, k) - getattr(b, k)) <= 0.2 * abs(getattr(a, k)) for k in ("wet_tph", "kiln_mw", "ef_mw", "carbon_tph")):
                    f = os.path.join(DIR, key_for(r) + ".json")
                    if os.path.exists(f):
                        with open(f) as g:
                            m = json.load(g)
                        m["op"] = {k: getattr(b, k) for k in ("kiln_mw", "ef_mw", "carbon_tph", "wet_tph")}; m["moisture"] = sc.materials.moisture_pct
                        from ..engine.run import record, warm_state
                        s = warm_state(sc); s.events = []; s._step(30.0); y = record(s)
                        m["base"] = {c: y[c] if y[c] is not None else m["base"][c] for c in CVS}
                        m["basis"] = "gains from the nearest preset, offsets re-based here"; return m
    m = identify(sc, progress=progress); m["basis"] = "identified at this operating point"; return m


def build_controller(sc, policy, campaign_day=60.0, mvs=("kiln_mw", "ef_mw"), model=None, progress=None):
    if policy == "fixed":
        return None
    model = model or resolve_model(sc, progress=progress)
    if policy == "local_pid":
        return LocalPI(model, sc.operation.product)
    hy = None
    if policy == "mpc_hybrid":
        from ..ml.model import HybridForecaster, load
        m = load(); hy = HybridForecaster(m, campaign_day) if m else None
    return MPC(model, sc.operation.product, mvs=mvs, targets=sc.targets, hybrid=hy)


def metrics(r, sc) -> dict:
    s = r["series"]; dt = sc.sim.out_min / 60; o = {}
    for c in ("calcine_T", "slag_T", "make_grade", "bin_t"):
        lo, hi = (sc.targets.get(c) or CV[c]["band"][sc.operation.product])
        y = np.array([np.nan if v is None else v for v in s[c]]); e = np.maximum(y - hi, 0) + np.maximum(lo - y, 0)
        o[c + "_out_h"] = float(np.nansum(e > 0) * dt); o[c + "_iae"] = float(np.nansum(e) * dt)
    ni = float(np.nansum([v or 0 for v in s["ni_tph"]]) * dt); mwh = float(np.sum(s["ef_mw"]) * dt)
    o.update(ni_made_t=ni, recovery=float(np.nanmean([v if v is not None else np.nan for v in s["rec_inst"]])), kwh_t_calcine=1000 * mwh / float(np.sum(s["melt_tph"]) * dt), fuel_gj=float(np.sum(np.array(s["burner_mw"]) + np.array(s["hgg_mw"])) * dt * 3.6),
             tv_kiln=float(np.sum(np.abs(np.diff(s["kiln_mw_sp"])))), tv_ef=float(np.sum(np.abs(np.diff(s["ef_mw"])))), bin_end=s["bin_t"][-1])
    mv = r["moves"]; ms = [m["solve_ms"] for m in mv if m.get("solve_ms") is not None]
    o.update(moves=sum(m["status"] == "MOVE" for m in mv), holds=sum(m["status"] == "HOLD" for m in mv), abstain=sum(m["status"] == "NO_MOVE" for m in mv), infeasible=sum(m["reason"] == "INFEASIBLE" for m in mv), solve_ms_max=max(ms) if ms else None,
             hybrid_active=sum(bool(m.get("hybrid") and m["hybrid"]["active"]) for m in mv))
    return o
