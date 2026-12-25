"""Find fuel and power that hold calcine temperature and surge-bin level steady for each capacity preset (synthetic design aid)."""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import Scenario
from app.engine.run import run
from app.presets import RAW

TARGET = {"FeNi": 880.0, "NPI": 885.0}
def tune(sc, hours=14):
    """Bisection on fuel for calcine temperature, then a power correction for a level bin; repeated twice. NPI beds sit close to ignition, so plain feedback oscillates."""
    o = sc.operation; tgt = TARGET[o.product]; cap = sc.plant.transfer.bin_cap_t
    def ev(mw, ef):
        q = sc.model_copy(deep=True); q.sim.hours = hours; q.sim.dt_s = 60; q.operation.kiln_mw = mw; q.operation.ef_mw = ef; q.plant.transfer.bin_cap_t = 5 * cap; q.plant.transfer.bin_init_t = 2 * cap
        s = run(q)["series"]; return float(np.mean(s["calcine_T"][-18:])), (s["bin_t"][-1] - s["bin_t"][-37]) / 6.0
    for _ in range(2):
        lo, hi = o.kiln_mw * 0.96, o.kiln_mw * 1.05
        for _ in range(6):
            m = (lo + hi) / 2; T, db = ev(m, o.ef_mw)
            lo, hi = (lo, m) if T > tgt else (m, hi)
        o.kiln_mw = round((lo + hi) / 2, 2); T, db = ev(o.kiln_mw, o.ef_mw); o.ef_mw = round(o.ef_mw + db * 0.48 / sc.plant.n_furnaces, 2)
    return ev(o.kiln_mw, o.ef_mw)


if __name__ == "__main__":
    out = {}; p = os.path.join(os.path.dirname(__file__), "..", "config", "preset_tuning.json"); only = sys.argv[1:]
    if only and os.path.exists(p):
        out = json.load(open(p))
    for k, raw in RAW.items():
        if only and k not in only: continue
        sc = Scenario(**raw["scenario"]); T, db = tune(sc); o = sc.operation; out[k] = dict(kiln_mw=o.kiln_mw, ef_mw=o.ef_mw); print(k, out[k], "T", round(T, 1), "bin t/h", round(db, 2), flush=True)
    json.dump(out, open(p, "w"), indent=1)
