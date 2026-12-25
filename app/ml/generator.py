"""SEPARATE synthetic plant-mismatch generator. The learner never imports this file; labels reach it only through noisy metering.

Hidden truth: heat fired but not delivered to the kiln (seal wear, wet coal, wet conveyors, wind-driven false air)."""
from __future__ import annotations
import math
import numpy as np


def make_weather(seed: int, hours: float, season: float = 0.5):
    rng = np.random.default_rng(seed); ev = []
    t = -20.0
    while t < hours + 12:
        t += rng.exponential(16 - 9 * season); ev.append((t, rng.uniform(1.0, 6.0), rng.gamma(2.0, 5 + 7 * season)))
    ph = rng.uniform(0, 24); wb = rng.uniform(1.5, 4)
    def w(th):
        r = sum(q * math.sin(math.pi * (th - a) / d) ** 0.7 for a, d, q in ev if a < th < a + d)
        return dict(rain=float(min(r, 60)), wind=float(max(0.2, wb + 1.5 * math.sin(2 * math.pi * (th - ph) / 24) + 0.04 * r)), ambient=float(28 + 3.5 * math.sin(2 * math.pi * (th - 9) / 24) - 0.06 * r))
    return w


def hidden_shortfall(w, day0: float, seed: int):
    """r(t) MW, with its own wetting memory (2-reservoir, not the learner's filter) and slow AR noise."""
    rng = np.random.default_rng(seed + 999); n = 4000; dt = 0.25; f1 = f2 = ar = 0.0; out = np.zeros(n)
    t0 = -24.0
    for i in range(n):
        th = t0 + i * dt
        if th > 170:
            out[i:] = out[i - 1]; break
        q = w(th); f1 += dt / 1.2 * (q["rain"] - f1); f2 += dt / 3.5 * (f1 - f2)
        ar += -dt / 5 * ar + 0.10 * math.sqrt(dt) * rng.standard_normal()
        day = day0 + th / 24
        out[i] = 0.1 + 1.1 * (day / 300) ** 1.5 + 3.4 * (1 - math.exp(-f2 / 11)) + 0.10 * max(q["wind"] - 4, 0) + ar
    return lambda th: float(np.interp(th, t0 + np.arange(n) * dt, out))


def weather_with_truth(seed, hours, season, day0):
    w = make_weather(seed, hours, season); r = hidden_shortfall(w, day0, seed)
    def f(th):
        d = w(th); d["short_mw"] = r(th); return d
    return w, f, r
