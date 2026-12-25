"""Electric smelting furnace: calcine bank, slag bath (with droplets and floating char), metal bath, freeboard,
freeze lining, conductive hearth and sidewall, electrical circuit, independent slag/metal taps."""
from __future__ import annotations
import math
import numpy as np
from ..domain import properties as P
from ..domain.assay import oxide_report
from ..domain.properties import REFRACTORY, k_ref
from ..domain.reactions import S
from ..domain.species import EL, EMASS, GAS, HC, IX, METAL, MW, NS, SIGMA, SLAG, h, h_i, solve_T
from . import gas as G
from .kiln import _hg, Tg_from

I = IX
CO_REF = 7.4e-5          # kmol/s/m2, slag CO flux of the FeNi reference case; stirring exponent 1/3 is an assumption
RX_ = {k: S(k) for k in ("exch_Ni", "exch_Co", "fe3_fe", "feo_C", "nio_C", "coo_C", "sio2_C", "cr2o3_C", "p2o5_C", "si_feo", "c_feo", "cr_feo")}
LFUS = 600.0            # kJ/kg effective freeze-layer latent + sensible step
KFRZ = 1.6e-3           # kW/m/K
OX2L = [("SiO2", "SiO2_l"), ("MgO", "MgO_l"), ("CaO", "CaO_l"), ("Al2O3", "Al2O3_l"), ("Cr2O3", "Cr2O3_l"), ("MnO", "MnO_l"),
        ("TiO2", "TiO2_l"), ("P2O5", "P2O5_l"), ("INERT", "INERT_l"), ("FeO", "FeO_l"), ("NiO", "NiO_l"), ("CoO", "CoO_l"),
        ("S", "S_l"), ("Fe", "Fe_m"), ("Ni", "Ni_m"), ("Co", "Co_m")]
OX2L = [(I[a], I[b]) for a, b in OX2L]
MET = METAL


def slag_state(n):
    m = {k: n[I[k + "_l"]] * MW[I[k + "_l"]] for k in ("FeO", "SiO2", "MgO", "Al2O3", "CaO", "Cr2O3", "MnO", "NiO", "CoO", "Fe2O3", "TiO2", "P2O5", "INERT")}
    t = sum(m.values()) + n[I["S_l"]] * MW[I["S_l"]]
    if t <= 0:
        return {}, 0.0
    return {k: 100 * v / t for k, v in m.items()}, t


class FurnaceUnit:
    def __init__(self, c):
        self.c = c
        self.A = math.pi * c.hearth_d_m**2 / 4 if c.shape == "round_3" else c.rect_length_m * c.hearth_d_m
        self.per = math.pi * c.hearth_d_m if c.shape == "round_3" else 2 * (c.rect_length_m + c.hearth_d_m)
        self.bk = np.zeros(NS); self.Hbk = 0.0; self.Tb = 1050.0
        self.sl = np.zeros(NS); self.Hs = 0.0; self.Ts = 1853.0
        self.mt = np.zeros(NS); self.Hm = 0.0; self.Tm = 1733.0
        self.fz = np.zeros(NS); self.Hfz = 0.0
        self.Tg = 1250.0
        rh, rb = REFRACTORY[c.hearth], REFRACTORY[c.hearth_backup]
        hb = max(c.hearth_backup_m, 1e-3)
        self.h_t = np.array([c.hearth_m / 4] * 4 + [hb / 2] * 2)
        self.Th = np.linspace(1650, 420, 6)
        self.Ch = self.A * self.h_t * np.array([rh["rho"] * rh["cp"]] * 4 + [rb["rho"] * rb["cp"]] * 2)
        self.eff = {"copper_cooler": 0.22, "water_spray": 0.55, "air": 1.0}[c.cooling]
        self.hc = {"copper_cooler": 1.2, "water_spray": 0.35, "air": 0.02}[c.cooling]
        rw = REFRACTORY[c.wall]
        self.w_t = np.full(3, c.wall_m * self.eff / 3)
        self.Tw = np.array([1200.0, 800, 450])
        self.Aw = self.per * c.slag_depth_m
        self.Cw = self.Aw * self.w_t * rw["rho"] * rw["cp"]
        self.scale = 1.0; self.scale_m = 1.0
        self.stap = self.mtap = None
        self.next_s = 0.0; self.next_m = 0.0
        self.melt = 0.0; self.tap_hold = {"slag": 0.0, "metal": 0.0}
        self.info = {}; self.done = []; self.co_flux = 0.0      # kmol CO/s per m2 of hearth, 30 min average

    # ------------------------------------------------------- targets
    def m_slag_sp(self, feo=15.0):
        return self.A * self.c.slag_depth_m * P.slag_density(feo) * self.scale

    def m_metal_sp(self):
        return self.A * self.c.metal_depth_m * 6900 * self.scale_m

    # ------------------------------------------------------- electrical
    def electrical(self, Pkw, kappa):
        c = self.c
        nph = 1 if c.shape == "round_3" else 2                      # six electrodes as three independent pairs -> 2x circuit
        Pc = Pkw / nph
        V = c.v_secondary; X = c.reactance_mohm / 1000
        if Pc <= 1:
            return dict(I=0, PF=1, R=None, farc=0.0, MVA=0, Rb=None, ok=True, Pmax=3 * V * V / 3 / 2 / X / 1000 * nph)
        b = V * V / (Pc * 1000)                                     # ohm: 3 I^2 R = P, V^2 = 3 I^2 (R^2+X^2)
        disc = b * b - 4 * X * X
        ok = disc >= 0
        R_ = (b + math.sqrt(max(disc, 0))) / 2
        Ia = math.sqrt(Pc * 1000 / 3 / R_)
        Rb = 1 / (kappa * c.electrode_d_m * c.bath_contact)
        pf = R_ / math.hypot(R_, X)
        return dict(I=Ia / 1000, PF=pf, R=R_ * 1000, Rb=min(Rb, R_) * 1000, farc=float(np.clip(1 - Rb / R_, 0, 0.92)),
                    MVA=Pkw / 1000 / pf, ok=ok, Pmax=V * V / (2 * X) / 1000 * nph)

    # ------------------------------------------------------- melting transform (degree-1 in the slice)
    def _melt(self, n):
        p = np.zeros(NS)
        for a, b in OX2L:
            p[b] += n[a]
        g = np.zeros(G.NG)
        fe2o3 = n[I["Fe2O3"]] + n[I["FeOOH"]] / 2
        g[G.H2O] = n[I["H2O_l"]] + n[I["FeOOH"]] / 2 + 2 * n[I["SERP"]]
        p[I["MgO_l"]] += 3 * n[I["SERP"]] + 2 * n[I["Mg2SiO4"]] + n[I["MgSiO3"]] + n[I["MgCO3"]]
        p[I["SiO2_l"]] += 2 * n[I["SERP"]] + n[I["Mg2SiO4"]] + n[I["MgSiO3"]]
        p[I["CaO_l"]] += n[I["CaCO3"]]; g[G.CO2] = n[I["CaCO3"]] + n[I["MgCO3"]]
        c = n[I["C"]] + 2 * n[I["VM"]]
        g[G.CO] += 2 * n[I["VM"]]; g[G.CH4] += n[I["VM"]]; g[G.H2] += 2 * n[I["VM"]]
        x = min(0.93 * c, fe2o3); c -= x; fe2o3 -= x; p[I["FeO_l"]] += 2 * x; g[G.CO] += x
        fe3o4 = n[I["Fe3O4"]]
        x = min(0.93 * c, fe3o4); c -= x; fe3o4 -= x; p[I["FeO_l"]] += 3 * x; g[G.CO] += x
        p[I["Fe2O3_l"]] += fe2o3 + fe3o4; p[I["FeO_l"]] += fe3o4      # Fe3O4 = FeO + Fe2O3
        x = min(0.5 * c, 0.80 * p[I["NiO_l"]]); c -= x; p[I["NiO_l"]] -= x; p[I["Ni_m"]] += x; g[G.CO] += x
        x = min(0.2 * c, 0.55 * p[I["CoO_l"]]); c -= x; p[I["CoO_l"]] -= x; p[I["Co_m"]] += x; g[G.CO] += x
        x = min(0.55 * c, 0.6 * p[I["FeO_l"]]); c -= x; p[I["FeO_l"]] -= x; p[I["Fe_m"]] += x; g[G.CO] += x
        p[I["C"]] = c
        return p, g

    # ------------------------------------------------------- step
    def step(self, t, dt, feed_n, feed_H, Pkw, Tamb, elec_n, tap_auto=True, leak_mult=1.0, warm=False, roof_mult=1.0):
        c = self.c; A = self.A
        self.bk = self.bk + feed_n + elec_n
        self.Hbk += feed_H + elec_n[I["C"]] * h_i("C", 298.15)      # feed_n, elec_n are kmol over the step
        gas = [0.0] * G.NG; Hg = 0.0                                    # kmol, kJ over the step
        comp, mox = slag_state(self.sl)
        sm = comp["SiO2"] / max(comp["MgO"], 1e-6); feo = comp["FeO"] + 0.9 * comp["Fe2O3"]
        Tliq = float(P.liquidus_C(sm, feo, comp["Al2O3"], comp["CaO"])) + 273.15
        self.Ts = Ts = solve_T(self.sl, self.Hs, self.Ts); self.Tm = Tm = solve_T(self.mt, self.Hm, self.Tm)
        fs = P.solid_fraction(Ts - 273.15, Tliq - 273.15)
        eta = P.viscosity(Ts - 273.15, sm, feo, fs)
        kap = P.conductivity(Ts - 273.15, sm, feo)
        el = self.electrical(Pkw, kap)
        Pn = Pkw * (1 - c.loss_elec); Qel = Pkw - Pn
        mb = float(self.bk @ MW)
        Tb = self.Tb = solve_T(self.bk, self.Hbk, self.Tb) if mb > 1 else 1100.0
        cover = min(1.0, mb / (0.55 * c.bank_t * 1000))
        Parc = Pn * el["farc"]; Pbath = Pn - Parc
        q_arc_bk = Parc * 0.80 * cover; q_arc_fb = Parc * 0.80 * (1 - cover) * 0.6; Pbath += Parc - q_arc_bk - q_arc_fb
        Tprod = Tliq + 15
        # bath -> bank: natural plus bubble-driven convection
        stir = min(max((self.co_flux / CO_REF) ** 0.33, 0.6), 1.8) if self.co_flux else 1.0      # CO bubbles from slag reduction
        qsb = 0.85 * stir * (0.30 / max(eta, 0.02)) ** 0.25 * A * cover * max(Ts - Tprod + 25, 0) * 1.0
        qsb = min(qsb, 6 * Pn + 1000)
        Qbk = q_arc_bk + qsb
        self.Hbk += Qbk * dt; dHs = -qsb * dt + Pbath * dt
        # ---- melting
        self.melt_kg = 0.0
        if mb > 1:
            p, g = self._melt(self.bk)
            Tge = min(Tb + 150, Tprod)
            Hp = float(p @ h(Tprod)); Hgp = sum(x * _hg(j, Tge) for j, x in enumerate(g))
            need = Hp + Hgp - (self.Hbk - Qbk * dt)
            x = min(0.92 * Qbk * dt / max(need, 1.0), 0.25)
            self.bk = self.bk * (1 - x)
            self.Hbk -= x * (Hp + Hgp)
            self.sl = self.sl + x * p; dHs += x * Hp
            for j in range(G.NG):
                gas[j] += x * g[j]
            Hg += x * Hgp; self.melt_kg = x * mb
        self.Hs += dHs
        s, m = self.sl, self.mt
        # ---- slag-bath chemistry (sequential, availability-limited; enthalpy stays in the slag pool)
        nco = 0.0
        FeO, C_ = I["FeO_l"], I["C"]
        a_feo = feo / 15.0
        def react(nm, x, gco=0):
            nonlocal nco
            if x > 0:
                v = RX_[nm].copy(); v[GAS] = 0
                s[:] += x * v; nco += gco * x
        react("nio_C", min(s[C_] * 0.5, s[I["NiO_l"]] * (1 - math.exp(-dt / 40000))), 1)
        react("coo_C", min(s[C_] * 0.2, s[I["CoO_l"]] * (1 - math.exp(-dt / 90000))), 1)
        react("feo_C", min(s[C_] * (1 - math.exp(-dt / 2700 * a_feo)), s[FeO] * 0.3), 1)
        react("fe3_fe", min(s[I["Fe2O3_l"]], s[I["Fe_m"]]) * (1 - math.exp(-dt / 600)))
        # exchange with metal bath
        mtot = m[MET].sum()
        xo = (s[I["FeO_l"]] + s[I["SiO2_l"]] + s[I["MgO_l"]] + s[I["CaO_l"]] + 2 * s[I["Al2O3_l"]] + s[I["NiO_l"]])
        Kp = c.k_ni_exchange * math.exp(1000 * (1 / Ts - 1 / 1873.15))          # mole basis; dH from the NiO and FeO free energies
        fe_m = max(m[I["Fe_m"]], 1e-9)
        neq = m[I["Ni_m"]] / fe_m * s[FeO] / Kp
        neqc = m[I["Co_m"]] / fe_m * s[FeO] / (Kp * 0.28)
        kx = 1 - math.exp(-dt / (c.exchange_min * 60) * (0.30 / max(eta, 0.02)) ** 0.3)
        dHm = 0.0
        for nm, ox, me, ne in (("exch_Ni", "NiO_l", "Ni_m", neq), ("exch_Co", "CoO_l", "Co_m", neqc)):
            x = (s[I[ox]] - ne) * kx
            x = min(x, 0.2 * fe_m) if x > 0 else -min(-x, 0.05 * m[I[me]], 0.2 * s[FeO])
            s[I[ox]] -= x; s[FeO] += x; m[I["Fe_m"]] -= x; m[I[me]] += x
            e = x * h_i("Fe_m", Tm) - x * h_i(me, Ts) if x > 0 else x * h_i("Fe_m", Ts) - x * h_i(me, Tm)
            self.Hs += e; dHm -= e
        # minor elements relax towards the FeO-dependent window seen in published plants
        kg = m @ MW
        if kg > 1:
            r = 18 / max(feo, 2.5); kr = 1 - math.exp(-dt / 5400)
            tgt = {"C_m": min(0.03 * r**4, 3.6), "Si_m": min(0.05 * r**3.5, 6.0), "Cr_m": min(0.20 * r**1.8, 3.5)}
            for me, w_ in tgt.items():
                d = (w_ / 100 * kg / MW[I[me]] - m[I[me]]) * kr
                if d > 0:
                    if me == "C_m":
                        x = min(d, 0.2 * s[C_]); s[C_] -= x; mv = x
                    elif me == "Si_m":
                        x = min(d, 0.1 * s[C_] / 2, 0.1 * s[I["SiO2_l"]]); s[C_] -= 2 * x; s[I["SiO2_l"]] -= x; nco += 2 * x; mv = x
                    else:
                        x = min(d / 2, 0.1 * s[C_] / 3, 0.1 * s[I["Cr2O3_l"]]); s[C_] -= 3 * x; s[I["Cr2O3_l"]] -= x; nco += 3 * x; mv = 2 * x
                    m[I[me]] += mv; e = mv * h_i(me, Ts); self.Hs -= e; dHm += e
                elif d < 0:
                    x = min(-d, m[I[me]])
                    m[I[me]] -= x; e = x * h_i(me, Tm); self.Hs += e; dHm -= e
                    if me == "C_m":
                        x = min(x, s[FeO]); s[FeO] -= x; s[I["Fe_m"]] += x; nco += x
                    elif me == "Si_m":
                        s[FeO] -= 2 * x; s[I["SiO2_l"]] += x; s[I["Fe_m"]] += 2 * x
                    else:
                        s[FeO] -= 1.5 * x; s[I["Cr2O3_l"]] += x / 2; s[I["Fe_m"]] += 1.5 * x
            x = min(s[I["P2O5_l"]] * (1 - math.exp(-dt / 7200)), 0.05 * s[C_] / 5)
            s[I["P2O5_l"]] -= x; s[C_] -= 5 * x; nco += 5 * x; m[I["P_m"]] += 2 * x; e = 2 * x * h_i("P_m", Ts); self.Hs -= e; dHm += e
            st = s[I["S_l"]] + m[I["S_m"]]
            want = st * 6.0 * kg / (6.0 * kg + s @ MW)
            x = (want - m[I["S_m"]]) * (1 - math.exp(-dt / 7200))
            s[I["S_l"]] -= x; m[I["S_m"]] += x; e = x * h_i("S_m", Ts if x > 0 else Tm); self.Hs -= e; dHm += e
        self.co_flux += (nco / dt / A - self.co_flux) * min(dt / 1800, 1.0) if self.co_flux else 0.0
        if not self.co_flux and nco > 0: self.co_flux = nco / dt / A
        if nco:
            e = nco * h_i("CO", Ts); self.Hs -= e; gas[G.CO] += nco; Hg += e
        # ---- droplet settling
        # settling: viscosity and depth, faster at high droplet loading because collisions grow the droplets (reference loading 0.39 %)
        load = float(s[MET] @ MW[MET]) / max(float(s @ MW), 1.0)
        tau = c.settle_ref_min * 60 * (eta / 0.30) ** 0.5 * c.slag_depth_m / 1.15 * min(max(0.0039 / max(load, 1e-6), 0.33), 3.0)
        self.tau_settle = tau
        fr = 1 - math.exp(-dt / max(tau, 30))
        d = np.zeros(NS); d[MET] = s[MET] * fr
        e = float(d[MET] @ (HC[MET, 0] + Ts * (HC[MET, 1] + Ts * HC[MET, 2]) - HC[MET, 3] / Ts))
        s -= d; m += d; self.Hs -= e; dHm += e
        self.settle_kg = float(d @ MW); self.settle_ni = d[I["Ni_m"]] * MW[I["Ni_m"]]
        # ---- slag -> metal heat, hearth conduction
        qsm = 0.015 * A * (Ts - Tm); self.Hs -= qsm * dt; dHm += qsm * dt
        Th = self.Th
        kh = np.concatenate([k_ref(c.hearth, Th[:4] - 273.15), k_ref(c.hearth_backup, Th[4:] - 273.15)])
        Rn = self.h_t / 2 / kh
        qh0 = A * (Tm - Th[0]) / (1 / 0.5 + Rn[0]); qh = A * (Th[:-1] - Th[1:]) / (Rn[:-1] + Rn[1:]); qhb = A * (Th[-1] - Tamb) / (Rn[-1] + 1 / 0.018)
        if warm:
            Rt = 1 / 0.5 + 2 * Rn.sum() + 1 / 0.018; q = (Tm - Tamb) / Rt
            T = Tm - q * (1 / 0.5 + Rn[0]); new = [T]
            for k in range(5):
                T -= q * (Rn[k] + Rn[k + 1]); new.append(T)
            self.Th = np.array(new)
        else:
            f = np.concatenate([[qh0], qh, [qhb]]); self.Th = Th + dt * (f[:-1] - f[1:]) / self.Ch
        dHm -= qh0 * dt
        # ---- freeze lining and sidewall
        qin = 0.30 * (0.30 / max(eta, 0.02)) ** 0.3 * max(Ts - Tliq, 0)      # kW/m2
        mf = float(self.fz @ MW); delt = mf / (2900 * self.Aw)
        Tw = self.Tw; kw = k_ref(c.wall, Tw - 273.15); Rw = self.w_t / 2 / kw
        qfo = (Tliq - Tw[0]) / (delt / KFRZ + Rw[0] + 0.02)
        qw = (Tw[:-1] - Tw[1:]) / (Rw[:-1] + Rw[1:]); qwb = (Tw[-1] - (Tamb + 8)) / (Rw[-1] + 1 / self.hc)
        dm = (qfo - qin) * self.Aw * dt / LFUS
        if dm > 0:
            sx = np.zeros(NS); sx[SLAG] = s[SLAG]; ms = float(sx @ MW); f = min(dm / ms, 0.02)
            q_ = sx * f; e = float(q_ @ h(Ts)); s -= q_; self.fz = self.fz + q_
            self.Hs -= e + qin * self.Aw * dt; self.Hfz += e + (qin - qfo) * self.Aw * dt
        else:
            f = min(-dm / mf, 1.0) if mf > 1 else 0.0
            q_ = self.fz * f; e = self.Hfz * f + float(q_ @ MW) * LFUS
            if f >= 1 or mf <= 1:
                e = self.Hfz * f
                self.Hs -= qfo * self.Aw * dt; self.Hfz -= e; s += q_; self.Hs += e; self.fz = self.fz - q_
            else:
                s += q_; self.fz = self.fz - q_; self.Hs += e - qin * self.Aw * dt; self.Hfz += -e + (qin - qfo) * self.Aw * dt
        self.freeze_m = float(self.fz @ MW) / (2900 * self.Aw)
        if warm:
            Rt = delt / KFRZ + 2 * Rw.sum() + 0.02 + 1 / self.hc; q = (Tliq - Tamb - 8) / Rt
            T0_ = Tliq - q * (delt / KFRZ + Rw[0] + 0.02); T1 = T0_ - q * (Rw[0] + Rw[1]); T2 = T1 - q * (Rw[1] + Rw[2])
            self.Tw = np.array([T0_, T1, T2])
        else:
            f = np.concatenate([[qfo], qw, [qwb]]) * self.Aw; self.Tw = Tw + dt * (f[:-1] - f[1:]) / self.Cw
        self.Hm += dHm
        # ---- freeboard
        air = c.leak_air_kg_s * leak_mult / 28.85 * dt
        aN = np.zeros(NS); aN[I["N2"]] = 0.79 * air; aN[I["O2"]] = 0.21 * air
        aH = air * (0.79 * _hg(G.N2, Tamb) + 0.21 * _hg(G.O2, Tamb))
        gas[G.N2] += 0.79 * air; gas[G.O2] += 0.21 * air; Hg += aH + q_arc_fb * dt
        # bank-top carbon burn-off by ingress air
        x = min(0.35 * 0.21 * air, 0.01 * self.bk[C_])
        if x > 0:
            e = x * h_i("C", Tb); self.bk[C_] -= x; self.Hbk -= e; gas[G.O2] -= x; gas[G.CO2] += x; Hg += e
        G.burn(gas, 0.0, 0.95)
        a0, a1, a2, a3 = G.collapse(gas)
        Ar = A + 0.6 * self.per * c.height_m
        ks = SIGMA * 0.45 * A * dt; kr = c.roof_h_kw_m2k * roof_mult * Ar * dt; Tg = self.Tg
        Tbt = min(Tb, 1350.0)
        if sum(gas) > 0:
            for _ in range(12):
                F = a0 + Tg * (a1 + Tg * a2) - a3 / Tg + ks * (Tg**4 - Tbt**4) + kr * (Tg - Tamb) - Hg
                st = F / (a1 + 2 * a2 * Tg + 4 * ks * Tg**3 + kr); Tg = min(max(Tg - st, 320.0), 2300.0)
                if abs(st) < 0.01:
                    break
        self.Tg = Tg
        qgb = ks * (Tg**4 - Tbt**4); qr = kr * (Tg - Tamb)
        self.Hbk += qgb; Hg -= qgb + qr
        # ---- dust 1.2% of charge at bank temperature
        md = 0.012 * float(feed_n @ MW); mb2 = float(self.bk @ MW); f = min(md / mb2, 0.05) if mb2 > 1 else 0.0
        dN = self.bk * f; dH = self.Hbk * f; self.bk = self.bk - dN; self.Hbk -= dH
        # ---- taps
        tn_s = np.zeros(NS); th_s = 0.0; tn_m = np.zeros(NS); th_m = 0.0
        ms, mm = float(s @ MW), float(m @ MW)
        Sp, Mp = self.m_slag_sp(feo), self.m_metal_sp()
        if warm:
            f = max(ms - Sp, 0) / ms; tn_s = s * f; th_s = self.Hs * f; self.sl = s = s - tn_s; self.Hs -= th_s
            f = max(mm - Mp, 0) / mm; tn_m = m * f; th_m = self.Hm * f; self.mt = m = m - tn_m; self.Hm -= th_m
        elif tap_auto:
            self._tap("slag", t, dt, ms, Sp, c.slag_tap_t_h, c.slag_tap_every_h)
            self._tap("metal", t, dt, mm, Mp, c.metal_tap_t_h, c.metal_tap_every_h)
            if self.stap:
                q_, e = self._withdraw("slag", self.stap["rate"] * dt); tn_s += q_; th_s += e; self._rec(self.stap, q_, e, t, dt)
            if self.mtap:
                q_, e = self._withdraw("metal", self.mtap["rate"] * dt); tn_m += q_; th_m += e; self._rec(self.mtap, q_, e, t, dt)
        self.info = dict(Tliq=Tliq, eta=eta, kappa=kap, sm=sm, feo=feo, fs=fs, el=el, cover=cover, Qsb=qsb, Qarc=q_arc_bk, Qbath=Pbath,
                         Qroof=qr / dt, Qhearth=qh0, Qside=qwb * self.Aw, Qel=Qel, Qsm=qsm, comp=comp, tau=tau, neq=neq,
                         valid=P.in_domain(sm, feo, comp["Al2O3"], comp["CaO"]), qin=qin, qfo=qfo, q_gas_bank=qgb / dt, Qhb=qhb)
        return dict(gas=[x / dt for x in gas], gas_H=Hg / dt, air_n=aN, air_H=aH, dust_n=dN, dust_H=dH, tap_s=tn_s, tap_sH=th_s,
                    tap_m=tn_m, tap_mH=th_m, loss_kJ=(qr + (Qel + (qwb * self.Aw if not warm else 0) + (qhb if not warm else 0)) * dt))

    # ------------------------------------------------------- taps
    def _tap(self, kind, t, dt, mass, sp, rate_tph, every_h):
        cur = self.stap if kind == "slag" else self.mtap
        nxt = self.next_s if kind == "slag" else self.next_m
        if cur is None:
            hi = 1.12 if kind == "slag" else 1.22
            if t >= self.tap_hold[kind] and ((t >= nxt and mass > sp * 1.02) or mass > sp * hi):
                cur = dict(event_id=f"{kind[0].upper()}{len(self.done) + 1:04d}", phase=kind, start_s=t, n=np.zeros(NS), H=0.0,
                           rate=rate_tph / 3.6, heel_sp=0.98 * sp)
                if kind == "slag":
                    self.next_s = t + every_h * 3600
                else:
                    self.next_m = t + every_h * 3600
        elif mass <= cur["heel_sp"]:
            self._close(cur, t); cur = None
        if kind == "slag":
            self.stap = cur
        else:
            self.mtap = cur

    def _withdraw(self, phase, kg):
        """Bounded withdrawal: never more than 50% of the phase in one step."""
        pool = self.sl if phase == "slag" else self.mt
        m = float(pool @ MW); f = min(kg / m, 0.5) if m > 0 else 0.0
        q = pool * f
        if phase == "slag":
            q = q.copy(); q[I["C"]] *= 0.05                      # char floats: only 5% reports to the tap
            HC_ = (pool[I["C"]] * f - q[I["C"]]) * h_i("C", self.Ts)
            e = self.Hs * f - HC_; self.sl = pool - q; self.Hs -= e
        else:
            e = self.Hm * f; self.mt = pool - q; self.Hm -= e
        return q, e

    def _rec(self, tap, q, e, t, dt):
        tap["n"] = tap["n"] + q; tap["H"] += e; tap["end_s"] = t + dt

    def _close(self, tap, t):
        tap["end_s"] = t; self.done.append(tap)

    def inventory(self):
        return self.bk + self.sl + self.mt + self.fz, self.Hbk + self.Hs + self.Hm + self.Hfz

    def lining_energy(self):
        return float((self.Th * self.Ch).sum() + (self.Tw * self.Cw).sum())

    def levels(self):
        feo = self.info.get("feo", 15.0)
        zm = float(self.mt @ MW) / 6900 / self.A; zs = float(self.sl @ MW) / P.slag_density(feo) / self.A; zb = float(self.bk @ MW) / 1400 / self.A
        return zm, zs, zb


def metal_comp(n):
    e = n @ EMASS; t = e.sum()
    if t <= 0:
        return {k: None for k in ("Ni", "Fe", "Co", "C", "Si", "Cr", "P", "S")}
    return {k: float(100 * e[EL[k]] / t) for k in ("Ni", "Fe", "Co", "C", "Si", "Cr", "P", "S")}


def slag_comp(n):
    """Bulk slag wt% including entrained droplets: Ni and Fe elemental totals, FeO as total Fe expressed as FeO."""
    t = float(n @ MW)
    if t <= 0:
        return {}
    r = oxide_report(n)
    d = {k: 100 * r[k] / t for k in ("SiO2", "MgO", "Al2O3", "CaO", "Cr2O3", "MnO", "S")}
    d["Ni"] = 100 * r["Ni"] / t; d["Fe_total"] = 100 * r["Fe"] / t; d["FeO_eq"] = d["Fe_total"] * 71.844 / 55.845
    d["Co"] = 100 * r["Co"] / t
    d["Ni_dissolved"] = 100 * n[I["NiO_l"]] * 58.6934 / t; d["Ni_entrained"] = d["Ni"] - d["Ni_dissolved"]
    d["S_M"] = d["SiO2"] / max(d["MgO"], 1e-9)
    return d
