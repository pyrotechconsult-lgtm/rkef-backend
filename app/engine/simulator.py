"""Plant scheduler: connects units, applies events and local loops, integrates and keeps every ledger.

Ledger rule: residuals are reported, never corrected. Any non-finite or negative state raises StepFailure, the step is
rolled back, dt is halved (max 4 times) and the run fails loudly if that does not help.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math
from collections import OrderedDict
import numpy as np
from ..config import Scenario
from ..domain import assay as As
from ..domain.species import (EL, ELEMENTS, EMASS, GAS, H298, HF, IX, MW, NS, T0, elements_kg, h, solve_T)
from ..units import gas as G
from ..units.dryer import DryerUnit
from ..units.furnace import FurnaceUnit, metal_comp, slag_comp
from ..units.kiln import FAM, KilnUnit, _hg
from ..units.transfer import TransferUnit

I = IX
H25 = h(T0)
W = I["H2O_l"]
FLUX = {"burnt_lime": {"CaO": 1}, "limestone": {"CaCO3": 1}, "dolomite": {"CaCO3": 1, "MgCO3": 1}, "silica": {"SiO2": 1}, "none": {}}
RATE = {"kiln_mw": 0.6, "ef_mw": 1.0, "carbon_tph": 0.05, "flux_tph": 0.05, "wet_tph": 1.0, "charge_tph": 1.5, "rpm": 0.02,
        "moisture_out": 0.2}                      # per minute, synthetic slew limits


class StepFailure(RuntimeError):
    pass


def gvec(g):
    v = np.zeros(NS); v[GAS] = g
    return v


class PlantSim:
    def __init__(self, sc: Scenario, hidden: dict | None = None):
        self.sc = sc
        self.pl = sc.plant
        self.hid = dict(loss=1.0, rain_gain=0.0, reactivity=1.0, lhv=1.0, moisture_bias=0.0, short_mw=0.0) | (hidden or {})
        self.mat = sc.materials.model_copy(deep=True)
        self.op = sc.operation.model_copy(deep=True)
        o = self.op
        self.sp = dict(kiln_mw=o.kiln_mw, ef_mw=o.ef_mw, carbon_tph=o.carbon_tph, flux_tph=o.flux_tph, wet_tph=o.wet_tph,
                       charge_tph=o.charge_tph, rpm=self.pl.kiln.rpm, moisture_out=self.pl.dryer.moisture_out_pct)
        self.av = dict(self.sp)                                   # actual (slew-limited) values
        self.cap_mw = None; self.loss_ev = 1.0; self.leak_ev = 1.0; self.rain = o.rain_mm_h; self.dust_ev = 1.0
        self.delay_min = self.pl.transfer.delay_min
        self.nk, self.nf = self.pl.n_kilns, self.pl.n_furnaces
        self.alloc = self.pl.alloc()
        self.dry = [DryerUnit(self.pl.dryer) for _ in range(self.nk)]
        self.kil = [KilnUnit(self.pl.kiln, 0) for _ in range(self.nk)]
        self.trf = [TransferUnit(self.pl.transfer, self.nf) for _ in range(self.nf)]
        self.fur = [FurnaceUnit(self.pl.furnace) for _ in range(self.nf)]
        self.db_n = np.zeros(NS); self.db_H = 0.0; self.db_T = 500.0
        self.duct_n = np.zeros(NS); self.duct_H = 0.0
        self.t = 0.0
        self.hold = 1.0; self.meltf = [None] * self.nf
        self._materials()
        self.warm = False
        self.kgas = [None] * self.nk
        self.events = sorted(sc.events, key=lambda e: e.t_min)
        self.ev_i = 0; self.ramps = []; self.seen = set(); self.log = []
        self.reset_ledger()
        self.taps = []

    # ---------------------------------------------------------------- materials
    def _materials(self):
        m = self.mat
        self.ore = As.ore_species(m.ore.model_dump(), m.mineral_host)
        if self.ore["flag"] == "infeasible":
            raise ValueError("ORE_ASSAY_INFEASIBLE: " + "; ".join(self.ore["notes"]))
        r = m.reductant; self.red = As.coal_species(r.fc, r.vm, r.ash, r.moisture, r.s); self.red_fc = r.fc / 100
        self.fuel = As.FUELS[m.fuel_type](m.fuel.model_dump())
        self.lhv = As.lhv(self.fuel); self.o2 = As.o2_need(self.fuel)
        self.fuel_H = float(self.fuel @ H25); self.red_H = float(self.red @ H25); self.red_lhv = As.lhv(self.red)
        for k in self.kil:
            k.ni_sil = As.MINERAL_HOSTS[m.mineral_host]["ni_sil"]; k.coarse = m.coarse_fraction
            k.kc = self.hid["reactivity"]
        f = FLUX[m.flux_type]; b = "SiO2" if m.flux_type == "silica" else "CaO"
        self.flux = np.zeros(NS)
        for k, n in f.items():
            self.flux[I[k]] = n / As.M[b]                        # kmol per kg CaO- (or SiO2-) equivalent

    def reset_ledger(self):
        self.cum_in = np.zeros(len(ELEMENTS)); self.cum_out = np.zeros(len(ELEMENTS))
        self.led = OrderedDict((k, 0.0) for k in ("ore_dry_t", "ore_wet_t", "ore_water_t", "reductant_t", "flux_t", "fuel_kiln_t", "fuel_hgg_t",
                                                  "electrode_t", "air_t", "slag_t", "metal_t", "stack_gas_t", "stack_dust_t", "e_elec_GJ", "e_fuel_kiln_GJ",
                                                  "e_fuel_hgg_GJ", "e_red_GJ", "loss_dryer_GJ", "loss_kiln_GJ", "loss_transfer_GJ", "loss_roof_GJ", "loss_side_GJ",
                                                  "loss_hearth_GJ", "loss_elec_GJ", "loss_dustbin_GJ", "sens_slag_GJ", "sens_metal_GJ", "sens_gas_GJ", "evap_GJ",
                                                  "chem_GJ", "sens_in_GJ", "calcine_t", "ni_in_t", "ni_slag_t", "ni_metal_t", "ni_dust_t", "co2_t", "so2_t",
                                                  "charge_t", "metal_make_t", "ni_make_t", "slag_make_t"))
        n, H = self.inventory()
        self.inv0 = elements_kg(n); self.H0 = H + self.linings(); self.n0 = n.copy()
        self.maxres = dict(mass=0.0, element=0.0, energy=0.0); self.res_now = dict(mass=0.0, element=0.0, energy=0.0)
        self.cumE = 0.0
        self.t_led = self.t

    def inventory(self):
        n = self.db_n + self.duct_n; H = self.db_H + self.duct_H
        for d in self.dry:
            n = n + d.n; H += d.H
        for k in self.kil:
            n = n + k.n.sum(0); H += float(k.H.sum())
        for x in self.trf:
            a, b = x.inventory(); n = n + a; H += b
        for f in self.fur:
            a, b = f.inventory(); n = n + a; H += b
        return n, H

    def linings(self):
        return sum(k.wall_energy() for k in self.kil) + sum(f.lining_energy() for f in self.fur)

    # ---------------------------------------------------------------- events
    def _apply_event(self, e):
        eid = e.event_id or f"{e.kind}:{e.target}:{e.t_min}:{e.value}"
        if eid in self.seen:
            return
        self.seen.add(eid)
        v = e.value; k = e.kind
        if k in ("set", "ramp"):
            if e.target not in self.sp:
                raise ValueError(f"unknown set-point {e.target}")
            if k == "ramp" and e.duration_min > 0:
                self.ramps.append((self.t, self.t + e.duration_min * 60, e.target, self.sp[e.target], float(v)))
            else:
                self.sp[e.target] = float(v)
        elif k == "ore":
            cur = self.mat.moisture_pct if e.target == "moisture" else self.mat.coarse_fraction if e.target == "coarse" else \
                self.mat.reductant.fc if e.target == "reductant_fc" else getattr(self.mat.ore, e.target)
            if e.duration_min > 0:
                self.ramps.append((self.t, self.t + e.duration_min * 60, "ore:" + e.target, cur, float(v)))
            else:
                self._set_ore(e.target, float(v))
        elif k == "host":
            self.mat.mineral_host = str(v); self._materials()
        elif k == "power_cap":
            self.cap_mw = None if v in (None, 0) else float(v)
            if e.duration_min:
                self.ramps.append((self.t, self.t + e.duration_min * 60, "uncap", 0, 0))
        elif k == "tap_delay":
            for f in self.fur:
                f.tap_hold[e.target or "metal"] = self.t + float(v) * 60
        elif k == "shell_loss":
            self.loss_ev = float(v)
        elif k == "ring":
            for q in self.kil:
                q.ring_m = float(v); q._geom()
        elif k == "dust_return":
            self.dust_ev = float(v)
        elif k == "carbon_reactivity":
            self.hid["reactivity"] = float(v); self._materials()
        elif k == "delay":
            self.delay_min = float(v)
        elif k == "leak":
            self.leak_ev = float(v)
        self.log.append(dict(t_min=self.t / 60, kind=k, target=e.target, value=v, note=e.note, event_id=eid))

    def _set_ore(self, tgt, v):
        if tgt == "moisture":
            self.mat.moisture_pct = v
        elif tgt == "coarse":
            self.mat.coarse_fraction = v
        elif tgt == "reductant_fc":
            r = self.mat.reductant; d = r.fc - v; r.fc = v; r.ash += d
        else:
            setattr(self.mat.ore, tgt, v)
        self._materials()

    def _run_events(self):
        while self.ev_i < len(self.events) and self.events[self.ev_i].t_min * 60 <= self.t + 1e-6:
            self._apply_event(self.events[self.ev_i]); self.ev_i += 1
        keep = []
        for r in self.ramps:
            t0, t1, tgt, a, b = r
            f = min((self.t - t0) / max(t1 - t0, 1e-9), 1.0)
            if tgt == "uncap":
                if f >= 1:
                    self.cap_mw = None
            elif tgt.startswith("ore:"):
                self._set_ore(tgt[4:], a + (b - a) * f)
            else:
                self.sp[tgt] = a + (b - a) * f
            if f < 1:
                keep.append(r)
        self.ramps = keep

    # ---------------------------------------------------------------- one step
    def step(self, dt):
        for _ in range(5):
            snap = self._snap()
            try:
                self._step(dt)
                self._check()
                return dt
            except (StepFailure, FloatingPointError, ValueError, ZeroDivisionError) as ex:
                if isinstance(ex, ValueError) and "ASSAY" in str(ex):
                    raise
                self._restore(snap); dt /= 2; err = ex
        raise StepFailure(f"step at t={self.t/60:.1f} min failed after 4 halvings: {err}")

    KEYS = ("dry", "kil", "trf", "fur", "db_n", "db_H", "db_T", "t", "hold", "meltf", "sp", "av", "led", "cum_in", "cum_out", "taps", "kgas",
            "ev_i", "ramps", "cumE", "maxres", "cap_mw", "loss_ev", "leak_ev", "dust_ev", "delay_min", "duct_n", "duct_H", "mat", "ore", "red", "red_fc", "flux")

    def _snap(self):
        # units rebind (not mutate) their arrays except the kiln wall/gas work arrays, so a shallow copy plus those is enough
        s = {k: (copy.copy(getattr(self, k)) if isinstance(getattr(self, k), (list, dict, set)) else getattr(self, k)) for k in self.KEYS}
        u = []
        for grp in (self.dry, self.kil, self.trf, self.fur):
            for x in grp:
                d = dict(x.__dict__)
                for k in ("Tw", "Tg", "gas_prof", "sl", "mt", "fz", "bk", "n", "H"):
                    if isinstance(d.get(k), np.ndarray):
                        d[k] = d[k].copy()
                if "q" in d:
                    d["q"] = copy.copy(d["q"])
                    d["q"] = type(d["q"])([list(p) for p in d["q"]])
                for k in ("tap_hold", "stap", "mtap"):
                    if isinstance(d.get(k), dict):
                        d[k] = dict(d[k])
                if "done" in d:
                    d["done"] = list(d["done"])
                u.append((x, d))
        return s, u

    def _restore(self, snap):
        s, u = snap
        for k, v in s.items():
            setattr(self, k, v)
        for x, d in u:
            x.__dict__.clear(); x.__dict__.update(d)

    def _check(self):
        for k in self.kil:
            if not np.isfinite(k.H).all() or k.n.min() < -1e-9 or not np.isfinite(k.Tg).all():
                raise StepFailure("kiln state invalid")
        for f in self.fur:
            for a in (f.bk, f.sl, f.mt, f.fz):
                if not np.isfinite(a).all() or a.min() < -1e-9:
                    raise StepFailure("furnace inventory negative")
        if self.t > self.t_led + 1 and not self.warm and self.res_now["energy"] > 1e-3:
            raise StepFailure("energy residual above limit")

    def _step(self, dt):
        self._run_events()
        for k, r in RATE.items():
            a, b = self.av[k], self.sp[k]
            if a is None or b is None:
                self.av[k] = b
            else:
                d = r * dt / 60 if not self.warm else 1e9
                self.av[k] = a + min(max(b - a, -d), d)
        av, op, L = self.av, self.op, self.led
        Tamb = op.ambient_C + 273.15; hamb = h(Tamb)
        t = self.t
        H_in = 0.0; H_out = 0.0; loss = 0.0
        ein = np.zeros(NS); eout = np.zeros(NS)
        cap = self.pl.transfer.bin_cap_t * 1000
        fmax = max(float(x.bin_n @ MW) / cap for x in self.trf)
        self.hold = min(max(self.hold + dt / 600 * (1 if fmax < 0.95 else -1.5 if fmax > 0.985 else 0), 0.35), 1.0) if not self.warm else 1.0
        # dust return (agglomerated, first-order bin)
        dr = min(dt / 5400.0 * self.dust_ev, 0.5); d_n, d_H = self.db_n * dr, self.db_H * dr
        self.db_n = self.db_n - d_n; self.db_H -= d_H
        moist = min(self.mat.moisture_pct + self.hid["moisture_bias"], 59) / 100
        mw_ore = av["wet_tph"] * self.hold / 3.6
        self.kout = []
        for q in range(self.nk):
            D, K_ = self.dry[q], self.kil[q]
            ore_n = self.ore["n"] * mw_ore * (1 - moist); ore_n = ore_n.copy(); ore_n[W] += mw_ore * moist / MW[W]
            ore_H = float(ore_n @ hamb)
            kg, kH, kT = self.kgas[q] if self.kgas[q] else ([1.2, 0.02, 0, 0.28, 0, 0.35, 0, 0], None, 520.0)
            if kH is None:
                kH = G.Hgas(kg, kT)
            lhv = self.lhv * self.hid["lhv"]
            d = D.step(dt, ore_n, ore_H, kg, kH, kT, self.fuel, self.fuel_H, self.lhv, self.o2, Tamb, av["moisture_out"],
                       fuel_cap_kw=0.6 * av["kiln_mw"] * 1000)
            burner_kw = max(av["kiln_mw"] * 1000 - d["fuel_kw"], 0.0)
            m_red = av["carbon_tph"] * self.hold / 3.6 / self.red_fc
            m_flx = av["flux_tph"] * self.hold / 3.6
            red_n = self.red * m_red; flx_n = self.flux * m_flx
            add_H = m_red * self.red_H + float(flx_n @ H25)
            feed = d["out_n"] + red_n + flx_n + d_n / dt / self.nk
            feed_H = d["out_H"] + add_H + d_H / dt / self.nk
            burner_kw = max(burner_kw - 1000 * self.hid["short_mw"], 0.0)      # hidden plant: heat the meters say was fired but the kiln never sees
            mf = burner_kw / self.lhv
            fuel_n = self.fuel * mf * self.hid["lhv"]; fuel_H = self.fuel_H * mf * self.hid["lhv"]
            K_.loss_mult = np.full(K_.N, self.hid["loss"] * self.loss_ev + self.hid["rain_gain"] * self.rain)
            r = K_.step(dt, feed, feed_H, fuel_n, fuel_H, self.o2 * mf * self.hid["lhv"], av["rpm"], Tamb, op.wind_m_s, self.rain,
                        self.leak_ev, self.warm)
            # kiln gas after dust collection goes to the dryer on the next step (explicit, lagged one dt)
            self.kgas[q] = (r["gas"], r["gas_H"], r["T_off"])
            eta_c = 0.995
            self.db_n = self.db_n + (r["dust_n"] * eta_c + d["dust_n"] + d["ash_n"]) * dt
            self.db_H += (r["dust_H"] * eta_c + d["dust_H"] + d["ash_H"]) * dt
            st_n = r["dust_n"] * (1 - eta_c); st_H = r["dust_H"] * (1 - eta_c)
            # the dryer consumed the previous kiln gas, so the difference is hold-up of the connecting duct
            duct_dn = gvec(r["gas"]) - gvec(kg); duct_dH = r["gas_H"] - kH
            self.duct_n = self.duct_n + duct_dn * dt; self.duct_H += duct_dH * dt
            gas_out = gvec(d["gas"]) + gvec(d["rest_gas"])
            airn = np.zeros(NS); at = r["air"] + d["air"]; airn[I["N2"]] = 0.79 * at; airn[I["O2"]] = 0.21 * at
            ein += (ore_n + red_n + flx_n + fuel_n + d["fuel_n"] + airn) * dt
            eout += (gas_out + st_n) * dt
            H_in += (ore_H + add_H + fuel_H + d["fuel_H"] + r["air_H"] + d["air_H"]) * dt
            H_out += (d["gas_H"] + d["rest_H"] + st_H) * dt
            loss += (r["Q_shell"] + d["loss"]) * dt
            self.kout.append(dict(r=r, d=d, burner_kw=burner_kw, feed=feed, red=m_red))
            mcal = float(r["out_n"] @ MW)
            for j in range(self.nf):
                a = self.alloc[q][j]
                if a > 0:
                    self.trf[j].push(t, dt, r["out_n"] * a, r["out_H"] * a, self.delay_min * 60 if not self.warm else 0.0)
            L["ore_wet_t"] += mw_ore * dt / 1e3; L["ore_dry_t"] += mw_ore * (1 - moist) * dt / 1e3; L["ore_water_t"] += mw_ore * moist * dt / 1e3
            L["reductant_t"] += m_red * dt / 1e3; L["flux_t"] += float(flx_n @ MW) * dt / 1e3
            L["fuel_kiln_t"] += float(fuel_n @ MW) * dt / 1e3; L["fuel_hgg_t"] += float(d["fuel_n"] @ MW) * dt / 1e3
            L["e_fuel_kiln_GJ"] += burner_kw * self.hid["lhv"] * dt / 1e6; L["e_fuel_hgg_GJ"] += d["fuel_kw"] * dt / 1e6
            L["e_red_GJ"] += m_red * self.red_lhv * dt / 1e6
            L["loss_dryer_GJ"] += d["loss"] * dt / 1e6; L["loss_kiln_GJ"] += r["Q_shell"] * dt / 1e6
            L["air_t"] += float(airn @ MW) * dt / 1e3; L["calcine_t"] += mcal * dt / 1e3
            L["stack_dust_t"] += float(st_n @ MW) * dt / 1e3
            L["evap_GJ"] += (ore_n[W] + red_n[W] + fuel_n[W] + d["fuel_n"][W]) * 44000 * dt / 1e6
            L["ni_in_t"] += float(ore_n @ EMASS[:, EL["Ni"]]) * dt / 1e3; L["ni_dust_t"] += float(st_n @ EMASS[:, EL["Ni"]]) * dt / 1e3
        # dust bin cooling
        m = float(self.db_n @ MW)
        if m > 1:
            s = self.db_H - float(self.db_n @ hamb); q_ = max(s, 0) * (1 - math.exp(-dt / 7200)); self.db_H -= q_
            loss += q_; L["loss_dustbin_GJ"] += q_ / 1e6; self.db_T = solve_T(self.db_n, self.db_H, self.db_T)
        # furnaces
        self.fout = []
        Pset = av["ef_mw"] if self.cap_mw is None else min(av["ef_mw"], self.cap_mw)
        for j in range(self.nf):
            X, F = self.trf[j], self.fur[j]
            tr = X.step(t, dt, Tamb, self.pl.transfer.air_kg_s if not self.warm else 0.0)
            bank = float(F.bk @ MW); spb = self.pl.furnace.bank_t * 1000
            mr = getattr(F, "melt_kg", 0.0) / dt
            self.meltf[j] = mr if self.meltf[j] is None else self.meltf[j] + (mr - self.meltf[j]) * min(dt / 900, 1)
            if av["charge_tph"] is not None:
                ch = av["charge_tph"] / 3.6
            else:
                ch = self.meltf[j] * 1.01 + (spb - bank) / 3600
            ch = max(min(ch, 3.2 * self.pl.furnace.trafo_mva / 3.6), 0.0)
            if self.warm:
                ch = float(X.bin_n @ MW) / dt
            fn, fH, fkg = X.draw(ch * dt)
            en = np.zeros(NS); en[I["C"]] = self.pl.furnace.electrode_kg_t * fkg / 1000 / 12.011
            el = F.electrical(Pset * 1000, 28.0)
            P = min(Pset * 1000, el["Pmax"] * 1000 * 0.98, self.pl.furnace.trafo_mva * 1000 * max(el["PF"], 0.5))
            F.P = P
            m0 = float(F.mt @ MW); ni0 = F.mt[I["Ni_m"]] * MW[I["Ni_m"]]; s0 = float(F.sl @ MW)
            r = F.step(t, dt, fn, fH, P, Tamb, en, True, 1.0, self.warm)
            gn = gvec(r["gas"]) * dt
            self.db_n = self.db_n + r["dust_n"]; self.db_H += r["dust_H"]
            ein += en + r["air_n"] + tr["air_n"]; eout += gn + r["tap_s"] + r["tap_m"] + tr["gas_n"]
            H_in += float(en @ H25) + r["air_H"] + tr["air_H"] + P * dt
            H_out += r["gas_H"] * dt + r["tap_sH"] + r["tap_mH"] + tr["gas_H"]
            loss += r["loss_kJ"] + tr["loss_kJ"]
            mk = float(F.mt @ MW) - m0 + float(r["tap_m"] @ MW); nk = F.mt[I["Ni_m"]] * MW[I["Ni_m"]] - ni0 + r["tap_m"][I["Ni_m"]] * MW[I["Ni_m"]]
            sk = float(F.sl @ MW) - s0 + float(r["tap_s"] @ MW)
            a = min(dt / 3600, 1)
            if not hasattr(F, "mkf") or self.warm:
                F.mkf, F.nkf, F.skf = mk / dt, nk / dt, sk / dt
            F.mkf += (mk / dt - F.mkf) * a; F.nkf += (nk / dt - F.nkf) * a; F.skf += (sk / dt - F.skf) * a
            i = F.info
            L["electrode_t"] += float(en @ MW) / 1e3; L["air_t"] += float((r["air_n"] + tr["air_n"]) @ MW) / 1e3; L["charge_t"] += fkg / 1e3
            L["slag_t"] += float(r["tap_s"] @ MW) / 1e3; L["metal_t"] += float(r["tap_m"] @ MW) / 1e3
            L["metal_make_t"] += mk / 1e3; L["ni_make_t"] += nk / 1e3; L["slag_make_t"] += sk / 1e3
            L["ni_slag_t"] += float(r["tap_s"] @ EMASS[:, EL["Ni"]]) / 1e3; L["ni_metal_t"] += float(r["tap_m"] @ EMASS[:, EL["Ni"]]) / 1e3
            L["e_elec_GJ"] += P * dt / 1e6; L["e_red_GJ"] += en[I["C"]] * 393510 / 1e6
            L["loss_transfer_GJ"] += tr["loss_kJ"] / 1e6; L["loss_roof_GJ"] += i["Qroof"] * dt / 1e6; L["loss_side_GJ"] += i["Qside"] * dt / 1e6
            L["loss_hearth_GJ"] += i["Qhb"] * dt / 1e6; L["loss_elec_GJ"] += i["Qel"] * dt / 1e6
            L["sens_slag_GJ"] += (r["tap_sH"] - float(r["tap_s"] @ HF)) / 1e6; L["sens_metal_GJ"] += (r["tap_mH"] - float(r["tap_m"] @ HF)) / 1e6
            for tp in F.done:
                tp["furnace"] = j; self.taps.append(tp)
            F.done = [];
            self.fout.append(dict(r=r, P=P, charge=fkg / dt, tr=tr))
        # ledger
        L["co2_t"] += float(eout[I["CO2"]]) * 44.009 / 1e3; L["so2_t"] += float(eout[I["SO2"]]) * 64.06 / 1e3
        gm = eout[GAS]; L["stack_gas_t"] += float(gm @ MW[GAS]) / 1e3
        self.cum_in += elements_kg(ein); self.cum_out += elements_kg(eout)
        self.cumE += H_in - H_out - loss
        HFin, HFout = float(ein @ HF), float(eout @ HF)
        L["sens_in_GJ"] += (H_in - HFin - sum(f["P"] for f in self.fout) * dt) / 1e6
        L["sens_gas_GJ"] += (H_out - HFout) / 1e6 - sum((f["r"]["tap_sH"] - float(f["r"]["tap_s"] @ HF)) + (f["r"]["tap_mH"] - float(f["r"]["tap_m"] @ HF)) for f in self.fout) / 1e6
        self.t += dt
        n, H = self.inventory()
        e1 = elements_kg(n); E1 = H + self.linings()
        den = np.maximum(self.cum_in + self.inv0, 1.0)
        r = self.cum_in - self.cum_out - (e1 - self.inv0)
        scaleE = max(L["e_fuel_kiln_GJ"] + L["e_fuel_hgg_GJ"] + L["e_elec_GJ"] + L["e_red_GJ"], 1.0) * 1e6
        self.resid_el = r
        self.res_now = dict(mass=abs(float(r.sum())) / float(den.sum()), element=float(np.max(np.abs(r) / den)), energy=abs(self.cumE - (E1 - self.H0)) / scaleE)
        self.n_now = n; self.E_now = E1
        for k, v in self.res_now.items():
            self.maxres[k] = max(self.maxres[k], v)

    # ---------------------------------------------------------------- initialisation
    def initialise(self, hours=15.0, dt=45.0):
        """Approach the operating point with quasi-steady linings and a shrunken bath, then restore full inventories."""
        ev, self.events = self.events, []
        cap = self.cap_mw; rain = self.rain
        self.warm = True
        av = self.av
        dry = av["wet_tph"] / 3.6 * (1 - self.mat.moisture_pct / 100)
        base = self.ore["n"] * dry
        mo = av["moisture_out"] / 100
        for D in self.dry:
            n = base.copy(); n[W] += dry * mo / (1 - mo) / MW[W]; D.n = n * D.tau; D.T = 340.0; D.H = float(D.n @ h(340.0))
        for K_ in self.kil:
            tau = K_.residence_s(av["rpm"]); N = K_.N
            Tp = np.interp(K_.x / self.pl.kiln.length_m, [0, 0.45, 0.6, 0.8, 1], [340, 370, 550, 850, 1120])
            red = self.red * av["carbon_tph"] / 3.6 / self.red_fc
            n = np.tile(base + red + self.flux * av["flux_tph"] / 3.6, (N, 1)) * tau[:, None]
            n[:, W] = np.interp(K_.x / self.pl.kiln.length_m, [0, 0.5], [dry * mo / (1 - mo) / MW[W], 0]) * tau
            K_.n = n; K_.T = Tp; K_.H = np.array([float(n[j] @ h(Tp[j])) for j in range(N)])
            K_.Tg = Tp + 250
        cal = self._guess_calcine(base)
        for F in self.fur:
            F.scale, F.scale_m = 0.08, 0.025
            p, _ = F._melt(cal)
            F.sl = p.copy(); F.sl[F_MET] = 0; F.sl[I["C"]] = 0
            F.sl *= F.m_slag_sp() / float(F.sl @ MW); F.Hs = float(F.sl @ h(1853.0))
            F.mt = np.zeros(NS); F.mt[F_MET] = p[F_MET]; F.mt *= F.m_metal_sp() / float(F.mt @ MW); F.Hm = float(F.mt @ h(1743.0))
            F.bk = cal * self.pl.furnace.bank_t * 1000 / float(cal @ MW); F.Hbk = float(F.bk @ h(1120.0))
        n = int(hours * 3600 / dt)
        for i in range(n):
            self._step(dt)
        for F in self.fur:
            k, km = 1 / F.scale, 1 / F.scale_m; F.scale = F.scale_m = 1.0
            ox = np.zeros(NS); ox[F_SLAG] = F.sl[F_SLAG]; hh = h(F.Ts)
            F.Hs += (k - 1) * float(ox @ hh); F.sl = F.sl + (k - 1) * ox
            F.mt = F.mt * km; F.Hm *= km
            kb = self.pl.furnace.bank_t * 1000 / max(float(F.bk @ MW), 1.0); F.bk = F.bk * kb; F.Hbk *= kb
        for X in self.trf:                                         # rebuild transit queue and surge bin at the steady calcine
            c, H = np.zeros(NS), 0.0
            for q in range(self.nk):
                j = self.trf.index(X)
                c = c + self.kout[q]["r"]["out_n"] * self.alloc[q][j]; H += self.kout[q]["r"]["out_H"] * self.alloc[q][j]
            X.q.clear(); X.bin_n = np.zeros(NS); X.bin_H = 0.0
            nd = int(self.delay_min * 60 / dt)
            for i in range(nd):
                X.q.append([self.t + (i + 1) * dt, c * dt, H * dt, self.t])
            m = float(c @ MW); f = self.pl.transfer.bin_init_t * 1000 / max(m, 1e-9)
            X.bin_n = c * f; X.bin_H = H * f; X.T_bin = solve_T(X.bin_n, X.bin_H) if m > 0 else 900.0
        self.warm = False
        self.duct_n = np.zeros(NS); self.duct_H = 0.0
        sp = [f.bin_init_t for f in [self.pl.transfer]][0]
        for _ in range(int(6 * 3600 / dt)):                        # settle at full inventory with real linings
            self._step(dt)
        for X in self.trf:                                         # start every run from the declared bin inventory
            m = float(X.bin_n @ MW)
            if m > 1:
                X.bin_n = X.bin_n * (sp * 1000 / m); X.bin_H *= sp * 1000 / m
        off = self.t; self.t = 0.0
        for X in self.trf:
            for p in X.q:
                p[0] -= off; p[3] -= off
        self.events = ev; self.taps = []; self.cap_mw = cap; self.rain = rain; self.log = []
        for F in self.fur:
            F.done = []; F.stap = F.mtap = None; F.next_s = 1800.0; F.next_m = 7200.0
        self.reset_ledger()

    def _guess_calcine(self, base):
        c = base.copy(); c[W] = 0
        fe = c[I["FeOOH"]] + 2 * c[I["Fe2O3"]] + 3 * c[I["Fe3O4"]] + c[I["FeO"]]
        for k in ("FeOOH", "Fe2O3", "Fe3O4"):
            c[I[k]] = 0
        c[I["FeO"]] = 0.93 * fe; c[I["Fe"]] = 0.07 * fe
        s = c[I["SERP"]]; c[I["SERP"]] = 0; c[I["Mg2SiO4"]] += s; c[I["MgSiO3"]] += s
        c[I["C"]] += self.av["carbon_tph"] / 3.6 / 12.011 * 0.45
        return c


F_MET = np.array([i for k, i in IX.items() if k.endswith("_m")])
F_SLAG = np.array([i for k, i in IX.items() if k.endswith("_l") and k != "H2O_l"])


def scenario_hash(sc: Scenario) -> str:
    d = sc.model_dump(mode="json"); d.pop("name", None)
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]
