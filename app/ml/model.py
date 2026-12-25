"""Runtime residual model (ridge trend + boosted-tree correction): numpy evaluation of an exported tree ensemble (JSON, digest-checked, no pickles) plus gates."""
from __future__ import annotations
import hashlib
import json
import os
import numpy as np
from .features import FEATURES, row

PATH = os.path.join(os.path.dirname(__file__), "..", "..", "config", "models", "residual_heat_v1.json")


def digest(d: dict) -> str:
    return hashlib.sha256(json.dumps({k: d[k] for k in ("trees", "init", "lr", "features", "ridge")}, sort_keys=True).encode()).hexdigest()


class ResidualModel:
    def __init__(self, d: dict):
        if d.get("schema") != "rkef-residual-1" or d["features"] != FEATURES:
            raise ValueError("incompatible residual model artifact")
        if digest(d) != d["digest"]:
            raise ValueError("residual model digest mismatch: artifact refused")
        self.d = d; self.mu = np.array(d["ridge"]["mean"]); self.sd = np.array(d["ridge"]["sd"]); self.w = np.array(d["ridge"]["w"])
        self.Sinv = np.array(d["support"]["precision"]); self.lim = d["support"]["d2_limit"]; self.lo = np.array(d["support"]["lo"]); self.hi = np.array(d["support"]["hi"])
        self.T = [tuple(np.array(t[k]) for k in ("f", "t", "l", "r", "v")) for t in d["trees"]]

    def predict(self, X):
        X = np.atleast_2d(np.array(X, float)); y = self.ridge(X) + self.d["init"]      # linear trend + tree correction
        for f, th, l, r, v in self.T:
            i = np.zeros(len(X), int)
            for _ in range(8):
                leaf = l[i] < 0
                if leaf.all():
                    break
                go = X[np.arange(len(X)), np.maximum(f[i], 0)] <= th[i]
                i = np.where(leaf, i, np.where(go, l[i], r[i]))
            y += self.d["lr"] * v[i]
        return y

    def ridge(self, X):
        X = np.atleast_2d(np.array(X, float)); return (X - self.mu) / self.sd @ self.w + self.d["ridge"]["b"]

    def support(self, X):
        X = np.atleast_2d(np.array(X, float)); z = (X - self.mu) / self.sd; d2 = np.einsum("ij,jk,ik->i", z, self.Sinv, z)
        inr = ((X >= self.lo) & (X <= self.hi)).all(1)
        return d2, inr & (d2 <= self.lim)

    def half_width(self, h):
        hs = sorted(float(k) for k in self.d["conformal"]["q90"]); return float(np.interp(h, hs, [self.d["conformal"]["q90"][f"{q:g}"] for q in hs]))


def load(path=PATH):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return ResidualModel(json.load(f))


class HybridForecaster:
    """Gated correction for the controller: anticipated change of heat shortfall over the horizon, bounded, applied once in the heat balance."""
    MAXD = 4.0

    def __init__(self, model: ResidualModel, campaign_day=60.0):
        self.m = model; self.day = campaign_day; self.hist = []; self.seen = set(); self.pred = {}

    def forecast(self, t_min, meas, applied, ctx, H, ts):
        off = lambda why: dict(active=False, reason=why, delta_mw=[0.0] * H, now_mw=None, ahead_mw=None, half_width_mw=None)
        z = meas.get("heat_resid", {}); w = ctx["weather"]; t = t_min / 60
        if z.get("value") is None or z.get("quality") != "good":
            return off("MISSING_RESIDUAL: no released heat-balance residual")
        mo = ctx.get("moisture") or 32.0; day = self.day + t / 24; bw = meas["burner_mw"]["value"]
        if bw is None:
            return off("MISSING_FEATURE: burner duty")
        n_k = ctx.get("n_kilns", 1); bw /= n_k; last = z["value"] / n_k
        ts_ = z["sampled"]
        if ts_ not in self.seen:                                      # score yesterday's forecasts against the newly released value
            self.seen.add(ts_)
            k = round(ts_ / 60)
            if k in self.pred:
                p, base = self.pred[k]; self.hist.append((abs(p - last), abs(base - last))); self.hist = self.hist[-8:]
        X = np.array([row(w, t, h * ts / 60, day, last, bw, mo) for h in range(0, H + 1)])
        d2, ok = self.m.support(X)
        if ok.mean() < 0.7:
            return off(f"OUT_OF_SUPPORT: {100 * ok.mean():.0f}% of the horizon inside the training support")
        y = self.m.predict(X)
        self.pred[round(t + 1)] = (float(y[min(6, H)]), last)
        if len(self.hist) >= 4:
            a, b = np.mean([q[0] for q in self.hist]), np.mean([q[1] for q in self.hist])
            if a > 1.4 * b and a > 0.6:
                return off(f"DRIFT: rolling error {a:.2f} MW is worse than persistence {b:.2f} MW")
        hw = self.m.half_width(min(H * ts / 60, 6))
        d = np.clip(y[1:] - y[0], -self.MAXD, self.MAXD)
        d = np.where(ok[1:], d, 0.0)
        return dict(active=True, reason="OK", delta_mw=(d * n_k).tolist(), now_mw=round(float(y[0]) * n_k, 3), ahead_mw=round(float(y[min(18, H)]) * n_k, 3), half_width_mw=round(hw, 3))
