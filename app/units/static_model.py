"""Steady-state design balance: closed-form species and enthalpy balance per kiln line. Independent of the dynamic engine except for
the thermochemical data, so the two can be compared."""
from __future__ import annotations
import math
import numpy as np
from ..config import Scenario
from ..domain import assay as As, properties as P
from ..domain.species import AW, GAS, HF, IX, MW, NS, T0, h
from .furnace import metal_comp, slag_comp

I = IX


def static_balance(sc: Scenario, calcine_T=880.0, calcine_C=3.0, ni_met=0.35, target_grade=18.0, slag_Ni=0.15, offgas_T=240.0, furnace_gas_T=900.0) -> dict:
    o, m, p = sc.operation, sc.materials, sc.plant
    n_l = p.n_kilns; D = o.wet_tph * (1 - m.moisture_pct / 100); mo = p.dryer.moisture_out_pct / 100
    ore = As.ore_species(m.ore.model_dump(), m.mineral_host); n = ore["n"] * D * 1000                            # kmol/h
    e_ni = D * 1000 * m.ore.Ni / 100; e_fe = D * 1000 * m.ore.Fe / 100
    r = m.reductant; red_kg = o.carbon_tph * 1000 / (r.fc / 100); red = As.coal_species(r.fc, r.vm, r.ash, r.moisture, r.s) * red_kg
    flx = o.flux_tph * 1000 / As.M["CaO"]
    # calcine: dehydrated, Fe as FeO, declared Ni metallisation
    sol = n + red; fe = sol[I["FeOOH"]] + 2 * sol[I["Fe2O3"]] + 3 * sol[I["Fe3O4"]] + sol[I["FeO"]]
    c = sol.copy(); s = c[I["SERP"]]
    for k in ("FeOOH", "Fe2O3", "Fe3O4", "SERP", "VM", "H2O_l", "C"):
        c[I[k]] = 0
    c[I["FeO"]] = fe; c[I["Mg2SiO4"]] += s; c[I["MgSiO3"]] += s; c[I["CaO"]] += flx
    x = ni_met * c[I["NiO"]]; c[I["NiO"]] -= x; c[I["Ni"]] += x
    mass0 = float(c @ MW); c[I["C"]] = calcine_C / (100 - calcine_C) * mass0 / 12.011
    cal = float(c @ MW)
    # metal and slag from grade and slag-Ni targets (iterate slag mass)
    slag = 0.8 * cal
    for _ in range(40):
        ni_s = slag * slag_Ni / 100; ni_m = e_ni - ni_s; met = ni_m / (target_grade / 100); other = 0.012 * met; fe_m = met - ni_m - other
        slag = mass0 - c[I["NiO"]] * 15.999 - fe_m * 15.999 / AW["Fe"] - met
    fe_tot = fe * AW["Fe"]; feasible = 0 < fe_m < fe_tot
    nfe = fe_m / AW["Fe"]; C_need = (nfe + c[I["NiO"]]) * 12.011
    C_have = c[I["C"]] * 12.011 + p.furnace.electrode_kg_t * cal / 1000
    # slag chemistry and temperatures
    gang = As.oxide_report(c); feo = (fe_tot - fe_m) / AW["Fe"] * As.M["FeO"]; sm = gang["SiO2"] / max(gang["MgO"], 1e-9); pfeo = 100 * feo / slag
    Tl = float(P.liquidus_C(sm, pfeo, 100 * gang["Al2O3"] / slag, 100 * gang["CaO"] / slag)); Ts, Tm = Tl + 75, Tl - 25
    # kiln + dryer heat (kW), 298 K LHV reference
    w0 = o.wet_tph * m.moisture_pct * 10; w1 = D * 1000 * mo / (1 - mo)
    evap_d, evap_k = (w0 - w1) / 3600, (w1 + red_kg * r.moisture / 100) / 3600
    cph2o = 1.95; Hc = float(c @ (h(calcine_T + 273.15) - h(T0))) / 3600
    dhy = (sol[I["FeOOH"]] / 2 * 52.6e3 + s * 128.7e3) / 3600; red_h = (fe * 0.96 * 0.5 * 50e3 + x * 129e3) / 3600                # MO + C -> M + CO type endotherms, kiln share
    gas_kg = 0
    fuel_lhv = As.lhv(As.FUELS[m.fuel_type](m.fuel.model_dump())); o2 = As.o2_need(As.FUELS[m.fuel_type](m.fuel.model_dump()))
    red_burn = As.lhv(red) / 3600 - c[I["C"]] * 393.5e3 / 3600                  # carbon that stays in calcine does not burn
    Lk = p.kiln; shell = 0.0
    R = Lk.brick_m / (1.9e-3) + (Lk.insul_m / 0.14e-3) + 1 / 0.022
    shell = math.pi * Lk.shell_d_m * Lk.length_m * (900 - o.ambient_C) / R
    leak = (Lk.leak_hood_kg_s + Lk.leak_feed_kg_s) * 1.05 * (offgas_T - 25)
    base_k = Hc + evap_k * (2442 + cph2o * (offgas_T - 25)) + dhy + red_h + shell + leak - red_burn
    gas_per_kw = (o2 * Lk.excess_air / 0.21 * 28.85 + 1) * 1.12 * (offgas_T - 25) / fuel_lhv; red_gas = red_kg / 3600 * 9.5 * 1.1 * (offgas_T - 25)
    kiln_kw = (base_k + red_gas) / max(1 - gas_per_kw, 0.3)
    dry_kw = (evap_d * 2560 + D * 1000 / 3600 * 0.95 * 45 + w1 / 3600 * 4.19 * 45) / 0.93
    offg = kiln_kw * gas_per_kw + red_gas + leak + evap_k * cph2o * (offgas_T - 25); recyc = 0.72 * p.dryer.recycle_offgas * offg
    hgg = max(dry_kw - recyc, 0) / 0.80
    # furnace
    sl = np.zeros(NS); sl[I["FeO_l"]] = feo / As.M["FeO"]; sl[I["NiO_l"]] = ni_s / AW["Ni"]
    for a, b in (("SiO2", "SiO2_l"), ("MgO", "MgO_l"), ("Al2O3", "Al2O3_l"), ("CaO", "CaO_l"), ("Cr2O3", "Cr2O3_l"), ("MnO", "MnO_l"), ("TiO2", "TiO2_l")):
        sl[I[b]] = gang[a] / As.M[a]
    sl[I["INERT_l"]] = c[I["INERT"]]
    mt = np.zeros(NS); mt[I["Fe_m"]] = nfe; mt[I["Ni_m"]] = ni_m / AW["Ni"]
    co = nfe + max(c[I["NiO"]] - ni_s / AW["Ni"], 0)
    cin = c.copy(); cin[I["C"]] = co
    Hin = float(cin @ h(calcine_T - 70 + 273.15)); Hout = float(sl @ h(Ts + 273.15) + mt @ h(Tm + 273.15)) + co * (HF[I["CO"]] + 30.5 * (furnace_gas_T - 25))
    A = math.pi * p.furnace.hearth_d_m**2 / 4 if p.furnace.shape == "round_3" else p.furnace.rect_length_m * p.furnace.hearth_d_m
    loss = p.furnace.roof_h_kw_m2k * 1.8 * A * (furnace_gas_T + 150) + 0.0024 * A * 1000 / 1000 * 1000 + math.pi * p.furnace.hearth_d_m * p.furnace.slag_depth_m * 21
    post = 0.40 * co * 283e3 / 3600
    ef = (n_l * ((Hout - Hin) / 3600) + p.n_furnaces * loss - n_l * post) / (1 - p.furnace.loss_elec)
    ef_f = ef / p.n_furnaces
    # sizing guidance
    dens = P.slag_density(pfeo); resid = 3.0; vol = cal / 1000 * 1.15 / Lk.bed_density * 1000 * resid; L_rec = vol / 0.10 / (math.pi * (Lk.shell_d_m - 0.52) ** 2 / 4)
    pd = ef_f / A
    sc_ = {**{k: 100 * gang[k] / slag for k in ("SiO2", "MgO", "Al2O3", "CaO", "Cr2O3", "MnO")}, "FeO": pfeo, "Ni": slag_Ni, "S_M": sm}
    t = lambda v: v / 1000
    return dict(
        feasible=bool(feasible and C_have >= 0.98 * C_need), basis="per kiln line unless stated; steady state, 298.15 K LHV reference",
        reasons=[q for q in (None if feasible else "Target grade needs more iron than the ore contains (or none)", None if C_have >= 0.98 * C_need else f"Carbon short by {C_need - C_have:.0f} kg/h for this grade: raise reductant or accept a higher Ni grade", None if ore["flag"] == "ok" else "; ".join(ore["notes"])) if q],
        streams_tph=dict(wet_ore=o.wet_tph, dry_ore=D, water_in=t(w0), water_evaporated_dryer=t(w0 - w1), dryer_discharge=D + t(w1), reductant=t(red_kg), flux_CaO=o.flux_tph, calcine=t(cal), slag=t(slag), alloy=t(met), contained_Ni=t(ni_m), furnace_CO=t(co * 28.01)),
        alloy=dict(Ni=target_grade, Fe=100 * fe_m / met, minor=1.2), slag=sc_, recovery=dict(Ni=100 * ni_m / e_ni, Fe=100 * fe_m / fe_tot),
        carbon=dict(needed_kg_h=C_need, available_kg_h=C_have, ratio=C_have / max(C_need, 1e-9)),
        temperatures=dict(liquidus=Tl, slag=Ts, metal=Tm, liquidus_uncertainty=P.LIQ_UNC, slag_in_domain=P.in_domain(sm, pfeo, sc_["Al2O3"], sc_["CaO"])),
        kiln_heat_kw=dict(calcine_sensible=Hc, evaporation=evap_k * 2442, dehydroxylation=dhy, reduction=red_h, shell=shell, offgas=offg, reductant_combustion=-red_burn, burner=kiln_kw),
        dryer_heat_kw=dict(duty=dry_kw, recycled_gas=recyc, generator=hgg), pyro_fuel_mw=(kiln_kw + hgg) / 1000, furnace_mw=ef_f / 1000, furnace_loss_mw=loss / 1000,
        kwh_t_calcine=ef / (n_l * t(cal)) , kwh_t_ni=ef / (n_l * t(ni_m)), kwh_t_alloy=ef / (n_l * t(met)), fuel_gj_t_dry=(kiln_kw + hgg) * 3.6 / 1000 / D, annual_ni_t=t(ni_m) * 24 * 330 * n_l,
        sizing=dict(kiln_length_for_3h_m=L_rec, configured_length_m=Lk.length_m, hearth_power_density_kw_m2=pd, published_density_range=[94, 329], hearth_d_at_170_kw_m2=math.sqrt(4 * ef_f / 170 / math.pi), trafo_mva_required=ef_f / 1000 / 0.92 * 1.1, configured_mva=p.furnace.trafo_mva, slag_retention_h=A * p.furnace.slag_depth_m * dens / (n_l * slag / p.n_furnaces)))
