"""Scenario execution: recording, synthetic instruments with faults, policies, result assembly."""
from __future__ import annotations
import math
import time
from collections import OrderedDict
import numpy as np
from ..config import CODE_REVISION, SCENARIO_VERSION, Scenario
from ..domain.assay import oxide_report
from ..domain.species import EL, EMASS, GAS, IX, MW, NS, elements_kg, h, HF
from ..units import gas as G
from ..units.furnace import metal_comp, slag_comp
from .meta import CV, MV, S as META
from .simulator import FAM, PlantSim, scenario_hash

I = IX
_cache: "OrderedDict[str, tuple]" = OrderedDict()


def warm_state(sc: Scenario, hidden=None) -> PlantSim:
    """Initialised plant for this scenario; identical starts are cached (bounded) and deep-copied."""
    import pickle
    d = sc.model_dump(mode="json")
    key = scenario_hash(Scenario(plant=sc.plant, materials=sc.materials, operation=sc.operation)) + repr(sorted((hidden or {}).items()))
    if key not in _cache:
        s = PlantSim(Scenario(plant=sc.plant, materials=sc.materials, operation=sc.operation), hidden)
        s.initialise()
        _cache[key] = pickle.dumps(s)              # in-process bytes made by this function only, never external data
        while len(_cache) > 12:
            _cache.popitem(last=False)
    s = pickle.loads(_cache[key]); _cache.move_to_end(key)
    s.sc = sc; s.events = sorted(sc.events, key=lambda e: e.t_min); s.ev_i = 0
    return s


def record(s: PlantSim) -> dict:
    nk, nf = s.nk, s.nf
    K_, D, X, F = s.kil[0], s.dry[0], s.trf[0], s.fur[0]
    ko, fo = s.kout, s.fout
    i = F.info; L = s.led
    r = {}
    wet = s.av["wet_tph"] * s.hold * nk; m = s.mat.moisture_pct
    r["wet_tph"] = wet; r["dry_tph"] = wet * (1 - m / 100); r["moisture_in"] = m; r["moisture_out"] = D.info["moisture_out"]
    r["evap_tph"] = sum(d.info["evap_tph"] for d in s.dry); r["hgg_mw"] = sum(d.info["hgg_mw"] for d in s.dry)
    r["dryer_Tin"], r["dryer_Tout"] = D.info["T_gas_in"], D.info["T_gas_out"]
    r["ore_Ni"], r["ore_Fe"] = s.mat.ore.Ni, s.mat.ore.Fe; r["ni_feed_tph"] = r["dry_tph"] * r["ore_Ni"] / 100
    r["kiln_mw_sp"] = s.av["kiln_mw"] * nk; r["burner_mw"] = sum(k["burner_kw"] for k in ko) / 1000 + s.hid["short_mw"] * nk
    r["carbon_tph"] = s.av["carbon_tph"] * s.hold * nk; r["flux_tph"] = s.av["flux_tph"] * s.hold * nk; r["rpm"] = s.av["rpm"]
    out = ko[0]["r"]["out_n"]; mo = float(out @ MW)
    r["calcine_T"] = float(K_.T[-1]) - 273.15; r["bed_Tmax"] = float(K_.T.max()) - 273.15; r["gas_Tmax"] = float(K_.Tg.max()) - 273.15
    r["offgas_T"] = ko[0]["r"]["T_off"] - 273.15; r["calcine_tph"] = sum(float(k["r"]["out_n"] @ MW) for k in ko) * 3.6
    r.update(calcine_report(out))
    r["shell_mw"] = sum(k["r"]["Q_shell"] for k in ko) / 1000; r["shell_Tmax"] = float(K_.Tw[:, 4].max()) - 273.15
    r["fill_max"] = float(K_.fill.max()) * 100; r["res_h"] = float(np.sum(K_.tau)) / 3600; r["gas_v"] = K_.vg
    g = G.fractions(ko[0]["r"]["gas"]); r["og_CO"], r["og_CO2"], r["og_O2"] = float(g["CO"]), float(g["CO2"]), float(g["O2"])
    r["dust_tph"] = sum(float(k["r"]["dust_n"] @ MW) for k in ko) * 3.6
    r["heat_resid"] = s.hid["short_mw"]; r["torque_idx"] = float((K_.n @ MW).sum() / 1e5 * (1 + 6 * K_.ring_m)); r["dustbin_t"] = float(s.db_n @ MW) / 1000
    r["transit_t"] = sum(x.transit_kg() for x in s.trf) / 1000; r["bin_t"] = sum(float(x.bin_n @ MW) for x in s.trf) / 1000; r["bin_T"] = X.T_bin - 273.15
    r["charge_tph"] = sum(f["charge"] for f in fo) * 3.6; r["holdback"] = 100 * s.hold
    P = sum(f["P"] for f in fo) / 1000; r["ef_mw"] = P; r["melt_tph"] = sum(s.meltf) * 3.6
    r["bank_t"] = sum(float(f.bk @ MW) for f in s.fur) / 1000; r["bank_T"] = F.Tb - 273.15; r["slag_T"] = F.Ts - 273.15; r["liq_T"] = i["Tliq"] - 273.15
    r["superheat"] = F.Ts - i["Tliq"]; r["metal_T"] = F.Tm - 273.15; r["freeboard_T"] = F.Tg - 273.15; r["visc"] = i["eta"]; r["cond"] = i["kappa"]
    r["z_metal"], r["z_slag"], r["z_bank"] = F.levels()
    r["slag_inv"] = float(F.sl @ MW) / 1000; r["metal_inv"] = float(F.mt @ MW) / 1000; r["char_kg"] = float(F.sl[I["C"]] * 12.011)
    e = i["el"]; r["I_kA"], r["pf"], r["mva"], r["R_mohm"], r["arc_pct"] = e["I"], e["PF"], e["MVA"], e["R"], 100 * e["farc"]
    r["freeze_mm"] = 1000 * F.freeze_m; r["q_side"], r["q_roof"], r["q_hearth"] = (sum(f.info[k] for f in s.fur) / 1000 for k in ("Qside", "Qroof", "Qhearth"))
    r["hearth_T"] = float(F.Th[0]) - 273.15; r["settle_min"] = F.tau_settle / 60
    for k, v in metal_comp(F.mt).items():
        r["m_" + k] = v
    sc = slag_comp(F.sl)
    r.update(s_SiO2=sc["SiO2"], s_MgO=sc["MgO"], s_FeO=sc["FeO_eq"], s_Al2O3=sc["Al2O3"], s_CaO=sc["CaO"], s_Cr2O3=sc["Cr2O3"], s_Ni=sc["Ni"], s_Nidis=sc["Ni_dissolved"], s_Nient=sc["Ni_entrained"], s_SM=sc["S_M"])
    mk, nk_, sk = (sum(getattr(f, a) for f in s.fur) for a in ("mkf", "nkf", "skf"))
    r["make_grade"] = 100 * nk_ / mk if mk > 1e-3 else None; r["alloy_tph"] = mk * 3.6; r["ni_tph"] = nk_ * 3.6; r["slag_tph"] = sk * 3.6
    loss = sk * r["s_Ni"] / 100
    r["rec_inst"] = 100 * nk_ / (nk_ + loss) if nk_ + loss > 1e-6 else None
    r["kwh_t_calc"] = 1000 * P / r["melt_tph"] if r["melt_tph"] > 1 else None; r["kwh_t_ni"] = 1000 * P / r["ni_tph"] if r["ni_tph"] > 0.05 else None
    r["gj_t_dry"] = (r["burner_mw"] + r["hgg_mw"]) * 3.6 / r["dry_tph"] if r["dry_tph"] > 0 else None
    co2 = s.co2_rate if hasattr(s, "co2_rate") else 0.0
    r["co2_tph"] = co2; r["co2_t_ni"] = co2 / r["ni_tph"] if r["ni_tph"] > 0.05 else None; r["so2_kgph"] = getattr(s, "so2_rate", 0.0) * 1000
    r.update(c_ore_dry=L["ore_dry_t"], c_calcine=L["calcine_t"], c_slag=L["slag_t"], c_metal=L["metal_t"], c_ni=L["ni_metal_t"], c_mwh=L["e_elec_GJ"] / 3.6, c_co2=L["co2_t"])
    r["res_mass"], r["res_elem"], r["res_energy"] = s.res_now["mass"], s.res_now["element"], s.res_now["energy"]
    return {k: (None if v is None or not math.isfinite(float(v)) else float(v)) for k, v in r.items()}


def calcine_report(n) -> dict:
    fe = {k: n[I[k]] * f for k, f in (("FeOOH", 1), ("Fe2O3", 2), ("Fe3O4", 3), ("FeO", 1), ("Fe", 1))}
    tot = sum(fe.values()); ni = n[I["Ni"]] + n[I["NiO"]]; m = float(n @ MW)
    f3 = fe["FeOOH"] + fe["Fe2O3"] + fe["Fe3O4"] * 2 / 3; f2 = fe["FeO"] + fe["Fe3O4"] / 3
    o0 = 1.5 * tot + ni; o1 = 1.5 * f3 + f2 + n[I["NiO"]]       # basis: all Fe as Fe(III), all Ni as NiO, end state metal
    w = n[I["H2O_l"]] + n[I["FeOOH"]] / 2 + 2 * n[I["SERP"]]
    return dict(calc_C=100 * n[I["C"]] * 12.011 / m, calc_Nimet=100 * n[I["Ni"]] / ni, calc_Femet=100 * fe["Fe"] / tot, calc_Fe2=100 * f2 / tot, calc_Fe3=100 * f3 / tot,
                calc_Ored=100 * (o0 - o1) / o0, calc_LOI=100 * w * 18.015 / m)


def snapshot(s: PlantSim) -> dict:
    K_, F = s.kil[0], s.fur[0]; r2 = lambda a, d=1: np.round(np.asarray(a, float), d).tolist()
    n = K_.n; fe = n[:, I["FeOOH"]] + 2 * n[:, I["Fe2O3"]] + 3 * n[:, I["Fe3O4"]] + n[:, I["FeO"]] + n[:, I["Fe"]]
    m = n @ MW; gp = K_.gas_prof; dry = gp.sum(1) - gp[:, G.H2O]; ni = n[:, I["Ni"]] + n[:, I["NiO"]]
    k = dict(x=r2(K_.x), Tb=r2(K_.T - 273.15), Tg=r2(K_.Tg - 273.15), Tw=r2(K_.Tw[:, 0] - 273.15), Ts=r2(K_.Tw[:, 4] - 273.15), wall=[r2(K_.Tw[:, j] - 273.15) for j in range(5)],
             fill=r2(100 * K_.fill, 2), Di=r2(K_.Di, 3), h2o=r2(100 * n[:, I["H2O_l"]] * 18.015 / m, 2), oh=r2(100 * (n[:, I["FeOOH"]] / 2 + 2 * n[:, I["SERP"]]) * 18.015 / m, 2),
             C=r2(100 * n[:, I["C"]] * 12.011 / m, 2), VM=r2(100 * n[:, I["VM"]] * 100.117 / m, 2), fe3=r2(100 * (n[:, I["FeOOH"]] + 2 * n[:, I["Fe2O3"]] + 2 * n[:, I["Fe3O4"]]) / fe, 1), fe2=r2(100 * (n[:, I["FeO"]] + n[:, I["Fe3O4"]]) / fe, 1),
             fe0=r2(100 * n[:, I["Fe"]] / fe, 2), ni0=r2(100 * n[:, I["Ni"]] / ni, 2), y=r2(100 * K_.y, 1),
             gas_dry={q: r2(100 * gp[:, j] / dry, 3) for j, q in enumerate(G.GASK) if q != "H2O"}, gas_wet={q: r2(100 * gp[:, j] / gp.sum(1), 3) for j, q in enumerate(G.GASK)},
             rq={f: r2(K_.rq[j], 3) for j, f in enumerate(FAM)}, Q={a: r2(b / 1000, 3) for a, b in K_.Q.items()}, tau_h=r2(np.cumsum(K_.tau) / 3600, 2))
    zm, zs, zb = F.levels()
    f = dict(z=[round(zm, 3), round(zs, 3), round(zb, 3)], Tm=round(F.Tm - 273.15, 1), Ts=round(F.Ts - 273.15, 1), Tb=round(F.Tb - 273.15, 1), Tg=round(F.Tg - 273.15, 1), Tliq=round(F.info["Tliq"] - 273.15, 1),
             Th=r2(F.Th - 273.15), Tw=r2(F.Tw - 273.15), freeze=round(F.freeze_m, 4), cover=round(F.info["cover"], 3), arc=round(F.info["el"]["farc"], 3), slag_tap=F.stap is not None, metal_tap=F.mtap is not None,
             bank={q: round(100 * float(F.bk[I[q]] * MW[I[q]]) / max(float(F.bk @ MW), 1), 2) for q in ("Fe", "Ni", "FeO", "NiO", "C", "SiO2")})
    return dict(kiln=k, furnace=f, arrivals=s.trf[0].arrivals(s.t, 7200, 600))


class Instruments:
    """Synthetic sensors. Truth is never exposed to control code; availability times are honoured."""
    NOISE = {"calcine_T": 4.0, "slag_T": 5.0, "bin_t": 1.0, "make_grade": 0.25, "s_Ni": 0.006, "hgg_mw": 0.15, "burner_mw": 0.2, "ef_mw": 0.05, "moisture_in": 0.5,
             "offgas_T": 3.0, "og_CO": 0.05, "shell_Tmax": 4.0, "shell_mw": 0.1, "wet_tph": 0.5, "heat_resid": 0.3}
    EVERY = {"slag_T": 30.0, "make_grade": 60.0, "s_Ni": 60.0, "heat_resid": 60.0}            # min between samples
    DELAY = {"make_grade": 60.0, "s_Ni": 60.0, "heat_resid": 60.0}                            # laboratory release delay, min
    STALE = {"calcine_T": 5, "slag_T": 75, "bin_t": 5, "make_grade": 190, "s_Ni": 190, "heat_resid": 190, "moisture_in": 30, "hgg_mw": 5, "burner_mw": 5, "ef_mw": 5}

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed); self.cur = {}; self.pend = []; self.last = {}; self.fault = {}; self.labs = []

    def scan(self, t_min, truth):
        for k, sd in self.NOISE.items():
            if truth.get(k) is None:
                continue
            ev = self.EVERY.get(k)
            if ev and k in self.last and t_min - self.last[k] < ev - 1e-6:
                continue
            self.last[k] = t_min
            v = truth[k] + sd * float(self.rng.standard_normal())
            f = self.fault.get(k)
            if f:
                if f[0] in ("missing", "failed"):
                    continue
                if f[0] == "stale":
                    continue
                if f[0] == "bias":
                    v += f[1]
                if f[0] == "drift":
                    v += f[1] * (t_min - f[2]) / 60
            d = self.DELAY.get(k, 0.0)
            if d:
                self.pend.append((t_min + d, k, v, t_min)); self.labs.append(dict(tag=k, sampled_min=t_min, released_min=t_min + d, value=v, version=1))
            else:
                self.cur[k] = (v, t_min, t_min)
        for p in [p for p in self.pend if p[0] <= t_min + 1e-9]:
            self.cur[p[1]] = (p[2], p[3], p[0]); self.pend.remove(p)

    def read(self, t_min):
        out = {}
        for k in self.NOISE:
            if k not in self.cur:
                out[k] = dict(value=None, age=None, quality="missing", sampled=None)
                continue
            v, ts, tr = self.cur[k]; age = t_min - ts
            out[k] = dict(value=v, age=age, quality="stale" if age > self.STALE.get(k, 30) else "good", sampled=ts)
        return out


def run(sc: Scenario, hidden: dict | None = None, controller=None, weather=None, progress=None, cancel=None, sim: PlantSim | None = None) -> dict:
    t_wall = time.time()
    s = sim or warm_state(sc, hidden)
    ins = Instruments(sc.sim.seed); dt = sc.sim.dt_s
    rows, times, snaps, moves, alarms = [], [], [], [], []
    ctl_every = sc.sim.control_min * 60; out_every = sc.sim.out_min * 60
    t_end = sc.sim.hours * 3600; next_out = 0.0; next_ctl = sc.sim.mpc_start_min * 60; next_scan = 0.0
    sensor_ev = sorted([e for e in sc.events if e.kind in ("sensor", "solver_timeout", "lab")], key=lambda e: e.t_min)
    co20, so20, t0 = 0.0, 0.0, 0.0
    s.co2_rate = 0.0
    s._run_events()
    first = True
    while True:
        if weather is not None:
            w = weather(s.t / 3600); s.rain = w["rain"]; s.op.wind_m_s = w["wind"]; s.op.ambient_C = w["ambient"]; s.hid["short_mw"] = w.get("short_mw", s.hid["short_mw"])
        if not first or True:
            if first:                                       # one zero-advance evaluation is not available: take one step first
                s.step(dt); first = False
        t_min = s.t / 60
        while sensor_ev and sensor_ev[0].t_min <= t_min:
            e = sensor_ev.pop(0)
            if e.kind == "sensor":
                a = str(e.value or "ok").split(":"); 
                if a[0] == "ok":
                    ins.fault.pop(e.target, None)
                else:
                    ins.fault[e.target] = (a[0], float(a[1]) if len(a) > 1 else 0.0, t_min)
            elif e.kind == "solver_timeout" and controller is not None:
                controller.force_timeout_until = t_min + (e.duration_min or 30)
        if s.t >= next_scan - 1e-6 or s.t >= next_out - 1e-6:
            tr = record(s)
            if s.t > t0 + 60:
                s.co2_rate = (s.led["co2_t"] - co20) / (s.t - t0) * 3600; s.so2_rate = (s.led["so2_t"] - so20) / (s.t - t0) * 3600
                tr["co2_tph"] = s.co2_rate; tr["co2_t_ni"] = s.co2_rate / tr["ni_tph"] if tr["ni_tph"] > 0.05 else None; tr["so2_kgph"] = 1000 * s.so2_rate
                if s.t - t0 >= 600:
                    co20, so20, t0 = s.led["co2_t"], s.led["so2_t"], s.t
            ins.scan(t_min, tr); next_scan = s.t + 300
            if s.t >= next_out - 1e-6:
                rows.append(tr); times.append(round(s.t / 60, 2)); snaps.append(snapshot(s)); next_out += out_every
                alarms += _alarms(s, tr, t_min, alarms)
                if progress:
                    progress(min(s.t / t_end, 1.0))
        if controller is not None and s.t >= next_ctl - 1e-6:
            meas = ins.read(t_min)
            applied = {k: s.av[k] for k in MV if s.av.get(k) is not None}
            if s.cap_mw is not None:
                applied["ef_mw"] = s.av["ef_mw"] = min(applied["ef_mw"], s.cap_mw)      # what the furnace really draws
            fut = weather if weather is not None else (lambda h_: dict(rain=s.rain, wind=s.op.wind_m_s, ambient=s.op.ambient_C))
            mv = controller.decide(t_min, meas, applied, dict(wet_tph=s.av["wet_tph"] * s.hold, moisture=meas["moisture_in"]["value"], power_cap=s.cap_mw, weather=fut, n_kilns=s.nk, n_furnaces=s.nf))
            mv["applied"] = bool(mv.get("apply")) and not sc.sim.shadow
            for k, v in (mv.get("apply") or {}).items() if not sc.sim.shadow else ():
                s.sp[k] = v
            moves.append(mv); next_ctl += ctl_every
        if cancel and cancel():
            raise InterruptedError("cancelled")
        if s.t >= t_end - 1e-6:
            break
        s.step(min(dt, t_end - s.t) if t_end - s.t > 1 else dt)
    res = assemble(sc, s, times, rows, snaps, alarms, moves, ins)
    res["wall_s"] = round(time.time() - t_wall, 2)
    return res


def _alarms(s, r, t, prev):
    out = []
    def a(code, cond, sev, msg):
        active = any(p["code"] == code and t - p["t_min"] < 60 for p in prev)
        if cond and not active:
            out.append(dict(code=code, t_min=round(t, 1), severity=sev, message=msg))
    F = s.fur[0]
    a("DRYER_WET", r["moisture_out"] > s.av["moisture_out"] + 1.5, "warning", "Dryer discharge is wetter than its set-point: heat or humidity limited")
    a("KILN_HOT", r["bed_Tmax"] > 1000, "serious", "Peak bed above 1000 degC: sintering and ring formation risk")
    a("CALCINE_COLD", r["calcine_T"] < 750, "warning", "Calcine below 750 degC: furnace power demand will rise")
    a("CALCINE_WATER", r["calc_LOI"] > 0.7, "serious", "Bound or free water in calcine: gas release hazard, refer to plant procedure")
    a("BIN_LOW", r["bin_t"] < 5, "warning", "Surge bin nearly empty: furnace starvation")
    a("BIN_HIGH", s.hold < 0.99, "warning", "Surge bin near capacity: kiln feed held back")
    a("SUPERHEAT_LOW", r["superheat"] < 40, "serious", "Slag superheat below 40 degC: tapping difficulty")
    a("SUPERHEAT_HIGH", r["superheat"] > 140, "serious", "Slag superheat above 140 degC: freeze lining at risk")
    a("FREEZE_THIN", r["freeze_mm"] < 15, "serious", "Freeze lining below 15 mm in the model: compare with cooler heat flux")
    a("BANK_LOW", r["bank_t"] < 0.45 * s.pl.furnace.bank_t * s.nf, "warning", "Calcine bank thin: open bath raises freeboard heat load")
    a("SLAG_DOMAIN", not F.info["valid"], "warning", "Slag outside the supported property domain: dependent advice blocked")
    a("TRAFO", r["mva"] > s.pl.furnace.trafo_mva, "serious", "Apparent power above transformer rating")
    a("FILL_HIGH", r["fill_max"] > 18, "warning", "Kiln fill above 18%: spill-back risk at the feed end")
    return out


def tap_row(tp):
    kg = float(tp["n"] @ MW); T = None
    if kg > 0:
        from ..domain.species import solve_T
        T = solve_T(tp["n"], tp["H"], 1800.0) - 273.15
    c = metal_comp(tp["n"]) if tp["phase"] == "metal" else slag_comp(tp["n"])
    return dict(event_id=tp["event_id"], phase=tp["phase"], furnace=tp.get("furnace", 0) + 1, start_min=round(tp["start_s"] / 60, 1), end_min=round(tp["end_s"] / 60, 1), tonnes=round(kg / 1000, 3), T_C=None if T is None else round(T, 1),
                comp={k: (None if v is None else round(float(v), 4)) for k, v in c.items()})


def stream_table(s: PlantSim) -> list[dict]:
    """Final instantaneous streams: t/h, temperature and composition."""
    k = s.kout[0]; f = s.fout[0]; out = []
    def solid(name, n, T):
        m = float(n @ MW); r = oxide_report(n); w = float(n[I["H2O_l"]]) * 18.015
        out.append(dict(stream=name, phase="solid", tph=m * 3.6, T_C=T, comp={q: (100 * v / m if m else None) for q, v in r.items()} | {"H2O_free": 100 * w / m if m else None}))
    def gas(name, g, T):
        t = sum(g); m = sum(x * w for x, w in zip(g, G.GMW)); fr = G.fractions(g)
        out.append(dict(stream=name, phase="gas", tph=m * 3.6, T_C=T, Nm3h=t * 22.414 * 3600, basis="dry vol% (273.15 K, 101.325 kPa)", comp={q: (None if v is None else float(v)) for q, v in fr.items()} | {"H2O_wet": 100 * g[G.H2O] / t if t else None}))
    amb = s.op.ambient_C
    mois = s.mat.moisture_pct / 100; w = s.av["wet_tph"] * s.hold / 3.6
    ore = s.ore["n"] * w * (1 - mois); ore = ore.copy(); ore[I["H2O_l"]] += w * mois / 18.015
    solid("Wet ore", ore, amb); solid("Reductant coal", s.red * k["red"], amb); solid("Kiln feed (with dust and flux)", k["feed"], s.dry[0].T - 273.15)
    solid("Kiln dust", k["r"]["dust_n"], None); solid("Calcine", k["r"]["out_n"], float(s.kil[0].T[-1]) - 273.15)
    gas("Kiln off-gas", k["r"]["gas"], k["r"]["T_off"] - 273.15); gas("Dryer off-gas", k["d"]["gas"], k["d"]["T_gas"] - 273.15); gas("Furnace off-gas", f["r"]["gas"], s.fur[0].Tg - 273.15)
    return out


def ledger(s: PlantSim) -> dict:
    L = s.led; n, H = s.inventory(); e1 = elements_kg(n)
    el = []
    for q, j in EL.items():
        ci, co = s.cum_in[j], s.cum_out[j]; op, cl = s.inv0[j], e1[j]
        if ci + op < 1e-6:
            continue
        r = ci - co - (cl - op)
        el.append(dict(element="Unresolved" if q == "X" else q, opening_t=op / 1e3, in_t=ci / 1e3, out_t=co / 1e3, closing_t=cl / 1e3, residual_t=r / 1e3, scale_t=max(ci + op, co + cl, 1) / 1e3, rel=abs(r) / max(ci + op, co + cl, 1), per_fresh=r / max(L["ore_dry_t"] * 1e3, 1)))
    fuel = L["e_fuel_kiln_GJ"] + L["e_fuel_hgg_GJ"]; Ein = fuel + L["e_red_GJ"] + L["e_elec_GJ"]
    losses = {k: L[k] for k in ("loss_dryer_GJ", "loss_kiln_GJ", "loss_transfer_GJ", "loss_roof_GJ", "loss_side_GJ", "loss_hearth_GJ", "loss_elec_GJ", "loss_dustbin_GJ")}
    dst = (s.E_now - s.H0) / 1e6
    # formation-enthalpy change of everything that crossed the boundary = chemistry between LHV release and products
    dHF = (float(s.n_now @ HF) - float(s.n0 @ HF)) / 1e6
    sens_acc = dst - dHF
    evap = L["evap_GJ"]
    out = L["sens_slag_GJ"] + L["sens_metal_GJ"] + L["sens_gas_GJ"]
    chem = Ein + L["sens_in_GJ"] - out - sum(losses.values()) - sens_acc - evap
    energy = dict(inputs={"Kiln fuel (LHV)": L["e_fuel_kiln_GJ"], "Dryer fuel (LHV)": L["e_fuel_hgg_GJ"], "Reductant + electrodes (LHV)": L["e_red_GJ"], "Electricity": L["e_elec_GJ"], "Sensible in feeds": L["sens_in_GJ"]},
                  outputs={"Water evaporation": evap, "Dehydration, calcination, reduction and unburnt": chem, "Slag heat": L["sens_slag_GJ"], "Alloy heat": L["sens_metal_GJ"], "Gas sensible heat": L["sens_gas_GJ"], "Dryer loss": losses["loss_dryer_GJ"], "Kiln shell loss": losses["loss_kiln_GJ"],
                           "Transfer + dust loss": losses["loss_transfer_GJ"] + losses["loss_dustbin_GJ"], "Furnace roof loss": losses["loss_roof_GJ"], "Furnace sidewall loss": losses["loss_side_GJ"], "Furnace hearth loss": losses["loss_hearth_GJ"], "Electrical loss": losses["loss_elec_GJ"], "Heat stored (inventory + linings)": sens_acc},
                  residual_GJ=(s.cumE - (s.E_now - s.H0)) / 1e6, scale_GJ=Ein, rel=s.res_now["energy"], reference="298.15 K, fuel LHV, water vapour product",
                  note="The chemistry line is the balance of formation enthalpies. The independent residual comes from the total-enthalpy ledger.")
    ni_open, ni_close = s.inv0[EL["Ni"]] / 1e3, e1[EL["Ni"]] / 1e3
    av = L["ni_in_t"] + ni_open - ni_close
    ni = dict(external_in_t=L["ni_in_t"], opening_t=ni_open, closing_t=ni_close, alloy_t=L["ni_metal_t"], slag_t=L["ni_slag_t"], stack_dust_t=L["ni_dust_t"], residual_t=L["ni_in_t"] - L["ni_metal_t"] - L["ni_slag_t"] - L["ni_dust_t"] - (ni_close - ni_open),
              fresh_ratio_pct=100 * L["ni_metal_t"] / L["ni_in_t"] if L["ni_in_t"] > 0 else None, stock_adjusted_pct=100 * L["ni_metal_t"] / av if av > 0.2 * L["ni_in_t"] else None,
              reason=None if av > 0.2 * L["ni_in_t"] else "AVAILABLE_NI_TOO_SMALL: inventory change dominates this period")
    mass = dict(inputs={"Wet ore": L["ore_wet_t"], "Reductant coal": L["reductant_t"], "Flux": L["flux_t"], "Kiln fuel": L["fuel_kiln_t"], "Dryer fuel": L["fuel_hgg_t"], "Electrodes": L["electrode_t"], "Air": L["air_t"]},
                outputs={"Slag tapped": L["slag_t"], "Alloy tapped": L["metal_t"], "Gas to stack": L["stack_gas_t"], "Dust to stack": L["stack_dust_t"]}, inventory_change_t=float((e1 - s.inv0).sum()) / 1e3)
    mass["residual_t"] = sum(mass["inputs"].values()) - sum(mass["outputs"].values()) - mass["inventory_change_t"]
    return dict(elements=el, energy=energy, nickel=ni, mass=mass, max_residual=s.maxres, tolerances=dict(mass=1e-6, element=1e-6, energy=1e-5))


def products(s, taps):
    out = {}
    for ph in ("metal", "slag"):
        ts = [t for t in s.taps if t["phase"] == ph]; n = sum((t["n"] for t in ts), np.zeros(NS)); kg = float(n @ MW)
        c = (metal_comp(n) if ph == "metal" else slag_comp(n)) if kg > 0 else {}
        out[ph] = dict(tonnes=kg / 1000, taps=len(ts), comp={k: (None if v is None else float(v)) for k, v in c.items()}, contained_Ni_t=float(n @ EMASS[:, EL["Ni"]]) / 1000)
    return out


def assemble(sc, s, times, rows, snaps, alarms, moves, ins):
    from .kpi import kpis
    for F in s.fur:                                           # taps still running at the end are reported as open
        for tp in (F.stap, F.mtap):
            if tp and float(tp["n"] @ MW) > 0:
                q = dict(tp); q["furnace"] = s.fur.index(F); q["event_id"] += "-open"; s.taps.append(q)
    taps = [tap_row(t) for t in sorted(s.taps, key=lambda t: t["start_s"])]
    for j, t in enumerate(taps):
        t["event_id"] = f"{'M' if t['phase'] == 'metal' else 'S'}{j + 1:03d}" + ("-open" if "open" in t["event_id"] else "")
    keys = list(rows[0]); nxt = []
    for j, F in enumerate(s.fur):
        a, b = float(F.sl @ MW), float(F.mt @ MW)
        for ph, run_, t_, m_, sp_, r_ in (("slag", F.stap, F.next_s, a, F.m_slag_sp(F.info["feo"]), F.skf), ("metal", F.mtap, F.next_m, b, F.m_metal_sp(), F.mkf)):
            w = max(1.02 * sp_ - m_, 0) / max(r_, 1e-3)
            nxt.append(dict(furnace=j + 1, phase=ph, running=run_ is not None, in_min=None if run_ else round(max(t_ - s.t, w, F.tap_hold[ph] - s.t, 0) / 60, 0), basis="tap interval, bath level and hold"))
    res = dict(next_taps=nxt, times=times, series={k: [r.get(k) for r in rows] for k in keys}, snapshots=snaps, taps=taps, alarms=alarms, events=s.log, moves=[{k: v for k, v in m.items() if k != "apply"} for m in moves],
               labs=ins.labs, ledger=ledger(s), products=products(s, taps), streams=stream_table(s), ore=dict(flag=s.ore["flag"], notes=s.ore["notes"], unresolved_pct=s.ore["unresolved_pct"], loi_pct=s.ore["loi_pct"], closure_pct=s.ore["closure_pct"]),
               provenance=dict(code_revision=CODE_REVISION, scenario_version=SCENARIO_VERSION, scenario_hash=scenario_hash(sc), source_basis="synthetic", parameters="provisional, literature-shaped; not plant-calibrated"))
    res["kpi"] = kpis(res, sc)
    return res
