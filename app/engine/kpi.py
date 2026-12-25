"""KPI definitions with numerator, denominator, unit, boundary and a reason whenever a ratio is suppressed."""
from __future__ import annotations


def _r(num, den, scale=1.0, floor=1e-6):
    return None if num is None or den is None or den <= floor else scale * num / den


def kpis(res, sc) -> list[dict]:
    L = res["ledger"]; P = res["products"]; s = res["series"]; ni = L["nickel"]; hrs = res["times"][-1] / 60
    m = P["metal"]; e = L["energy"]["inputs"]; mwh = e["Electricity"] / 3.6; dry = s["c_ore_dry"][-1]; cal = s["c_calcine"][-1]
    made = sum(v for v in s["ni_tph"] if v is not None) / max(len(s["ni_tph"]), 1) * hrs
    al = sum(v for v in s["alloy_tph"] if v is not None) / max(len(s["alloy_tph"]), 1) * hrs
    slag_dry = P["slag"]["contained_Ni_t"]
    k = lambda key, label, v, unit, num, den, nu, du, bound, why=None: dict(key=key, label=label, value=v, unit=unit, numerator=num, denominator=den, num_unit=nu, den_unit=du, boundary=bound, reason=None if v is not None else (why or "ZERO_DENOMINATOR"))
    fuel = e["Kiln fuel (LHV)"] + e["Dryer fuel (LHV)"]
    tap = f"taps completed in {hrs:.1f} h"
    return [
        k("alloy_grade", "Alloy Ni grade, tapped", _r(m["contained_Ni_t"], m["tonnes"], 100), "%", m["contained_Ni_t"], m["tonnes"], "t Ni", "t alloy", tap + "; impurities included in alloy mass", "NO_METAL_TAP_IN_PERIOD"),
        k("saleable_ni", "Contained Ni tapped", m["contained_Ni_t"], "t", m["contained_Ni_t"], None, "t Ni", "", tap + "; acceptance is a site decision and is not applied"),
        k("recovery_make", "Ni recovery, make basis", s["rec_inst"][-1], "%", s["ni_tph"][-1], None, "t/h Ni to alloy", "t/h Ni to alloy + slag", "furnace, last hour (filtered)"),
        k("recovery_fresh", "Ni tapped / Ni fed", ni["fresh_ratio_pct"], "%", ni["alloy_t"], ni["external_in_t"], "t Ni", "t Ni", "whole plant; not stock-corrected"),
        k("recovery_stock", "Ni recovery, stock-adjusted", ni["stock_adjusted_pct"], "%", ni["alloy_t"], ni["external_in_t"] + ni["opening_t"] - ni["closing_t"], "t Ni", "t Ni available", "whole plant; opening and closing stock included", ni["reason"]),
        k("slag_ni", "Ni in tapped slag", _r(slag_dry, P["slag"]["tonnes"], 100), "%", slag_dry, P["slag"]["tonnes"], "t Ni", "t slag", tap + "; bulk assay, entrainment not added again", "NO_SLAG_TAP_IN_PERIOD"),
        k("slag_loss_ore", "Slag Ni loss per dry ore", _r(slag_dry, dry, 1000), "kg/t", slag_dry, dry, "t Ni", "t dry ore", "whole plant"),
        k("kwh_ore", "Electricity per dry ore", _r(mwh, dry, 1000), "kWh/t", mwh, dry, "MWh", "t dry ore", "furnace meter / ore fed in the same period"),
        k("kwh_calcine", "Electricity per calcine charged", _r(mwh, sum(v or 0 for v in s["charge_tph"]) / len(s["charge_tph"]) * hrs, 1000), "kWh/t", mwh, None, "MWh", "t calcine at furnace entry", "furnace"),
        k("kwh_ni", "Electricity per contained Ni made", _r(mwh, made, 1000, 0.05), "kWh/t", mwh, made, "MWh", "t Ni made", "make basis, so tap timing does not distort it"),
        k("kwh_alloy", "Electricity per alloy made", _r(mwh, al, 1000, 0.05), "kWh/t", mwh, al, "MWh", "t alloy made", "make basis"),
        k("fuel_ore", "Thermal fuel per dry ore", _r(fuel, dry), "GJ/t", fuel, dry, "GJ (LHV)", "t dry ore", "dryer + kiln, reductant reported separately"),
        k("co2_ni", "Direct CO2 per contained Ni made", _r(s["c_co2"][-1], made, 1, 0.05), "t/t", s["c_co2"][-1], made, "t CO2", "t Ni made", "Scope 1 from carbon balance; purchased power excluded (no factor supplied)"),
    ]
