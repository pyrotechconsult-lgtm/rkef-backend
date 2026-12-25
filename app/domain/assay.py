"""Assay bases, blending, speciation and coal analyses. Every conversion happens at a named interface."""
from __future__ import annotations
import numpy as np
from .species import AW, EL, IX, MW, NS, elements_kg, h, mass, vec, T0

M = {k: MW[IX[k]] for k in IX}


# ---------- moisture bases ----------
def dry_rate(wet: float, w: float) -> float:
    """Dry rate from wet rate and WET-basis free moisture fraction."""
    if not 0 <= w < 1:
        raise ValueError("wet-basis moisture fraction must be in [0,1)")
    return wet * (1 - w)


def wet_from_dry_basis(r: float) -> float:
    return r / (1 + r)


def dryer_balance(wet: float, w_in: float, w_out: float, dry_loss: float = 0.0) -> dict[str, float]:
    D = dry_rate(wet, w_in) - dry_loss
    kept = D * w_out / (1 - w_out)
    evap = wet * w_in - kept
    if evap < -1e-12:
        raise ValueError("negative evaporation: outlet moisture exceeds feed moisture without a water source")
    return {"dry": D, "retained_water": kept, "evaporated": evap, "wet_discharge": D + kept}


def blend(lots: list[dict]) -> dict:
    """Dry-mass weighted blend. lots: wet_tph, moisture_pct, assay{analyte: dry wt%}."""
    D = np.array([dry_rate(l["wet_tph"], l["moisture_pct"] / 100) for l in lots], float)
    wet = float(sum(l["wet_tph"] for l in lots))
    tot = float(D.sum())
    keys = sorted({k for l in lots for k in l["assay"]})
    if tot <= 0:
        return {"dry_tph": 0.0, "wet_tph": wet, "assay": {k: None for k in keys}, "moisture_pct": None,
                "reason": "ZERO_DRY_FEED"}
    a, missing = {}, []
    for k in keys:
        if any(k not in l["assay"] or l["assay"][k] is None for l, d in zip(lots, D) if d > 0):
            a[k] = None
            missing.append(k)
        else:
            a[k] = float(sum(d * l["assay"][k] for l, d in zip(lots, D) if d > 0) / tot)
    return {"dry_tph": tot, "wet_tph": wet, "water_tph": wet - tot, "moisture_pct": 100 * (wet - tot) / wet,
            "assay": a, "contained_tph": {k: (None if v is None else tot * v / 100) for k, v in a.items()},
            "dry_share": (D / tot).tolist(), "missing_analytes": missing}


# ---------- iron oxide atom reconciliation ----------
def fe_reconcile(fe_total: float, feo: float | None = None, fe2o3: float | None = None, tol: float = 0.5) -> dict:
    fe2 = 0.0 if feo is None else feo * AW["Fe"] / M["FeO"]
    fe3 = None if fe2o3 is None else fe2o3 * 2 * AW["Fe"] / M["Fe2O3"]
    if fe3 is None:
        fe3 = fe_total - fe2
    resid = fe_total - fe2 - fe3
    return {"Fe2": fe2, "Fe3": fe3, "residual": resid, "ok": abs(resid) <= tol and fe3 >= -1e-9}


# ---------- ore speciation ----------
MINERAL_HOSTS = {   # share of non-silicate Fe as goethite / hematite / magnetite, share of Fe(II) in silicate
    "serpentine_goethite": dict(goe=0.80, hem=0.15, mag=0.05, serp=0.85, ni_sil=0.75),
    "garnierite_rich": dict(goe=0.65, hem=0.30, mag=0.05, serp=0.95, ni_sil=0.92),
    "goethite_rich": dict(goe=0.92, hem=0.05, mag=0.03, serp=0.70, ni_sil=0.45),
    "olivine_bearing": dict(goe=0.70, hem=0.20, mag=0.10, serp=0.45, ni_sil=0.80),
}


def ore_species(assay: dict[str, float], host: str = "serpentine_goethite") -> dict:
    """Dry elemental/oxide wt% -> kmol species per kg dry ore, with an explicit unresolved fraction."""
    p = MINERAL_HOSTS[host]
    g = {k: float(assay.get(k) or 0.0) / 100 for k in
         ("Ni", "Co", "Fe", "SiO2", "MgO", "Al2O3", "CaO", "Cr2O3", "MnO", "TiO2", "P", "S", "LOI")}
    if min(g.values()) < 0:
        raise ValueError("negative assay")
    n = np.zeros(NS)
    def put(k, x):
        n[IX[k]] += x
    put("NiO", g["Ni"] / AW["Ni"]); put("CoO", g["Co"] / AW["Co"])
    fe = g["Fe"] / AW["Fe"]
    fe_sil = 0.04 * fe
    put("FeO", fe_sil)
    r = fe - fe_sil
    put("Fe2O3", r * p["hem"] / 2); put("Fe3O4", r * p["mag"] / 3); put("FeOOH", r * p["goe"])
    put("Al2O3", g["Al2O3"] / M["Al2O3"]); put("Cr2O3", g["Cr2O3"] / M["Cr2O3"]); put("MnO", g["MnO"] / M["MnO"])
    put("TiO2", g["TiO2"] / M["TiO2"]); put("P2O5", g["P"] / AW["P"] / 2); put("S", g["S"] / AW["S"])
    put("CaO", g["CaO"] / M["CaO"])
    mg, si = g["MgO"] / M["MgO"], g["SiO2"] / M["SiO2"]
    # serpentine content: mineral split, or the LOI measurement when one is reported
    s_max = min(mg / 3, si / 2)
    notes = []
    h2o_goe = r * p["goe"] / 2 * M["H2O"]
    if g["LOI"] > 0:
        s = max(0.0, (g["LOI"] - h2o_goe) / (2 * M["H2O"]))
        if s > s_max + 1e-12:
            if s - s_max > 0.01 / (2 * M["H2O"]):
                notes.append(f"LOI {100*g['LOI']:.1f}% exceeds goethite + serpentine water by more than 1 point; excess carried as unresolved")
            s = s_max
    else:
        s = p["serp"] * s_max
    put("SERP", s)
    mg -= 3 * s; si -= 2 * s
    ol = min(mg / 2, si) if mg > si else 0.0
    if mg > si:                      # olivine + enstatite
        ol = min(mg - si, mg / 2)
        en = max(0.0, min(mg - 2 * ol, si - ol))
    else:
        en = mg
    put("Mg2SiO4", ol); put("MgSiO3", en)
    put("MgO", max(0.0, mg - 2 * ol - en)); put("SiO2", max(0.0, si - ol - en))
    total = mass(n)
    unresolved = 1.0 - total
    flag = "ok"
    if unresolved < -0.02:
        flag = "infeasible"
        notes.append("assay closes above 102% as oxides + structural water: check bases")
    elif unresolved > 0.05:
        flag = "low_confidence"
        notes.append("more than 5% of the ore is unresolved")
    if unresolved > 0:
        put("INERT", unresolved / M["INERT"])
    else:
        n /= total                    # within +2%: renormalised and reported, never silent
        if unresolved < -1e-6:
            notes.append(f"oxide closure {100*total:.2f}% renormalised to 100% (reported)")
    loi = 100 * float(n[IX["FeOOH"]] / 2 * M["H2O"] + n[IX["SERP"]] * 2 * M["H2O"])
    return {"n": n, "unresolved_pct": 100 * unresolved, "flag": flag, "notes": notes, "loi_pct": loi,
            "closure_pct": 100 * total, "host": host}


# ---------- coal / fuel ----------
ASH = {"SiO2": 0.55, "Al2O3": 0.28, "Fe2O3": 0.10, "CaO": 0.05, "MgO": 0.02}


def coal_species(fc: float, vm: float, ash: float, moisture: float, s: float = 0.0) -> np.ndarray:
    """As-received proximate wt% (FC+VM+ash+moisture = 100, S inside VM) -> kmol/kg coal."""
    tot = fc + vm + ash + moisture
    if abs(tot - 100) > 0.5:
        raise ValueError(f"proximate analysis sums to {tot:.2f}, not 100")
    n = np.zeros(NS)
    n[IX["C"]] = fc / 100 / AW["C"]
    n[IX["VM"]] = (vm - s) / 100 / M["VM"]
    n[IX["S"]] = s / 100 / AW["S"]
    n[IX["H2O_l"]] = moisture / 100 / M["H2O_l"]
    for k, x in ASH.items():
        n[IX[k]] += ash / 100 * x / M[k]
    return n * (100 / tot)


def lhv(n: np.ndarray) -> float:
    """Lower heating value of fuel vector n at 298 K, kJ (water product as vapour)."""
    h0 = h(T0)
    at = elements_kg(n) / np.array([AW[e] for e in AW])
    C = n[IX["C"]] + 5 * n[IX["VM"]] + n[IX["CH4"]] + n[IX["CO"]]
    S = n[IX["S"]]
    H2 = 4 * n[IX["VM"]] + 2 * n[IX["CH4"]] + n[IX["H2"]] + n[IX["H2O_l"]]
    comb = [IX[k] for k in ("C", "VM", "CH4", "CO", "H2", "S", "H2O_l")]
    Hin = float(n[comb] @ h0[comb])
    return Hin - (C * h0[IX["CO2"]] + H2 * h0[IX["H2O"]] + S * h0[IX["SO2"]])


def o2_need(n: np.ndarray) -> float:
    return float(n[IX["C"]] + 6 * n[IX["VM"]] + 2 * n[IX["CH4"]] + 0.5 * n[IX["CO"]] + 0.5 * n[IX["H2"]] + n[IX["S"]])


FUELS = {
    "coal": lambda p: coal_species(p["fc"], p["vm"], p["ash"], p["moisture"], p["s"]),
    "natural_gas": lambda p: vec({"CH4": 1 / M["CH4"]}),
    "hydrogen": lambda p: vec({"H2": 1 / M["H2"]}),
    "producer_gas": lambda p: vec({"CO": 0.25 / M["CO"], "H2": 0.012 / M["H2"], "CH4": 0.02 / M["CH4"],
                                   "CO2": 0.088 / M["CO2"], "N2": 0.63 / M["N2"]}),
}
AIR = np.zeros(NS)
AIR[IX["O2"]], AIR[IX["N2"]] = 0.21, 0.79


def oxide_report(n: np.ndarray) -> dict[str, float]:
    """Condensed inventory -> kg by reporting basis (elements for metals, oxides for gangue)."""
    e = elements_kg(n)
    f = lambda el, ox, k: e[EL[el]] / AW[el] / k * M[ox]
    return {"Ni": e[EL["Ni"]], "Co": e[EL["Co"]], "Fe": e[EL["Fe"]], "SiO2": f("Si", "SiO2", 1),
            "MgO": f("Mg", "MgO", 1), "Al2O3": f("Al", "Al2O3", 2), "CaO": f("Ca", "CaO", 1),
            "Cr2O3": f("Cr", "Cr2O3", 2), "MnO": f("Mn", "MnO", 1), "TiO2": f("Ti", "TiO2", 1),
            "P": e[EL["P"]], "S": e[EL["S"]], "C": e[EL["C"]]}
