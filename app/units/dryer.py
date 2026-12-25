"""Rotary dryer: one mixed solids inventory, quasi-steady gas, heat-, contact- and humidity-limited evaporation."""
from __future__ import annotations
import math
import numpy as np
from ..domain.species import GAS, IX, MW, NS, T0, h, solve_T, SIGMA
from . import gas as G
from .kiln import _hg, Tg_from

W = IX["H2O_l"]; MWW = float(MW[W])


class DryerUnit:
    def __init__(self, c, tau_s=1500.0):
        self.c = c; self.tau = tau_s
        self.n = np.zeros(NS); self.H = 0.0; self.T = 335.0
        self.bias = 0.0; self.info = {}

    def step(self, dt, feed_n, feed_H, kgas, kgas_H, kgas_T, fuel_unit, fuel_unit_H, lhv_kg, o2_kg, Tamb, target=None,
             fuel_cap_kw=None, bias_on=True):
        c = self.c
        tgt = (c.moisture_out_pct if target is None else target) / 100
        dry_kg = float(feed_n @ MW) - feed_n[W] * MWW
        w_in = feed_n[W] * MWW
        want = dry_kg * tgt / (1 - tgt)
        need = max(w_in - want, 0.0)
        # current outlet moisture
        m = float(self.n @ MW); wat = self.n[W] * MWW
        mo = wat / m if m > 0 else tgt
        if bias_on:
            self.bias = float(np.clip(self.bias + dt * 0.0006 * (mo - tgt) * 1e5, -6000, 9000))
        hot = need * 2390.0 + (dry_kg * 0.95 + w_in * 4.19) * max(self.T - Tamb, 0) * 0.98
        Qd = max(hot + self.bias + 60000.0 * (mo - tgt), 0.0)
        # recycled kiln gas first, then the hot-gas generator
        avail = max(kgas_H - G.Hgas(kgas, self.T + 45), 0.0)
        share = min(c.recycle_offgas, Qd / 0.93 / avail) if avail > 1 else 0.0
        g = [x * share for x in kgas]; Hg = kgas_H * share
        rest = max(Qd / 0.93 - avail * share, 0.0)
        cap = c.hgg_max_mw * 1000 if fuel_cap_kw is None else min(c.hgg_max_mw * 1000, fuel_cap_kw)
        fuel_kw = min(rest / 0.80, cap)
        mf = fuel_kw / lhv_kg
        fuel_n = fuel_unit * mf; fuel_H = fuel_unit_H * mf
        air = 1.9 * o2_kg * mf / 0.21 + 0.10 * sum(g)              # dilution keeps inlet gas near 900 C
        g[G.N2] += 0.79 * air; g[G.O2] += 0.21 * air
        air_H = air * (0.79 * _hg(G.N2, Tamb) + 0.21 * _hg(G.O2, Tamb))
        Hg += air_H
        vm = fuel_n[IX["VM"]]
        for j, i in enumerate(GAS):
            g[j] += fuel_n[i]
        g[G.CO] += 2 * vm; g[G.CH4] += vm; g[G.H2] += 2 * vm; g[G.H2O] += fuel_n[W]
        g[G.SO2] += fuel_n[IX["S"]]; g[G.O2] -= fuel_n[IX["S"]]
        char = fuel_n[IX["C"]] + 2 * vm
        ash = fuel_n.copy(); ash[GAS] = 0
        for k in ("C", "VM", "S", "H2O_l"):
            ash[IX[k]] = 0
        ash_H = float(ash @ H25)
        Hg += fuel_H - ash_H
        char = G.burn(g, char)
        if char > 1e-9:                                            # starved generator: remaining char stays with ash
            ash[IX["C"]] += char; dH = char * G.CC[0] + char * (G.CC[1] * T0 + G.CC[2] * T0**2 - G.CC[3] / T0)
            ash_H += dH; Hg -= dH
        Tin = Tg_from(g, Hg, 700.0) if sum(g) > 0 else Tamb
        a0, a1, a2, a3 = G.collapse(g)
        cg = a1 + 2 * a2 * Tin
        eps = 1 - math.exp(-c.ua_kw_k / max(cg, 1e-6))
        Q = max(eps * (Hg - G.Hgas(g, self.T)), 0.0) if sum(g) > 0 else 0.0
        Ash = math.pi * c.diameter_m * c.length_m
        Qls = 0.010 * Ash * max(0.45 * (self.T + min(Tin, 900)) - Tamb - 60, 0) * 0.35
        # solids
        out = dt / self.tau
        nout = self.n * out; Hout = self.H * out
        n1 = self.n - nout + feed_n * dt; H1 = self.H - Hout + feed_H * dt + (Q - Qls) * dt
        Tsat = 340.0
        exc = H1 - float(n1 @ h(Tsat))
        e = min(max(exc, 0.0) / 42500.0, n1[W])
        gt = sum(g)
        ysat = 0.80                                                 # practical humidity ceiling of the off-gas
        emax = max((ysat * gt - g[G.H2O]) / (1 - ysat), 0.0) * dt
        limit = "none"
        if e > emax:
            e = emax; limit = "gas humidity"
        if fuel_kw >= cap - 1 and mo > tgt + 0.005:
            limit = "heat"
        n1[W] -= e
        He = e * _hg(G.H2O, Tsat)
        H1 -= He
        self.n, self.H = n1, H1
        self.T = solve_T(n1, H1, self.T)
        Hg -= Q
        g[G.H2O] += e / dt; Hg += He / dt
        To = Tg_from(g, Hg, 400.0)
        # dust: 1% of dry solids to the return bin
        dust = nout * 0.01 / dt; dust_H = Hout * 0.01 / dt
        self.info = dict(moisture_out=100 * mo, evap_tph=e / dt * MWW * 3.6, hgg_mw=fuel_kw / 1000, recycle_share=share,
                         T_gas_in=Tin - 273.15, T_gas_out=To - 273.15, T_solid=self.T - 273.15, limit=limit,
                         Q_mw=Q / 1000, shortfall_pct=max(0.0, 100 * (mo - tgt)))
        return dict(out_n=nout * 0.99 / dt, out_H=Hout * 0.99 / dt, dust_n=dust, dust_H=dust_H, gas=g, gas_H=Hg, T_gas=To,
                    rest_gas=[x * (1 - share) for x in kgas], rest_H=kgas_H * (1 - share), air=air, air_H=air_H,
                    fuel_n=fuel_n, fuel_H=fuel_H, ash_n=ash, ash_H=ash_H, loss=Qls, fuel_kw=fuel_kw)


H25 = h(T0)
