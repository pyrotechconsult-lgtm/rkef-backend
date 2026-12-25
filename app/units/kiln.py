"""Countercurrent rotary kiln: finite-volume bed + quasi-steady gas + multi-node wall.

State: n (cells x species) kmol, H (cells) kJ total enthalpy, Tw (cells x 5) K wall nodes.
Cell 0 = feed end, cell N-1 = discharge (burner) end. The bed advects forward, the gas marches back.
"""
from __future__ import annotations
import numpy as np
from ..config import Kiln as KilnCfg
from ..domain.properties import REFRACTORY, k_ref
from ..domain.reactions import K, RX, S, dH
from ..domain.species import GAS, HC, IX, MW, NS, SIGMA, T0, h, solve_T
from . import gas as G

I = IX
RG = 8.314462618
_T = np.arange(250.0, 2300.0, 5.0)


def _tab(name):
    k = np.array([K(name, t) for t in _T])
    return 1 / (1 + k)


YEQ = {n: _tab(n) for n in ("hem_mag_CO", "mag_wus_CO", "wus_fe_CO", "nio_CO", "coo_CO")}
_kb = np.array([min(K("boudouard", t), 1e6) for t in _T])
YB = (-_kb + np.sqrt(_kb * _kb + 4 * _kb)) / 2
_kcal = np.array([K("calcite", t) for t in _T])
_kmgs = np.array([K("magnesite", t) for t in _T])
SV = {n: S(n) for n in RX}
_phi = np.linspace(1e-4, np.pi - 1e-4, 800)
_fill = (_phi - np.sin(_phi) * np.cos(_phi)) / np.pi

KIN = {  # k0 1/s, Ea kJ/kmol. Calibrated so the reference calcine meets published targets (80-85 % Fe(III) reduced, 15-25 % Ni metallised) on 24 cells; not plant constants
    "goethite": (8.7e7, 120e3), "serpentine": (9.2e8, 200e3), "calcite": (3.6e6, 190e3), "magnesite": (4.0e7, 170e3),
    "devol": (4.0e3, 74e3), "gasif": (1.2e6, 218e3),
    "hem_mag_CO": (2.9e3, 95e3), "mag_wus_CO": (7.6e2, 90e3), "wus_fe_CO": (3.0e1, 125e3),
    "nio_CO": (1.43e1, 88e3), "coo_CO": (0.8e1, 88e3),
}
RED = [("hem_mag_CO", "Fe2O3", 3), ("mag_wus_CO", "Fe3O4", 1), ("nio_CO", "NiO", 1), ("coo_CO", "CoO", 1), ("wus_fe_CO", "FeO", 1)]
GXR = 0.06             # share of gasification exchanged with the freeboard (synthetic)
KBURN = 6.0e-4          # kmol/m2/s per mole fraction O2, gas-film limited burn-off at the bed surface (synthetic)
FAM = ["Drying", "Dehydroxylation", "Flux calcination", "Volatile release", "Carbon gasification", "Iron reduction", "Ni/Co reduction", "Carbon burn-off"]


class KilnUnit:
    def __init__(self, c: KilnCfg, wet_kg_s: float):
        self.c = c
        self.N = N = c.cells
        self.dx = c.length_m / N
        self.x = (np.arange(N) + 0.5) * self.dx
        self.n = np.zeros((N, NS)); self.H = np.zeros(N); self.T = np.full(N, 600.0)
        self.Tw = np.tile(np.array([900.0, 850, 750, 550, 480]), (N, 1))
        self.Tg = np.linspace(550, 1500, N)
        self.y = np.full(N, 0.3)
        self.yfb = np.zeros(N); self.po2 = np.full(N, 0.02)
        self.loss_mult = np.ones(N); self.kc = 1.0
        self.ring_m = c.ring_m
        self.gas_prof = np.zeros((N, G.NG))
        self.rq = np.zeros((len(FAM), N))
        self._geom()
        self.first = True

    # ------------------------------------------------------------ geometry
    def _geom(self):
        c = self.c
        ring = self.ring_m * np.exp(-((self.x / c.length_m - c.ring_x) / 0.05) ** 2)
        self.ring = ring
        self.Di0 = c.shell_d_m - 2 * (c.shell_m + c.brick_m + c.insul_m)
        self.Di = self.Di0 - 2 * ring
        self.A = np.pi * self.Di**2 / 4
        self.Aw = np.pi * self.Di * self.dx
        self.Ash = np.pi * c.shell_d_m * self.dx
        # wall nodes: brick 0.2/0.3/0.5, insulation, shell
        fr = np.array([0.2, 0.3, 0.5]) * c.brick_m
        self.wall_t = np.array([*fr, max(c.insul_m, 1e-3), c.shell_m])
        rb, ri = REFRACTORY[c.brick], REFRACTORY[c.insul]
        rho = np.array([rb["rho"]] * 3 + [ri["rho"], 7850.0]); cp = np.array([rb["cp"]] * 3 + [ri["cp"], 0.55])
        r_in = self.Di0 / 2; r = r_in + np.cumsum(self.wall_t) - self.wall_t / 2
        self.node_area = 2 * np.pi * r * self.dx
        self.Cw = rho * cp * self.wall_t * self.node_area      # kJ/K per cell-node

    def residence_s(self, rpm):
        c = self.c     # US Bureau of Mines form; t[min] = 1.77 sqrt(theta) L /(S D N)
        return 60 * 1.77 * np.sqrt(c.repose_deg) * self.dx / (c.slope_deg * self.Di * max(rpm, 0.05))

    # ------------------------------------------------------------ step
    def step(self, dt, feed_n, feed_H, fuel_n, fuel_H, stoich_air, rpm, Tamb, wind=2.0, rain=0.0,
             leak_mult=1.0, warm=False):
        c, N = self.c, self.N
        n = self.n
        ktab = HC
        # bed temperature from enthalpy (vectorised Newton)
        kk = n @ ktab
        T = self.T
        ok = kk[:, 1] > 1e-6
        for _ in range(3):
            f = kk[:, 0] + T * (kk[:, 1] + T * kk[:, 2]) - kk[:, 3] / T - self.H
            d = kk[:, 1] + 2 * kk[:, 2] * T + kk[:, 3] / (T * T)
            T = np.where(ok, np.clip(T - f / np.where(ok, d, 1), 250, 1900), T)
        self.T = T
        m = n @ MW
        fill = np.clip(m / (c.bed_density * self.dx * self.A), 1e-5, 0.6)
        self.fill = fill
        phi = np.interp(fill, _fill, _phi)
        Ab = self.Di * np.sin(phi) * self.dx               # exposed bed chord area
        Acov = self.Di * phi * self.dx                      # covered wall
        Aex = self.Aw - Acov
        tau = self.residence_s(rpm)
        self.tau = tau
        out = dt / tau
        out = np.minimum(out, 0.5)
        # ------------------------------------ bed reactions on the material that stays
        w = n * (1 - out[:, None])
        dG = np.zeros((N, G.NG)); rq = self.rq; rq[:] = 0
        Hgasout = np.zeros(N)
        idx = np.clip((T - 250.0) / 5.0, 0, len(_T) - 1.001); i0 = idx.astype(int); fr = idx - i0
        lk = lambda tab: tab[i0] * (1 - fr) + tab[i0 + 1] * fr
        kin = lambda nm: KIN[nm][0] * np.exp(-KIN[nm][1] / (RG * T))
        # 1 drying: evaporate the enthalpy excess above the saturation temperature
        Tsat = 366.0
        Hs = kk[:, 0] + Tsat * (kk[:, 1] + Tsat * kk[:, 2]) - kk[:, 3] / Tsat
        ex = np.where(T > Tsat, self.H - Hs, 0.0) * (1 - out)
        e = np.minimum(np.maximum(ex, 0) / 40900.0 * (1 - np.exp(-dt / 90.0)), w[:, I["H2O_l"]])
        w[:, I["H2O_l"]] -= e; dG[:, G.H2O] += e
        # 2 thermal decompositions
        size = 1 - 0.55 * getattr(self, "coarse", 0.25)
        def dec(nm, key, nu, drive=1.0):
            x = w[:, I[key]] * (1 - np.exp(-kin(nm) * size * drive * dt)) / nu
            w[:] += x[:, None] * _nogas(nm)
            return x
        xg = dec("goethite", "FeOOH", 2); dG[:, G.H2O] += xg
        xs = dec("serpentine", "SERP", 1); dG[:, G.H2O] += 2 * xs
        pco2 = self.gas_prof[:, G.CO2] / np.maximum(self.gas_prof.sum(1), 1e-9)
        xc = dec("calcite", "CaCO3", 1, np.clip(1 - pco2 / np.maximum(lk(_kcal), 1e-12), 0, 1)); dG[:, G.CO2] += xc
        xm = dec("magnesite", "MgCO3", 1, np.clip(1 - pco2 / np.maximum(lk(_kmgs), 1e-12), 0, 1)); dG[:, G.CO2] += xm
        xv = dec("devol", "VM", 1); 
        # 3 carbon gasification / CO reduction network: pore-gas CO fraction from a CO balance
        kg = kin("gasif") * self.kc * c.carbon_reactivity
        yb = lk(YB)
        nC = w[:, I["C"]]
        rg0 = nC * (1 - np.exp(-kg * dt)) / dt
        ks, ye, avail = [], [], []
        host = getattr(self, "ni_sil", 0.75)
        for nm, key, nu in RED:
            f = size * ((1 - 0.72 * host) if key in ("NiO", "CoO") else 1.0)
            k = w[:, I[key]] / nu * (1 - np.exp(-kin(nm) * f * dt)) / dt
            ks.append(k); ye.append(lk(YEQ[nm]))
        y = self.y
        Gx = GXR * rg0 + 2e-6 * Ab                        # pore/freeboard exchange, kmol/s
        yfb = self.yfb
        for _ in range(6):
            a = np.clip((yb - y) / np.maximum(yb, 1e-3), 0, 1); rg = rg0 * a
            F = rg * (2 - y) - Gx * (y - yfb); dF = -rg0 / np.maximum(yb, 1e-3) * (a > 0) * (2 - y) - rg - Gx
            for k, yq in zip(ks, ye):
                dr = y - yq
                pos = dr > 0
                F = F - k * dr * pos; dF = dF - k * pos
            y = np.clip(y - F / (dF - 1e-12), 0.0, 0.999)
        self.y = y
        a = np.clip((yb - y) / np.maximum(yb, 1e-3), 0, 1)
        xgf = np.minimum(rg0 * a * dt, 0.95 * nC)
        w[:, I["C"]] -= xgf
        ncog = 2 * xgf; nco2g = -xgf
        # H2 from volatiles reduces a declared share of higher iron oxide / NiO
        h2u = 0.25 * 2 * xv
        x = np.minimum(h2u * 0.7, w[:, I["Fe2O3"]] / 3); w += x[:, None] * _nogas("hem_mag_H2"); h2x = x
        x = np.minimum(h2u * 0.1, w[:, I["NiO"]]); w += x[:, None] * _nogas("nio_H2"); h2x = h2x + x
        dG[:, G.H2] += 2 * xv - h2x; dG[:, G.H2O] += h2x
        dG[:, G.CH4] += xv; ncog = ncog + 2 * xv
        xr = []
        co_av = np.maximum(ncog, 0) + 1e-15
        for (nm, key, nu), k, yq in zip(RED, ks, ye):
            x = np.maximum(k * np.maximum(y - yq, 0) * dt, 0)
            x = np.minimum(x, w[:, I[key]] / nu)
            xr.append(x)
        tot = sum(xr); sc = np.minimum(1.0, 0.999 * co_av / np.maximum(tot, 1e-15))
        for (nm, key, nu), x in zip(RED, xr):
            x = x * sc
            w += x[:, None] * _nogas(nm)
            ncog = ncog - x; nco2g = nco2g + x
        # numerical guard: CO2 consumed by gasification must exist; missing CO2 comes from CO pore stock
        neg = np.minimum(nco2g, 0)
        if neg.any():                                      # undo the unsupported gasification extent
            back = -neg
            w[:, I["C"]] += back; ncog = ncog - 2 * back; nco2g = nco2g + back; xgf = xgf - back
        dG[:, G.CO] += ncog; dG[:, G.CO2] += nco2g
        # 4 bed-surface carbon oxidation by freeboard O2 (gas-film mass transfer)
        xo = np.minimum(KBURN * Ab * self.po2 * dt * np.clip((T - 700) / 200, 0, 1), 0.2 * w[:, I["C"]])
        w[:, I["C"]] -= xo; dG[:, G.CO2] += xo; dG[:, G.O2] -= xo
        # 5 organic sulphur burn-off
        so = w[:, I["S"]] * (1 - np.exp(-4e-5 * dt * np.clip((T - 700) / 300, 0, 1)))
        w[:, I["S"]] -= so; dG[:, G.SO2] += so; dG[:, G.O2] -= so
        # reaction duties for display only (already inside total enthalpy): MJ/kmol x kmol/s = MW per cell
        rq[0] = e * 44.0 / dt; rq[1] = (xg * 60 + xs * 130) / dt; rq[2] = (xc * 170 + xm * 100) / dt
        rq[3] = xv * _dhv / dt; rq[4] = xgf * 171 / dt
        rq[5] = (xr[0] * -35 + xr[1] * 22 + xr[4] * -17) * sc / dt; rq[6] = (xr[2] + xr[3]) * sc * -46 / dt; rq[7] = -xo * 394 / dt
        # gas leaves the bed at bed temperature; O2 enters it at previous gas temperature
        gH = np.stack([HC[i, 0] + T * (HC[i, 1] + T * HC[i, 2]) - HC[i, 3] / T for i in GAS], 1)
        o2in = -np.minimum(dG[:, G.O2], 0)
        gHo2 = HC[GAS[1], 0] + self.Tg * (HC[GAS[1], 1] + self.Tg * HC[GAS[1], 2]) - HC[GAS[1], 3] / self.Tg
        Hrel = (dG * gH).sum(1) - o2in * (gHo2 - gH[:, 1])       # kJ released bed -> gas
        # ------------------------------------ gas march
        fr_f = np.exp(-(c.length_m - self.x) / (c.flame_frac * c.length_m / 1.6)); fr_f /= fr_f.sum()
        fl = [fuel_n[i] for i in GAS]
        C_f = fuel_n[I["C"]]; VMf = fuel_n[I["VM"]]; Sf = fuel_n[I["S"]]; Wf = fuel_n[I["H2O_l"]]
        fl[G.CO] += 2 * VMf; fl[G.CH4] += VMf; fl[G.H2] += 2 * VMf; C_f += 2 * VMf
        fl[G.H2O] += Wf; fl[G.SO2] += Sf
        air = c.excess_air * stoich_air / 0.21 + c.leak_hood_kg_s * leak_mult / 28.85
        Ta = c.secondary_air_C + 273.15; po_in = 0.21
        g = [0.0] * G.NG
        g[G.N2] = 0.79 * air; g[G.O2] = 0.21 * air - Sf
        Hg = 0.79 * air * _hg(G.N2, Ta) + 0.21 * air * _hg(G.O2, Ta)
        # ash part of the fuel: 70% drops into the bed in the flame zone, 30% leaves with dust
        ash = fuel_n.copy(); ash[GAS] = 0
        for k in ("C", "VM", "S", "H2O_l"):
            ash[I[k]] = 0
        ash_H = float(ash @ H25)
        volO2 = (6 * xv + xgf * 0.0) / dt
        sh = np.where((self.x > 0.25 * c.length_m) & (self.x < 0.85 * c.length_m), 1.0, 0.0)
        vtot = float(volO2.sum())
        shair = c.shell_air_share * vtot / 0.21 * sh / sh.sum()
        Tb = T; Tw0 = self.Tw[:, 0]
        Q_gb = np.zeros(N); Q_gw = np.zeros(N); epsg = np.zeros(N)
        Dh = self.Di; drop = np.zeros(N); ch = 0.0
        dGr = dG / dt; Hrel_s = Hrel / dt
        fcomb = (fuel_H - ash_H)
        Tg = self.Tg; prof = self.gas_prof
        zone_lift = np.where(self.x < 0.35 * c.length_m, c.lifter_factor, 1.0)
        for j in range(N - 1, -1, -1):
            f = float(fr_f[j]); row = dGr[j]
            for i in range(G.NG):
                g[i] += float(row[i]) + fl[i] * f
            sa = float(shair[j])
            g[G.N2] += 0.79 * sa; g[G.O2] += 0.21 * sa
            ch += C_f * f
            Hg += float(Hrel_s[j]) + fcomb * f + sa * (0.79 * _hg(G.N2, Tamb) + 0.21 * _hg(G.O2, Tamb))
            ch = G.burn(g, ch)
            if ch > 0 and j < N - 2:                      # unburnt char falls to the bed
                d = 0.5 * ch; ch -= d; drop[j] = d
            tm = float(Tg[j]); gm = sum(x * mw for x, mw in zip(g, G.GMW)); gt = sum(g)
            Gf = gm * 3600 / float(self.A[j] * (1 - fill[j]))
            hc = c.conv_coef * 1e-3 * Gf**0.62 * float(zone_lift[j]); hw = 6.0e-5 * Gf**0.67
            L = 0.9 * float(Dh[j]); pw = (g[G.H2O] + g[G.CO2]) / gt
            eg = 1 - np.exp(-(0.55 * pw + 0.10 + 0.12 * f * N / 4) * L)
            epsg[j] = eg
            ab, aw = float(Ab[j]), float(Aex[j]); tb, tw = float(Tb[j]), float(Tw0[j])
            rb = SIGMA * eg * 0.92 * ab; rw = SIGMA * eg * 0.9 * aw
            a0, a1, a2, a3 = G.collapse(g, ch)
            tb4, tw4 = tb**4, tw**4
            # enthalpy carried by falling char is assigned to the bed at gas temperature
            dc = float(drop[j])
            for _ in range(5):
                t3 = tm**3
                qb = hc * ab * (tm - tb) + rb * (t3 * tm - tb4); qw = hw * aw * (tm - tw) + rw * (t3 * tm - tw4)
                hd = dc * (G.CC[0] + tm * (G.CC[1] + tm * G.CC[2]) - G.CC[3] / tm) if dc else 0.0
                F = a0 + tm * (a1 + tm * a2) - a3 / tm + qb + qw + hd - Hg
                dF = a1 + 2 * a2 * tm + hc * ab + hw * aw + 4 * t3 * (rb + rw)
                st = F / dF; tm = min(max(tm - st, 300.0), 2600.0)
                if abs(st) < 0.01:
                    break
            t3 = tm**3
            qb = hc * ab * (tm - tb) + rb * (t3 * tm - tb4); qw = hw * aw * (tm - tw) + rw * (t3 * tm - tw4)
            hd = dc * (G.CC[0] + tm * (G.CC[1] + tm * G.CC[2]) - G.CC[3] / tm) if dc else 0.0
            Hg -= qb + qw + hd
            Q_gb[j] = qb + hd; Q_gw[j] = qw; Tg[j] = tm; prof[j] = g
        self.char_loss = ch                              # char leaving with the off-gas
        gt = prof.sum(1)
        po = np.clip(prof[:, G.O2] / gt, 0, 0.21)
        self.po2 = 0.5 * (po + np.append(po[1:], po_in))                    # cell mean of inlet and outlet, second order in dx
        cc = prof[:, G.CO] + prof[:, G.CO2]; self.yfb = np.where(cc > 0, prof[:, G.CO] / np.maximum(cc, 1e-12), 0)
        # feed-end leakage
        la = c.leak_feed_kg_s * leak_mult / 28.85
        g[G.N2] += 0.79 * la; g[G.O2] += 0.21 * la; Hg += la * (0.79 * _hg(G.N2, Tamb) + 0.21 * _hg(G.O2, Tamb))
        # ------------------------------------ wall
        Qwb = SIGMA * (1 - epsg) * 0.72 * Ab * (Tw0**4 - Tb**4) + 0.09 * np.sqrt(max(rpm, 0.05)) * Acov * (Tw0 - Tb)
        Tw = self.Tw
        kb = k_ref(c.brick, Tw[:, :3] - 273.15); ki = k_ref(c.insul, Tw[:, 3] - 273.15)
        th = self.wall_t; ar = self.node_area
        R = np.empty((N, 4))
        R[:, 0] = (th[0] / 2 / kb[:, 0] + th[1] / 2 / kb[:, 1]) / ((ar[0] + ar[1]) / 2) + self.ring / 0.0012 / ar[0]
        R[:, 1] = (th[1] / 2 / kb[:, 1] + th[2] / 2 / kb[:, 2]) / ((ar[1] + ar[2]) / 2)
        R[:, 2] = (th[2] / 2 / kb[:, 2] + (th[3] / 2 / ki if c.insul_m > 0 else 0)) / ((ar[2] + ar[3]) / 2)
        R[:, 3] = ((th[3] / 2 / ki if c.insul_m > 0 else 0) + th[4] / 2 / 0.040 + 0.02) / ((ar[3] + ar[4]) / 2)
        Ts = Tw[:, 4]
        hx = (5.0 + 4.0 * wind + 1.2 * np.maximum(Ts - Tamb, 0) ** 0.33) / 1000
        Qsh = self.loss_mult * self.Ash * (hx * (Ts - Tamb) + 0.85 * SIGMA * (Ts**4 - Tamb**4) + rain * 0.012 * np.clip((Ts - 330) / 60, 0, 1))
        q = (Tw[:, :4] - Tw[:, 1:]) / R
        if warm:                                          # quasi-steady wall for initialisation only
            hs = self.Ash * (hx + 0.85 * SIGMA * (Ts**2 + Tamb**2) * (Ts + Tamb)) * self.loss_mult
            Rt = R.sum(1) + 1 / hs
            G0 = SIGMA * 4 * Tw0**3 * (epsg * Aex + (1 - epsg) * Ab) * 0.85 + 0.09 * np.sqrt(max(rpm, 0.05)) * Acov + 1 / Rt
            t0 = Tw0 + np.clip(0.7 * (Q_gw - Qwb - (Tw0 - Tamb) / Rt) / G0, -60, 60)
            qq = (t0 - Tamb) / Rt
            Tw[:, 0] = t0
            for k in range(4):
                Tw[:, k + 1] = Tw[:, k] - qq * R[:, k]
        else:
            C = self.Cw
            Tw[:, 0] += dt * (Q_gw - Qwb - q[:, 0]) / C[0]
            Tw[:, 1] += dt * (q[:, 0] - q[:, 1]) / C[1]
            Tw[:, 2] += dt * (q[:, 1] - q[:, 2]) / C[2]
            Tw[:, 3] += dt * (q[:, 2] - q[:, 3]) / C[3]
            Tw[:, 4] += dt * (q[:, 3] - Qsh) / C[4]
        # ------------------------------------ dust entrainment from cells 1..3 at the cool end
        vg = sum(g) * 22.414 * float(Tg[0]) / 273.15 / float(self.A[0])
        self.vg = vg
        dry_in = float(feed_n @ MW - feed_n[I["H2O_l"]] * MW[I["H2O_l"]])
        dust_kg = c.dust_pct / 100 * dry_in * (vg / 5.0) ** 1.5 * (1 - 0.6 * getattr(self, "coarse", 0.25)) / 0.85
        cell = 2
        frd = min(dust_kg * dt / max(float(w[cell] @ MW), 1e-6), 0.3)
        nd = w[cell] * frd
        self.H_after = None
        # ------------------------------------ bed update
        Hout = self.H * out
        nout = n * out[:, None]
        adv_n = np.vstack([feed_n * dt, nout[:-1]]); adv_H = np.concatenate([[feed_H * dt], Hout[:-1]])
        Hstay = self.H - Hout - Hrel + dt * (Q_gb + Qwb)
        Hd = float(Hstay[cell]) * frd if frd > 0 else 0.0
        Hstay[cell] -= Hd; w[cell] -= nd
        n_new = w + adv_n
        n_new[:, I["C"]] += drop * dt
        ab_ = fr_f * 0.7 * dt
        n_new += ab_[:, None] * ash; 
        self.H = Hstay + adv_H + ab_ * ash_H
        self.n = n_new
        # physical axial dispersion on top of the scheme's own (upwind cells already supply Pe = 2N)
        ex_ = N / c.peclet - 0.5
        if ex_ > 0:
            fx = np.minimum(ex_ * (out[:-1] + out[1:]) / 2, 0.24)
            up = self.n[:-1] * fx[:, None]; dn_ = self.n[1:] * fx[:, None]; hu, hd2 = self.H[:-1] * fx, self.H[1:] * fx
            self.n[:-1] += dn_ - up; self.n[1:] += up - dn_; self.H[:-1] += hd2 - hu; self.H[1:] += hu - hd2
        # dust stream (kmol/s) = bed dust + 30% ash + unburnt char, leaving with the gas
        dn = nd / dt + 0.3 * ash; dH_ = Hd / dt + 0.3 * ash_H
        if ch > 0:
            hc_ = ch * (G.CC[0] + Tg[0] * (G.CC[1] + Tg[0] * G.CC[2]) - G.CC[3] / Tg[0])
            dn[I["C"]] += ch; dH_ += hc_
        self.Q = dict(gb=Q_gb, gw=Q_gw, wb=Qwb, shell=Qsh)
        self.epsg = epsg
        T_off = Tg_from(g, Hg - (ch * (G.CC[0] + Tg[0] * (G.CC[1] + Tg[0] * G.CC[2]) - G.CC[3] / Tg[0]) if ch > 0 else 0.0), float(Tg[0]))
        self.T_off = T_off
        Hg_only = Hg - (hc_ if ch > 0 else 0.0)
        air_tot = air + shair.sum() + la
        H_air = 0.79 * air * _hg(G.N2, Ta) + 0.21 * air * _hg(G.O2, Ta) + (shair.sum() + la) * (0.79 * _hg(G.N2, Tamb) + 0.21 * _hg(G.O2, Tamb))
        return {"out_n": nout[-1] / dt, "out_H": float(Hout[-1]) / dt, "gas": list(g), "gas_H": Hg_only, "dust_n": dn,
                "dust_H": dH_, "air": air_tot, "air_H": H_air, "Q_shell": float(Qsh.sum()), "T_off": T_off}

    def wall_energy(self):
        return float((self.Tw * self.Cw).sum())


H25 = h(T0)
_dhv = dH("devol", 750.0) / 1000


def _hg(i, T):
    c = G.GC[i]
    return c[0] + T * (c[1] + T * c[2]) - c[3] / T


_ng = {}


def _nogas(nm):
    if nm not in _ng:
        v = SV[nm].copy(); v[GAS] = 0; _ng[nm] = v
    return _ng[nm]


def Tg_from(g, H, T):
    a0, a1, a2, a3 = G.collapse(g)
    if a1 <= 0:
        return T
    for _ in range(10):
        F = a0 + T * (a1 + T * a2) - a3 / T - H
        s = F / (a1 + 2 * a2 * T + a3 / T**2)
        T = min(max(T - s, 200.0), 3000.0)
        if abs(s) < 1e-3:
            break
    return T
