"""Projected linear Kalman filter for weakly observed plant states, driven by the identified predictor's one-step residuals.

x = [heat shortfall MW, calcine offset degC, moisture bias %, slag offset degC, bin offset t, slag Ni offset %]
z = [calcine T, dryer generator duty, slag T, bin t, slag Ni, heat-balance residual] minus their model values.
"""
from __future__ import annotations
import numpy as np

NAMES = ["Kiln heat shortfall", "Calcine temperature offset", "Ore moisture bias", "Slag temperature offset", "Surge bin offset", "Slag Ni offset"]
UNITS = ["MW", "degC", "%", "degC", "t", "%"]
ZN = ["calcine_T", "hgg_mw", "slag_T", "bin_t", "s_Ni", "heat_resid"]
LO = np.array([-3, -200, -8, -100, -200, -0.3]); HI = np.array([8, 200, 8, 100, 200, 0.6])


class Observer:
    def __init__(self, kiln_gain=15.0, tau_min=120.0, ts=10.0, hgg_per_pct=1.0):
        a = np.exp(-ts / tau_min); as_ = np.exp(-ts / 600.0)
        self.F = np.array([[1, 0, 0, 0, 0, 0], [-(1 - a) * kiln_gain, a, -(1 - a) * 3.0, 0, 0, 0], [0, 0, 1, 0, 0, 0], [0, 0, 0, as_, 0, 0], [0, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 1.0]])
        self.Hm = np.array([[0, 1, 0, 0, 0, 0], [0, 0, hgg_per_pct, 0, 0, 0], [0, 0, 0, 1, 0, 0], [0, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 1], [1, 0, 0, 0, 0, 0]], float)
        self.Q = np.diag([0.10, 1.5, 0.10, 2.0, 1.0, 0.004]) ** 2; self.R = np.diag([5, 0.3, 6, 1.5, 0.008, 0.35]) ** 2
        self.x = np.zeros(6); self.P = np.diag([1.5, 20, 1.5, 15, 10, 0.05]) ** 2; self.nis = []; self.warm = 6; self.k = 0; self.resets = 0

    def observability(self, idx=None):
        H = self.Hm if idx is None else self.Hm[idx]
        O = np.vstack([H @ np.linalg.matrix_power(self.F, i) for i in range(6)]); s = np.linalg.svd(O, compute_uv=False)
        rk = int((s > 1e-8 * s[0]).sum()) if s[0] > 0 else 0
        null = np.linalg.svd(O)[2][rk:]
        obs = [bool(np.all(np.abs(null[:, i]) < 1e-8)) if null.size else True for i in range(6)]
        return dict(rank=rk, states=6, observable=dict(zip(NAMES, obs)), condition=float(s[0] / max(s[-1], 1e-30)))

    def step(self, z: dict):
        """z: tag -> deviation from the model value, None where missing."""
        self.k += 1
        self.x = self.F @ self.x; self.P = self.F @ self.P @ self.F.T + self.Q
        idx = [i for i, n in enumerate(ZN) if z.get(n) is not None]; innov = {}
        if idx:
            H = self.Hm[idx]; v = np.array([z[ZN[i]] for i in idx]) - H @ self.x; S = H @ self.P @ H.T + self.R[np.ix_(idx, idx)]
            Si = np.linalg.inv(S); nis = float(v @ Si @ v) / len(idx); self.nis = (self.nis + [nis])[-24:]
            innov = {ZN[i]: float(v[j] / np.sqrt(S[j, j])) for j, i in enumerate(idx)}
            if nis > 60:                                             # gross event: reset with explicit warm-up
                self.P = self.P + np.diag([1.5, 40, 1.5, 30, 30, 0.1]) ** 2; self.warm = 3; self.resets += 1
                S = H @ self.P @ H.T + self.R[np.ix_(idx, idx)]; Si = np.linalg.inv(S)
            K = self.P @ H.T @ Si; self.x = np.clip(self.x + K @ v, LO, HI); I_ = np.eye(6) - K @ H
            self.P = I_ @ self.P @ I_.T + K @ self.R[np.ix_(idx, idx)] @ K.T
        self.warm = max(self.warm - 1, 0)
        return dict(x=self.x.tolist(), sd=np.sqrt(np.diag(self.P)).tolist(), innovation=innov, nis=float(np.mean(self.nis)) if self.nis else None, warming_up=self.warm > 0, resets=self.resets, used=[ZN[i] for i in idx])


def replay_observer(times, series, model, seed=1, n_kilns=1, n_furnaces=1) -> dict:
    """Run the filter over a finished run, in time order, using noisy tags only."""
    from ..control.mpc import MPC
    from ..engine.run import Instruments
    from ..control.identify import CVS
    ins = Instruments(seed); ob = Observer(kiln_gain=float(np.mean(model["G"]["kiln_mw"]["calcine_T"][-6:])))
    c = MPC(model, model["product"]); out = []; hg0 = None; used = {}; mod = {q: [] for q in ("calcine_T", "slag_T", "bin_t", "s_Ni")}
    for i, t in enumerate(times):
        tr = {k: series[k][i] for k in ins.NOISE}
        ins.scan(t, tr); m = ins.read(t)
        ap = dict(kiln_mw=series["kiln_mw_sp"][i], ef_mw=series["ef_mw"][i], carbon_tph=series["carbon_tph"][i], wet_tph=series["wet_tph"][i])
        ap["kiln_mw"] /= n_kilns; ap["carbon_tph"] /= n_kilns; ap["wet_tph"] /= n_kilns; ap["ef_mw"] /= n_furnaces
        for q in ap:
            ref = model["op"][q] if c.ulast is None else c.ulast[q]
            if abs(ap[q] - ref) > 1e-6:
                c.uh[q].append((i, ap[q] - ref))
        c.ulast = ap
        z = {}
        for q in ("calcine_T", "slag_T", "bin_t", "s_Ni"):
            mod[q].append(c._now(q, i))
        for q in ("calcine_T", "bin_t"):
            z[q] = m[q]["value"] - mod[q][-1] if m[q]["quality"] == "good" and m[q]["value"] is not None else None
        for q in ("slag_T", "s_Ni"):                              # each sample is used once, on release, against the model value at its own sampling time
            ts = m[q]["sampled"]; new = m[q]["quality"] == "good" and ts is not None and ts != used.get(q)
            z[q] = m[q]["value"] - mod[q][min(np.searchsorted(times, ts), i)] if new else None
            if new:
                used[q] = ts
        if m["hgg_mw"]["value"] is not None:
            hg0 = m["hgg_mw"]["value"] if hg0 is None else hg0
            z["hgg_mw"] = m["hgg_mw"]["value"] - hg0
        hr = m["heat_resid"]; new = hr["quality"] == "good" and hr["sampled"] is not None and hr["sampled"] != used.get("hr")
        z["heat_resid"] = hr["value"] if new else None
        if new:
            used["hr"] = hr["sampled"]
        out.append(ob.step(z))
    return dict(times=times, names=NAMES, units=UNITS, x=[[o["x"][j] for o in out] for j in range(6)], sd=[[o["sd"][j] for o in out] for j in range(6)], nis=[o["nis"] for o in out],
                innovation={n: [o["innovation"].get(n) for o in out] for n in ZN}, warming=[o["warming_up"] for o in out], observability=ob.observability(), without_calcine_T=ob.observability([1, 2, 3, 4]))
