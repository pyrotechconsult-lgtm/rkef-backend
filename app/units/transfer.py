"""Hot calcine transfer: true FIFO parcels (pure delay), cooling, oxygen-limited reoxidation, surge bin."""
from __future__ import annotations
from collections import deque
import numpy as np
from ..domain.reactions import S
from ..domain.species import H298, IX, MW, NS, h, solve_T

NOG = None
_reox = S("fe_reox"); _O2 = IX["O2"]; _N2 = IX["N2"]


class TransferUnit:
    def __init__(self, c, n_out: int):
        self.c = c
        self.q = deque()                       # [arrive_t, n, H, t_made]
        self.bin_n = np.zeros(NS); self.bin_H = 0.0; self.T_bin = 1000.0
        self.overflow_t = 0.0

    def push(self, t, dt, n, H, delay_s):
        t_arr = t + delay_s
        if self.q and t_arr < self.q[-1][0]:
            t_arr = self.q[-1][0]              # FIFO: a later lot never overtakes
        self.q.append([t_arr, n * dt, H * dt, t])

    def step(self, t, dt, Tamb, air_kg_s):
        loss = 0.0; q = self.q; gN = np.zeros(NS); gH = 0.0; aN = np.zeros(NS); aH = 0.0
        h_amb = h(Tamb)
        if q:
            N = np.array([p[1] for p in q]); Hh = np.array([p[2] for p in q])
            mt = N @ MW
            sens = Hh - N @ h_amb
            # share the transfer heat-loss coefficient over the material in transit
            kap = self.c.ua_kw_k * mt / max(mt.sum(), 1e-9) / np.maximum(mt * 1.05, 1e-9)
            d = np.maximum(sens, 0) * (1 - np.exp(-kap * dt))
            loss += float(d.sum())
            for p, x in zip(q, d):
                p[2] -= float(x)
            # reoxidation needs an oxygen source: declared air ingress only
            if air_kg_s > 0:
                o2 = air_kg_s * dt / 28.85 * 0.21; n2 = o2 * 79 / 21
                aN[_O2] = o2; aN[_N2] = n2; aH = o2 * float(h_amb[_O2]) + n2 * float(h_amb[_N2])
                p = q[-1]
                x = min(o2 / 3, p[1][IX["Fe"]] / 4 * 0.9)
                p[1] = p[1] + x * np.where(np.arange(NS) == _O2, 0, _reox)
                gN[_O2] = o2 - 3 * x; gN[_N2] = n2
                Tl = solve_T(p[1], p[2], 1000.0)
                gH = float(gN @ h(Tl)); p[2] += aH - gH
        arrived = 0.0
        while q and q[0][0] <= t + 1e-9:
            _, n, H, _ = q.popleft()
            self.bin_n = self.bin_n + n; self.bin_H += H; arrived += float(n @ MW)
        m = float(self.bin_n @ MW)
        if m > 1:
            s = self.bin_H - float(self.bin_n @ h_amb)
            d = max(s, 0) * (1 - np.exp(-0.25 * self.c.ua_kw_k * dt / (m * 1.05)))
            self.bin_H -= d; loss += d
            self.T_bin = solve_T(self.bin_n, self.bin_H, self.T_bin)
        return dict(loss_kJ=loss, gas_n=gN, gas_H=gH, air_n=aN, air_H=aH, arrived_kg=arrived)

    def draw(self, kg):
        m = float(self.bin_n @ MW)
        f = 0.0 if m <= 1e-6 else min(kg / m, 1.0)
        n, H = self.bin_n * f, self.bin_H * f
        self.bin_n = self.bin_n - n; self.bin_H -= H
        return n, H, f * m

    def transit_kg(self):
        return float(sum(p[1] @ MW for p in self.q))

    def inventory(self):
        n = self.bin_n.copy(); H = self.bin_H
        for p in self.q:
            n = n + p[1]; H += p[2]
        return n, H

    def arrivals(self, t, horizon_s, step_s=600):
        """Forecast arrival curve: tonnes, temperature, carbon by arrival slot."""
        slots = {}
        for ta, n, H, _ in self.q:
            k = int(max(ta - t, 0) // step_s)
            if ta - t <= horizon_s:
                a = slots.setdefault(k, [np.zeros(NS), 0.0]); a[0] = a[0] + n; a[1] += H
        out = []
        for k in sorted(slots):
            n, H = slots[k]; m = float(n @ MW)
            out.append(dict(min_from=k * step_s / 60, tonnes=m / 1000, T_C=solve_T(n, H) - 273.15,
                            C_pct=100 * n[IX["C"]] * 12.011 / m))
        return out
