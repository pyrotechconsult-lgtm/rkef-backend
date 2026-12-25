"""Constrained weighted least-squares reconciliation with observability, gross-error and tolerance checks."""
from __future__ import annotations
import numpy as np
from scipy import stats


def reconcile(names, z, sd, A, b=None, measured=None, cov=None, site_tol=3.0) -> dict:
    """min (x-z)' R^-1 (x-z)  s.t.  A x = b. Unmeasured variables are solved, or reported unobservable when rank is short."""
    z = np.array([np.nan if v is None else v for v in z], float); sd = np.array(sd, float); A = np.atleast_2d(np.array(A, float))
    b = np.zeros(A.shape[0]) if b is None else np.array(b, float)
    ms = np.array(measured if measured is not None else ~np.isnan(z), bool) & ~np.isnan(z)
    if (sd[ms] <= 0).any():
        raise ValueError("standard deviations must be positive")
    Am, Au = A[:, ms], A[:, ~ms]
    if Au.shape[1]:
        U, S, Vt = np.linalg.svd(Au); rk = int((S > 1e-9 * max(S.max(), 1e-30)).sum()) if S.size else 0
        P = U[:, rk:].T                                              # removes unmeasured flows
        null = Vt[rk:]; observable = np.all(np.abs(null) < 1e-9, axis=0) if null.size else np.ones(Au.shape[1], bool)
    else:
        P = np.eye(A.shape[0]); observable = np.zeros(0, bool); rk = 0
    G, r0 = P @ Am, P @ b
    R = np.array(cov, float) if cov is not None else np.diag(sd[ms] ** 2)
    zm = z[ms]; imb = G @ zm - r0
    x = zm.copy(); chi = 0.0; dof = 0; test = np.zeros(ms.sum())
    if G.shape[0]:
        V = G @ R @ G.T; Vi = np.linalg.pinv(V); x = zm - R @ G.T @ Vi @ imb; chi = float(imb @ Vi @ imb); dof = int(np.linalg.matrix_rank(V))
        a = zm - x; Va = R @ G.T @ Vi @ G @ R; test = np.abs(a) / np.sqrt(np.maximum(np.diag(Va), 1e-30))
        test[np.diag(Va) < 1e-12 * np.diag(R)] = 0
    full = np.full(len(z), np.nan); full[ms] = x
    if Au.shape[1]:
        xu = np.linalg.lstsq(Au, b - Am @ x, rcond=None)[0]; xu[~observable] = np.nan; full[~ms] = xu
    crit = float(stats.chi2.ppf(0.95, dof)) if dof else None
    zc = float(stats.norm.ppf(1 - 0.025 / max(int(ms.sum()), 1))) if ms.any() else None
    rows = []; j = 0
    for i, n in enumerate(names):
        v = None if np.isnan(full[i]) else float(full[i])
        d = dict(name=n, raw=None if np.isnan(z[i]) else float(z[i]), reconciled=v, measured=bool(ms[i]), sd=float(sd[i]))
        if ms[i]:
            d["adjustment"] = v - float(z[i]); d["adj_sigma"] = abs(d["adjustment"]) / float(sd[i]); d["test"] = float(test[j]); j += 1
            d["flag"] = "GROSS_ERROR_SUSPECT" if chi > (crit or np.inf) and d["test"] >= max(zc, test.max() - 1e-6) else "TOLERANCE" if d["adj_sigma"] > site_tol else "NEGATIVE" if v < -1e-9 else "ok"
        else:
            d["flag"] = "ok" if v is not None else "UNOBSERVABLE"
        rows.append(d)
    return dict(rows=rows, chi2=chi, dof=dof, chi2_crit95=crit, consistent=bool(crit is None or chi <= crit), raw_imbalance=imb.tolist(), rank_unmeasured=rk,
                action="investigate flagged instruments before using these values" if (crit and chi > crit) or any(r["flag"] not in ("ok",) for r in rows) else "none")


def nickel_iron_demo(res: dict, seed=3, gross=None) -> dict:
    """Reconcile a noisy set of mass and Ni flows drawn from a run ledger."""
    L = res["ledger"]; rng = np.random.default_rng(seed); ni = L["nickel"]
    e = {r["element"]: r for r in L["elements"]}
    names, z, sd, A = [], [], [], []
    for el in ("Ni", "Fe"):
        r = e[el]; ph = res["products"]
        kv = [("fed", r["in_t"], 0.02), ("tapped + stack", r["out_t"], 0.02), ("stock change", r["closing_t"] - r["opening_t"], None)]
        for nm, v, s in kv:
            q = max(abs(v) * s, 1e-3) if s else max(0.01 * r["opening_t"], 1e-3)
            names.append(f"{el} {nm}"); sd.append(q); z.append(v + q * rng.standard_normal())
    if gross:
        i = names.index(gross); z[i] *= 1.35
    A = [[1, -1, -1, 0, 0, 0], [0, 0, 0, 1, -1, -1]]
    return reconcile(names, z, sd, A)
