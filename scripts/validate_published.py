"""Compare the simulator with published smelter figures. Plants are anonymised as letters; every figure is from the open 2006 JOM laterite survey
or the 2010 INFACON XII furnace paper, read through an automated page extract: check the originals before quoting.
The model is NOT tuned per plant: only published inputs (feed chemistry proxy, power, slag Fe target through carbon) are set."""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import Scenario
from app.engine.run import run
from app.presets import presets

P = {  # published ranges
    "A": dict(slag_T=1560, metal_T=(1450, 1470), calcine_T=(800, 850), kwh=520, rec=93.8, grade=(34, 36), slagFe=14.7, SM=2.8),
    "B": dict(slag_T=1600, metal_T=(1480, 1500), calcine_T=(900, 900), kwh=490, rec=87.5, grade=(30, 30), slagFe=14.9, SM=1.55),
    "C": dict(slag_T=(1550, 1600), metal_T=(1400, 1450), calcine_T=(800, 900), kwh=(470, 480), rec=(97, 98), grade=(16, 20), slagFe=(7, 10), SM=1.55),
    "D": dict(slag_T=1550, metal_T=1450, calcine_T=(800, 1000), kwh=600, rec=96, grade=(18, 21), slagFe=4.6, SM=1.85),
    "E": dict(slag_T=1550, metal_T=1450, calcine_T=1050, kwh=450, rec=97, grade=(17, 23), slagFe=5, SM=1.54),
    "F": dict(slag_T=1600, metal_T=(1500, 1550), kwh=None, rec=97, grade=(17, 18), slagFe=None, SM=1.6),
}
SPAN = {"kwh_t_calcine": (379, 620, "Survey of 13 plants, mean 502"), "slag_T": (1500, 1650, "Survey"), "metal_T": (1350, 1550, "Survey"), "calcine_T": (700, 1050, "Survey, electric-furnace plants"), "slag_Fe": (4.6, 20, "Survey, saprolite FeNi plants"), "recovery": (87, 98, "Survey"), "grade": (16, 39, "Survey, FeNi plants"), "power_density": (94, 329, "Survey, kW/m2"), "dust_pct": (3, 25, "Survey"), "slag_superheat": (50, 110, "INFACON XII: ~1550 liquidus, ~1600 tapping; JOM 2016: ~50 above melting"), "co2": (None, None, "")}

if __name__ == "__main__":
    sc = Scenario(**presets()["feni_42"]["scenario"]); sc.sim.hours = 16; sc.sim.dt_s = 60; r = run(sc); s = r["series"]; k = {x["key"]: x["value"] for x in r["kpi"]}
    m = dict(kwh_t_calcine=float(np.mean(s["kwh_t_calc"][-20:])), slag_T=s["slag_T"][-1], metal_T=s["metal_T"][-1], calcine_T=s["calcine_T"][-1], slag_Fe=s["s_FeO"][-1] * 55.845 / 71.844, recovery=k["recovery_stock"], grade=float(np.mean(s["make_grade"][-20:])), power_density=1000 * s["ef_mw"][-1] / (np.pi * 15.5**2 / 4), dust_pct=100 * s["dust_tph"][-1] / s["dry_tph"][-1], slag_superheat=s["superheat"][-1])
    span = [dict(quantity=q, model=round(v, 2), low=SPAN[q][0], high=SPAN[q][1], inside=bool(SPAN[q][0] <= v <= SPAN[q][1]), source=SPAN[q][2]) for q, v in m.items()]
    # grade-recovery-slag Fe line: sweep carbon only
    sweep = []
    for c in (1.7, 2.1, 2.6, 3.1, 3.65, 4.3):
        q = sc.model_copy(deep=True); q.operation.carbon_tph = c; q.sim.hours = 14; t = run(q)["series"]; sweep.append(dict(carbon_tph=c, grade=float(np.mean(t["make_grade"][-24:])), recovery=float(np.mean(t["rec_inst"][-24:])), slag_Fe=t["s_FeO"][-1] * .7773, slag_FeO=t["s_FeO"][-1], partition=t["m_Ni"][-1] / t["s_Ni"][-1], slag_Ni=t["s_Ni"][-1], metal_C=t["m_C"][-1])); print(sweep[-1], flush=True)
    g = np.array([x["grade"] for x in sweep])[::-1]; pts = []
    mid = lambda v: float(np.mean(v)) if v is not None else None
    for n, p in P.items():
        gg = mid(p["grade"]); x = float(np.interp(gg, g, [q["recovery"] for q in sweep][::-1])); pts.append(dict(plant=n, grade=gg, recovery_published=mid(p["rec"]), recovery_model_same_grade=round(x, 1), deviation=round(x - mid(p["rec"]), 1), slag_Fe_published=mid(p["slagFe"]), inside_sweep=bool(g.min() <= gg <= g.max())))
    # one check with the published ore for plant F (Ni 2.25 %, SiO2/MgO 1.6); its Fe is not published, so 13 % is an assumption
    q = sc.model_copy(deep=True); o = q.materials.ore; o.Ni, o.Fe, o.SiO2, o.MgO, o.LOI = 2.25, 13.0, 40.5, 25.3, 9.0; q.operation.carbon_tph = 2.85; q.sim.hours = 16; t = run(q)["series"]
    F = dict(plant="F", note="published Ni and SiO2/MgO, assumed 13 % Fe, carbon set for grade", grade_model=float(np.mean(t["make_grade"][-24:])), grade_published=[17, 18], recovery_model=float(np.mean(t["rec_inst"][-24:])), recovery_published=97.0, slag_T_model=t["slag_T"][-1], slag_T_published=1600, liquidus_model=t["liq_T"][-1], liquidus_published=1550, metal_T_model=t["metal_T"][-1], metal_T_published=[1500, 1550]); print(F)
    out = dict(basis="No plant data and no per-plant tuning. Agreement with published ranges is a plausibility check, not a calibration. Slag-loss constants, dust and roof loss are fitted to published figures, so agreement on recovery and dust is not independent.", span=span, sweep=sweep, grade_recovery=pts, plant_F=F, mean_abs_dev_recovery=round(float(np.mean([abs(q["deviation"]) for q in pts if q["inside_sweep"]])), 2), sources=["Warner et al., JOM, April 2006, laterite smelter survey (pyrometallurgy.co.za/Mintek/Files/2006JOMLateriteSurvey.pdf)", "INFACON XII, 2010, 94 MW ferronickel furnace (pyrometallurgy.co.za/InfaconXII/697-Rodd.pdf)"])
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "data", "synthetic", "validation.json"), "w"), indent=1); print(json.dumps(out["span"], indent=0)); print(pts, out["mean_abs_dev_recovery"])
