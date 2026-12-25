"""One-at-a-time sensitivity of the reference case to constants that published data do not settle."""
import json, os, sys
from multiprocessing import Pool
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import Scenario
from app.domain import properties as P
from app.engine.run import run
from app.units import furnace as F
CASES = [("Gas-to-bed coefficient a", "kiln", "conv_coef", 0.28, 0.52), ("Axial Peclet number", "kiln", "peclet", 16, 64), ("Carbon reactivity factor", "kiln", "carbon_reactivity", 0.8, 1.2), ("Dust entrainment, %", "kiln", "dust_pct", 9, 36),
         ("Ni exchange constant", "furnace", "k_ni_exchange", 86, 1000), ("Droplet settling time, min", "furnace", "settle_ref_min", 10, 40), ("Bath contact factor", "furnace", "bath_contact", 0.33, 0.66), ("Roof loss coefficient, kW/m²K", "furnace", "roof_h_kw_m2k", 0.003, 0.007),
         ("Slag liquidus shift, °C", "liq", "", -40, 40)]
OUT = {"calcine_T": 1, "calc_Fe2": 1, "slag_T": 1, "arc_pct": 1, "make_grade": 2, "rec_inst": 2, "kwh_t_calc": 1}
def one(a):
    grp, key, v = a; sc = Scenario(); sc.sim.hours = 14; sc.sim.dt_s = 60
    if grp == "liq":
        f = P.liquidus_C; P.liquidus_C = lambda *q, **k: f(*q, **k) + v
    elif grp: setattr(getattr(sc.plant, grp), key, v)
    s = run(sc)["series"]
    if grp == "liq": P.liquidus_C = f
    return {k: round(sum(s[k][-12:]) / 12, d) for k, d in OUT.items()}
if __name__ == "__main__":
    jobs = [("", "", 0)] + [(g, k, v) for _, g, k, lo, hi in CASES for v in (lo, hi)]
    with Pool(2) as p: R = p.map(one, jobs, chunksize=1)
    out = dict(basis="Reference FeNi case, 14 h, one constant changed at a time, fuel and power fixed", base=R[0], cases=[dict(name=c[0], low=c[3], high=c[4], at_low=R[1 + 2 * i], at_high=R[2 + 2 * i]) for i, c in enumerate(CASES)])
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "data", "synthetic", "sensitivity.json"), "w"), indent=1); print(R[0]); [print(c["name"], c["low"], c["at_low"], c["high"], c["at_high"]) for c in out["cases"]]
