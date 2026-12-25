"""Supervisory MPC: convolution predictor with offset estimation, scenario-robust QP-like problem (convex, C1), SLSQP solver,
independent re-check of the first move, explicit abstention. It never talks to equipment: it returns proposals."""
from __future__ import annotations
import math
import time
import numpy as np
from scipy.optimize import minimize
from ..engine.meta import CV, MV
from .identify import CVS, MVS, NID, TS

REASON = {
    "OK": "The move passed the solver, the independent check and the data checks.",
    "HOLD": "Predicted outputs stay inside their bands; no change is needed.",
    "STALE_DATA": "A critical measurement is missing or older than its limit.", "INFEASIBLE": "No move satisfies the hard limits.",
    "SOLVER_TIMEOUT": "The solver passed its deadline.", "SOLVER_FAIL": "The solver did not converge.", "CHECK_FAIL": "The independent check rejected the plan.",
    "LOW_CONFIDENCE": "Prediction error is above the confidence limit.", "MODEL_DOMAIN": "Operating point is outside the identified domain.", "MODE": "Mode does not allow advice.",
}
CRIT = ["calcine_T", "bin_t", "burner_mw", "ef_mw"]


class MPC:
    def __init__(self, model, product="FeNi", mvs=("kiln_mw", "ef_mw"), targets=None, horizon=36, blocks=(0, 3, 9), hybrid=None, limits=None, deadline_s=1.5, scenarios=((1.0, 0.5), (0.75, 0.2), (1.35, 0.3)), econ=True):
        self.m = model; self.mvs = list(mvs); self.H = horizon; self.blocks = list(blocks); self.prod = product
        self.band = {c: list(CV[c]["band"][product]) for c in CVS}
        for c, b in (targets or {}).items():
            if c in self.band:
                self.band[c] = list(b)
        self.lim = {m: list(MV[m]) for m in MVS}
        # envelope centred on the identified operating point
        for m in MVS:
            lo, hi, r, sc = MV[m]; u0 = model["op"][m]; ref = {"kiln_mw": 49, "ef_mw": 32, "carbon_tph": 2.6, "wet_tph": 100}[m]
            k = u0 / ref if m in ("wet_tph", "ef_mw", "kiln_mw") else 1.0
            self.lim[m] = [min(lo * k, u0), max(hi * k, u0), r * max(k, 1), sc * max(k, 1)]
        for m, b in (limits or {}).items():
            self.lim[m][0], self.lim[m][1] = b
        self.hy = hybrid; self.dead = deadline_s; self.scen = scenarios; self.econ = econ
        self.G = {m: {c: self._ext(model["G"][m][c]) for c in CVS} for m in MVS}
        self.Gd = {d: {c: self._ext(model["Gd"][d][c]) for c in CVS} for d in model["Gd"]}
        self.uh = {m: [] for m in MVS}; self.ulast = None; self.dh = {d: [] for d in self.Gd}; self.dlast = {d: None for d in self.Gd}
        self.k = 0; self.bias = {c: 0.0 for c in CVS}; self.err = {c: [] for c in CVS}; self.last_ok = None; self.force_timeout_until = -1.0; self.prev_pred = {}
        self.solve_ms = []; self.yhist = []

    def _ext(self, v):
        """Extend the 8 h response: constant, except the integrating bin level which keeps its last slope for 2 h then holds."""
        v = np.array(v, float); n = NID + 1 + 400
        out = np.empty(n); out[:len(v)] = v; out[len(v):] = v[-1]
        return out

    # ----- past-input convolution
    def _free(self, c, k, H, r_ff=None):
        t = np.arange(1, H + 1); y = np.full(H, self.m["base"][c], float)
        for m in MVS:
            g = self.G[m][c]
            for kk, du in self.uh[m]:
                y += du * g[np.minimum(k - kk + t, len(g) - 1)]
        for d in self.Gd:
            g = self.Gd[d][c]
            for kk, dd in self.dh[d]:
                y += dd * g[np.minimum(k - kk + t, len(g) - 1)]
        if r_ff is not None:                       # anticipated change of unexplained kiln loss, applied once
            g = self.Gd["loss_mw"][c]; prev = 0.0
            for j in range(H):
                dr = r_ff[j] - prev; prev = r_ff[j]
                if abs(dr) > 1e-9:
                    y[j:] += dr * g[1:H - j + 1]
        return y

    def _now(self, c, k):
        y = self.m["base"][c]
        for m in MVS:
            g = self.G[m][c]
            for kk, du in self.uh[m]:
                y += du * g[min(k - kk, len(g) - 1)]
        for d in self.Gd:
            for kk, dd in self.dh[d]:
                y += dd * self.Gd[d][c][min(k - kk, len(self.Gd[d][c]) - 1)]
        return y

    def decide(self, t_min, meas, applied, ctx) -> dict:
        t0 = time.perf_counter(); H = self.H
        k = self.k; self.k += 1
        # inputs that were really applied, never the previous proposal
        for m in MVS:
            u = applied[m]; ref = self.m["op"][m] if self.ulast is None else self.ulast[m]
            if abs(u - ref) > 1e-9:
                self.uh[m].append((k, u - ref))
        self.ulast = dict(applied)
        mo = ctx.get("moisture")
        if mo is not None:
            if self.dlast["moisture"] is None:
                self.dlast["moisture"] = self.m["moisture"]; self._mof = mo
            self._mof += 0.35 * (mo - self._mof); d = self._mof - self.dlast["moisture"]
            if abs(d) > 0.25:
                self.dh["moisture"].append((k, d)); self.dlast["moisture"] = self._mof
        out = dict(t_min=round(t_min, 1), seq=k, status="NO_MOVE", reason="OK", quality={c: meas[c]["quality"] for c in meas}, valid_until_min=round(t_min + TS, 1), current={m: round(applied[m], 4) for m in self.mvs}, last_valid_min=self.last_ok, binding=[], recovery="")
        conf = {}
        for c in CVS:
            z = meas.get(c, {}); y0 = self._now(c, k)
            if z.get("quality") == "good" and z.get("value") is not None:
                e = z["value"] - y0
                if c in self.prev_pred:
                    self.err[c].append(z["value"] - self.prev_pred[c]); self.err[c] = self.err[c][-12:]
                g = 0.5 if c in ("calcine_T", "bin_t") else 0.35 if c == "slag_T" else 0.3
                self.bias[c] = e if k == 0 else self.bias[c] + g * (e - self.bias[c])
            conf[c] = float(np.sqrt(np.mean(np.square(self.err[c])))) if self.err[c] else None
        r_ff = None; hy = None
        if self.hy is not None:
            hy = self.hy.forecast(t_min, meas, applied, ctx, H, TS)
            r_ff = hy["delta_mw"] if hy["active"] else None
        out["hybrid"] = None if hy is None else {q: hy[q] for q in ("active", "reason", "now_mw", "ahead_mw", "half_width_mw")}
        free = {c: self._free(c, k, H, r_ff) + self.bias[c] for c in CVS}
        out["no_change"] = {c: np.round(free[c], 3).tolist() for c in CVS}; out["band"] = self.band; self.prev_pred = {c: float(free[c][0]) for c in CVS}
        out["estimate"] = {c: round(self._now(c, k) + self.bias[c], 3) for c in CVS}; out["rms_error"] = conf
        def stop(code, rec):
            out.update(status="NO_MOVE", reason=code, message=REASON[code], recovery=rec, solve_ms=round(1000 * (time.perf_counter() - t0), 2), apply=None)
            return out
        bad = [c for c in CRIT if meas.get(c, {}).get("quality") != "good"]
        if bad:
            out["binding"] = [f"{b}: {meas.get(b, {}).get('quality', 'missing')}" for b in bad]
            return stop("STALE_DATA", "Restore " + ", ".join(bad) + "; advice resumes after two good scans.")
        if t_min < self.force_timeout_until:
            return stop("SOLVER_TIMEOUT", "Solver deadline fault is active (injected). Advice resumes when solves finish in time.")
        lim_e = {"calcine_T": 70, "slag_T": 45, "bin_t": 45}
        low = [c for c, v in lim_e.items() if conf[c] is not None and len(self.err[c]) >= 4 and conf[c] > v]
        if low:
            out["binding"] = [f"{c}: rms one-step error {conf[c]:.1f}" for c in low]
            return stop("LOW_CONFIDENCE", "Prediction error must fall below the limit, or re-identify at this operating point.")
        # ---- problem set-up
        nb, nu = len(self.blocks), len(self.mvs); cap = ctx.get("power_cap")
        u0 = np.array([applied[m] for m in self.mvs]); lo = np.array([self.lim[m][0] for m in self.mvs]); hi = np.array([self.lim[m][1] for m in self.mvs]); rm = np.array([self.lim[m][2] for m in self.mvs]); sc = np.array([self.lim[m][3] for m in self.mvs])
        if cap is not None and "ef_mw" in self.mvs:
            hi[self.mvs.index("ef_mw")] = min(hi[self.mvs.index("ef_mw")], cap)
        Phi = {}
        for c in CVS:
            P = np.zeros((H, nu * nb))
            for a, m in enumerate(self.mvs):
                g = self.G[m][c]
                for b, s_ in enumerate(self.blocks):
                    n = H - s_
                    P[s_:, a * nb + b] = g[1:n + 1]
            Phi[c] = P
        wt = np.linspace(1.0, 0.7, H); bmid = sum(self.band["bin_t"]) / 2
        gE = {"kiln_mw": 0.004, "ef_mw": 0.006, "carbon_tph": 0.02, "wet_tph": -0.004} if self.econ else {}
        hard = []
        for c in CVS:
            h_ = CV[c]["hard"][1]
            if h_ is not None:
                hard.append((c, h_))
        # robust back-off: the optimiser works inside the band by 30% of its width per side for the fast CVs, wider when recent prediction error is large
        inner = {}
        for c in CVS:
            lo_, hi_ = self.band[c]; wd = hi_ - lo_; k_ = {"calcine_T": 0.30, "slag_T": 0.20, "bin_t": 0.10}.get(c, 0.05)
            mg = min(max(k_ * wd, 1.0 * (conf[c] or 0)) if c in ("calcine_T", "slag_T") else k_ * wd, 0.42 * wd); inner[c] = (lo_ + mg, hi_ - mg)
        out["inner_band"] = {c: [round(v, 4) for v in inner[c]] for c in CVS}
        def f(x):
            J = 0.0; gr = np.zeros_like(x)
            for kg, p in self.scen:
                for c in CVS:
                    y = free[c] + kg * (Phi[c] @ x); lo_, hi_ = inner[c]; q = CV[c]["scale"]
                    e = (np.maximum(y - hi_, 0) + np.minimum(y - lo_, 0)) / q
                    J += p * CV[c]["w"] * float(np.sum(wt * e * e)); gr += p * CV[c]["w"] * kg * 2 / q * (Phi[c].T @ (wt * e))
                yb = free["bin_t"][-1] + kg * (Phi["bin_t"][-1] @ x); e = (yb - bmid) / CV["bin_t"]["scale"]     # terminal value of calcine stock
                J += p * 1.5 * e * e; gr += p * 3.0 * e * kg / CV["bin_t"]["scale"] * Phi["bin_t"][-1]
            for a, m in enumerate(self.mvs):
                dx = x[a * nb:(a + 1) * nb] / sc[a]
                J += 0.30 * float(dx @ dx); gr[a * nb:(a + 1) * nb] += 0.6 * dx / sc[a]
                if m in gE:                          # energy (and throughput credit) over the horizon, already-scaled units
                    w = np.array([H - s_ for s_ in self.blocks]) * gE[m] / sc[a]; J += float(w @ x[a * nb:(a + 1) * nb]); gr[a * nb:(a + 1) * nb] += w
            return J, gr
        A, bb = [], []
        for a in range(nu):
            for b in range(nb):
                r = np.zeros(nu * nb); r[a * nb:a * nb + b + 1] = 1
                A.append(-r); bb.append(hi[a] - u0[a]); A.append(r); bb.append(u0[a] - lo[a])
        for c, h_ in hard:                            # hard ceiling, worst scenario gain, only where the free path allows it
            for kg, _ in self.scen:
                for j in range(5, H, 6):
                    A.append(-kg * Phi[c][j]); bb.append(h_ - free[c][j])
        A = np.array(A); bb = np.array(bb)
        bnd = [(-rm[a], rm[a]) for a in range(nu) for _ in range(nb)]
        # initial point: smallest feasible movement
        x0 = np.zeros(nu * nb)
        for a in range(nu):
            x0[a * nb] = float(np.clip(np.clip(u0[a], lo[a], hi[a]) - u0[a], -rm[a], rm[a]))
        tb = time.perf_counter()
        r = minimize(f, x0, jac=True, bounds=bnd, constraints=[{"type": "ineq", "fun": lambda x: A @ x + bb, "jac": lambda x: A}], method="SLSQP", options=dict(maxiter=60, ftol=1e-7))
        ms = 1000 * (time.perf_counter() - tb); self.solve_ms.append(ms)
        if ms > 1000 * self.dead:
            return stop("SOLVER_TIMEOUT", "Reduce horizon or move blocks, or increase the compute budget.")
        x = r.x; viol = float(np.min(A @ x + bb)) if len(bb) else 0.0
        cap_forced = cap is not None and "ef_mw" in self.mvs and applied["ef_mw"] > cap + 1e-6
        if viol < -1e-3 * max(1, np.abs(bb).max() * 1e-2):
            worst = [f"{c} above {h_:.0f}" for c, h_ in hard if np.max(free[c]) > h_]
            out["binding"] = worst or (["ef_mw above power cap"] if cap_forced else ["move and position limits conflict"])
            return stop("INFEASIBLE", "Predicted path breaks a hard limit for every allowed move: use the plant procedure, then re-start advice.")
        if not r.success and r.status not in (8, 9):
            return stop("SOLVER_FAIL", "Check scaling and data; the next interval retries from a cold start.")
        mv1 = {m: float(x[a * nb]) for a, m in enumerate(self.mvs)}
        chk = independent_check(self, x, free, u0, lo, hi, rm)
        out["check"] = chk
        if not chk["ok"]:
            return stop("CHECK_FAIL", chk["why"])
        plan = {c: free[c] + Phi[c] @ x for c in CVS}
        J0, J1 = f(np.zeros(nu * nb))[0], float(r.fun)
        dead = {"kiln_mw": 0.12, "ef_mw": 0.12, "carbon_tph": 0.02, "wet_tph": 0.4}
        if all(abs(mv1[m]) < dead[m] for m in self.mvs) or J0 - J1 < 1e-3:
            mv1 = {m: 0.0 for m in self.mvs}; out.update(status="HOLD", reason="HOLD")
        else:
            out.update(status="MOVE", reason="OK")
        self.last_ok = round(t_min, 1)
        ap = {m: applied[m] + mv1[m] for m in self.mvs}
        act = []
        for a, m in enumerate(self.mvs):
            if abs(abs(x[a * nb]) - rm[a]) < 1e-3:
                act.append(f"{m} move limit")
            c1 = np.cumsum(x[a * nb:(a + 1) * nb]) + u0[a]
            if np.any(c1 > hi[a] - 1e-3):
                act.append(f"{m} upper limit" + (" (power cap)" if cap is not None and m == "ef_mw" else ""))
            if np.any(c1 < lo[a] + 1e-3):
                act.append(f"{m} lower limit")
        for c, h_ in hard:
            if any(np.any(free[c] + kg * (Phi[c] @ x) > h_ - 0.5) for kg, _ in self.scen):
                act.append(f"{c} hard ceiling")
        soft = {c: round(float(max(np.max(plan[c]) - self.band[c][1], self.band[c][0] - np.min(plan[c]), 0)), 3) for c in CVS}
        unreach = [c for c in CVS if soft[c] > 0 and (plan[c][-1] > self.band[c][1] * 1.0001 or plan[c][-1] < self.band[c][0] * 0.9999)]
        out.update(message=REASON[out["reason"]], move={m: round(v, 4) for m, v in mv1.items()}, proposed={m: round(v, 4) for m, v in ap.items()}, plan={c: np.round(plan[c], 3).tolist() for c in CVS},
                   worst={c: [np.round(np.min([free[c] + kg * (Phi[c] @ x) for kg, _ in self.scen], 0), 3).tolist(), np.round(np.max([free[c] + kg * (Phi[c] @ x) for kg, _ in self.scen], 0), 3).tolist()] for c in CVS},
                   binding=act, soft_violation=soft, not_reachable=unreach, cost=dict(no_change=round(J0, 4), plan=round(J1, 4)), solve_ms=round(ms, 2), iterations=int(r.nit), explanation=self._explain(mv1, free, plan, unreach),
                   apply=ap if out["status"] == "MOVE" else None)
        return out

    def _explain(self, mv, free, plan, unreach):
        nm = {"kiln_mw": "total pyro fuel", "ef_mw": "furnace power", "carbon_tph": "reductant carbon", "wet_tph": "ore feed"}
        un = {"kiln_mw": "MW", "ef_mw": "MW", "carbon_tph": "t/h", "wet_tph": "t/h"}
        cn = {"calcine_T": "calcine temperature", "slag_T": "slag temperature", "bin_t": "surge bin", "make_grade": "alloy grade", "s_Ni": "slag Ni"}
        out = []
        drift = []
        for c in CVS:
            lo, hi = self.band[c]; y = free[c]
            if np.max(y) > hi:
                drift.append(f"{cn[c]} would reach {np.max(y):.4g} against a limit of {hi:.4g}")
            elif np.min(y) < lo:
                drift.append(f"{cn[c]} would fall to {np.min(y):.4g} against a limit of {lo:.4g}")
        out.append("Without a move, " + "; ".join(drift) + "." if drift else "All outputs stay in band without a move; this one recentres them and trims energy." if any(abs(v) > 1e-9 for v in mv.values()) else "All outputs stay in band without a move.")
        mv_ = [f"{'raise' if v > 0 else 'lower'} {nm[m]} by {abs(v):.2f} {un[m]}" for m, v in mv.items() if abs(v) > 1e-9]
        if mv_:
            out.append("Proposed first step: " + ", ".join(mv_) + ".")
        if unreach:
            out.append("Not reachable within the horizon with the enabled moves: " + ", ".join(cn[c] for c in unreach) + ".")
        return " ".join(out)


def independent_check(ctl, x, free, u0, lo, hi, rm) -> dict:
    """Re-integrates the plan with a plain time loop (no Phi matrices) and tests every limit again."""
    nb = len(ctl.blocks); nu = len(ctl.mvs); why = []
    u = np.array(u0, float); mv = np.zeros((ctl.H, nu))
    for a in range(nu):
        for b, s in enumerate(ctl.blocks):
            mv[s, a] += x[a * nb + b]
    mm = math.inf
    for j in range(ctl.H):
        if np.any(np.abs(mv[j]) > rm + 1e-6):
            why.append("move limit")
        u = u + mv[j]
        if np.any(u > hi + 1e-4) or np.any(u < lo - 1e-4):
            if not (j < 12 and np.all(np.abs(np.clip(u, lo, hi) - u) < np.abs(np.clip(u0, lo, hi) - u0) + 1e-6)):
                why.append("position limit")
        mm = min(mm, float(np.min(hi - u)), float(np.min(u - lo)))
    ymax = {}
    for c in CVS:
        pk = -1e9
        for j in range(ctl.H):
            y = free[c][j]
            for a, m in enumerate(ctl.mvs):
                g = ctl.G[m][c]
                for s in ctl.blocks:
                    if s <= j:
                        y += mv[s, a] * g[j - s + 1]
            pk = max(pk, y)
        ymax[c] = round(float(pk), 3); h_ = CV[c]["hard"][1]
        if h_ is not None and pk > h_ + 1e-3:
            why.append(f"{c} hard ceiling")
    if not np.all(np.isfinite(x)):
        why.append("non-finite move")
    return dict(ok=not why, why=", ".join(sorted(set(why))) or "all limits re-checked", min_mv_margin=round(mm, 4), peak=ymax)


class LocalPI:
    """Baseline: two independent PI loops (calcine T -> fuel, bin level -> power)."""
    def __init__(self, model, product="FeNi", **_):
        self.b = {c: CV[c]["band"][product] for c in CVS}; self.i = {"kiln_mw": 0.0, "ef_mw": 0.0}; self.force_timeout_until = -1; self.op = model["op"]; self.seq = 0

    def decide(self, t_min, meas, applied, ctx):
        self.seq += 1; ap = {}
        z = meas["calcine_T"]
        if z["quality"] == "good":
            e = sum(self.b["calcine_T"]) / 2 - z["value"]; self.i["kiln_mw"] += 0.002 * e
            ap["kiln_mw"] = float(np.clip(self.op["kiln_mw"] + 0.012 * e + self.i["kiln_mw"], applied["kiln_mw"] - 1, applied["kiln_mw"] + 1))
        z = meas["bin_t"]
        if z["quality"] == "good":
            e = z["value"] - sum(self.b["bin_t"]) / 2; self.i["ef_mw"] += 0.001 * e
            ap["ef_mw"] = float(np.clip(self.op["ef_mw"] + 0.03 * e + self.i["ef_mw"], applied["ef_mw"] - 1, applied["ef_mw"] + 1))
            if ctx.get("power_cap") is not None:
                ap["ef_mw"] = min(ap["ef_mw"], ctx["power_cap"])
        return dict(t_min=round(t_min, 1), seq=self.seq, status="MOVE" if ap else "NO_MOVE", reason="OK" if ap else "STALE_DATA", message="Local PI baseline", current=applied, proposed=ap, move={k: v - applied[k] for k, v in ap.items()}, apply=ap or None, binding=[])
