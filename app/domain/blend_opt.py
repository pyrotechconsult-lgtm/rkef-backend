"""Blend and flux selection: linear program on dry tonnes with an elastic re-solve that names the conflicting limits."""
from __future__ import annotations
import numpy as np
from scipy.optimize import linprog
from .assay import blend

AN = ("Ni", "Fe", "Co", "SiO2", "MgO", "Al2O3", "CaO", "Cr2O3", "P", "S", "LOI")


def optimise(lots, dry_target, limits, flux=None):
    """lots: name, moisture_pct, assay, stock_t(wet), max_tph(wet), price_per_wmt|None. limits: {'Ni': [lo,hi], 'S_M': [lo,hi], 'Fe_Ni': [lo,hi]...} on dry blend incl. flux."""
    items = [dict(l, kind="ore") for l in lots] + [dict(f, kind="flux") for f in (flux or [])]
    n = len(items); dryf = np.array([1 - i.get("moisture_pct", 0) / 100 for i in items])
    a = np.array([[float(i["assay"].get(k) or 0) for k in AN] for i in items])
    priced = [i.get("price_per_wmt") is not None for i in items]
    cost = np.array([(i.get("price_per_wmt") or 0) for i in items]) / dryf
    if not all(priced):
        cost = np.zeros(n)
    A, b, nm = [], [], []
    def add(row, rhs, name):
        A.append(row); b.append(rhs); nm.append(name)
    for k, (lo, hi) in limits.items():
        if k in ("S_M", "Fe_Ni", "B2"):
            p, q = {"S_M": ("SiO2", "MgO"), "Fe_Ni": ("Fe", "Ni"), "B2": ("CaO", "SiO2")}[k]; vp, vq = a[:, AN.index(p)], a[:, AN.index(q)]
            if hi is not None: add(vp - hi * vq, 0, f"{k} <= {hi}")
            if lo is not None: add(lo * vq - vp, 0, f"{k} >= {lo}")
        else:
            v = a[:, AN.index(k)]
            if hi is not None: add(v - hi, 0, f"{k} <= {hi} %")
            if lo is not None: add(lo - v, 0, f"{k} >= {lo} %")
    ore = np.array([1.0 if i["kind"] == "ore" else 0 for i in items])
    ub = [max(min(x for x in (i.get("max_tph"), i.get("stock_t")) if x is not None), 0) * d if any(i.get(k) is not None for k in ("max_tph", "stock_t")) else None for i, d in zip(items, dryf)]
    bounds = [(0, u) for u in ub]
    c0 = cost + 1e-6 * np.arange(n) + (0 if all(priced) else 1e-3 * (1 - ore))
    r = linprog(c0, A_ub=np.array(A) if A else None, b_ub=b if A else None, A_eq=[ore], b_eq=[dry_target], bounds=bounds, method="highs")
    out = dict(cost_basis="price per wet tonne" if all(priced) else "prices missing: any feasible blend, least flux", constraints=nm)
    if r.status != 0:                                       # elastic: minimise scaled violations and report which limits bind
        m = len(A); s = np.maximum(np.abs(np.array(A)).max(1) * dry_target * 0.01, 1e-6)
        A2 = np.hstack([np.array(A), -np.diag(s), np.zeros((m, 1))]); r2 = linprog(np.r_[np.zeros(n), np.ones(m), 1e3], A_ub=A2, b_ub=b, A_eq=[np.r_[ore, np.zeros(m), 1]], b_eq=[dry_target], bounds=bounds + [(0, None)] * (m + 1), method="highs")
        why = [nm[j] for j in range(m) if r2.x is not None and r2.x[n + j] > 1e-7]
        if r2.x is not None and r2.x[-1] > 1e-6:
            why.append(f"dry tonnage short by {r2.x[-1]:.2f} t/h: stock or feeder limits")
        return out | dict(status="INFEASIBLE", conflicts=why, message="No blend meets all limits. Relax or resolve: " + "; ".join(why))
    x = r.x; mix = blend([dict(wet_tph=float(q / d), moisture_pct=i.get("moisture_pct", 0), assay={k: float(i["assay"].get(k) or 0) for k in AN}) for q, d, i in zip(x, dryf, items) if q > 1e-9])
    act = [nm[j] for j in range(len(A)) if abs(float(np.dot(A[j], x)) - b[j]) < 1e-6 * max(dry_target, 1)]
    act += [f"{i['name']} at its supply limit" for i, q, u in zip(items, x, ub) if u is not None and abs(q - u) < 1e-6]
    rec = [dict(name=i["name"], kind=i["kind"], dry_tph=float(q), wet_tph=float(q / d), hours_of_stock=(float(i["stock_t"] / (q / d)) if i.get("stock_t") and q > 1e-9 else None)) for i, q, d in zip(items, x, dryf)]
    a_ = mix["assay"]
    return out | dict(status="OPTIMAL", recipe=rec, blend=mix, ratios=dict(S_M=a_["SiO2"] / a_["MgO"] if a_["MgO"] else None, Fe_Ni=a_["Fe"] / a_["Ni"] if a_["Ni"] else None), binding=act, cost_per_h=float(cost @ x) if all(priced) else None, cost_per_t_dry=float(cost @ x / dry_target) if all(priced) else None)
