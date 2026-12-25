"""Cost and emissions from actual run quantities. Prices and factors are user inputs; a missing one yields null, never a default."""
from __future__ import annotations


def quantities(res):
    m = res["ledger"]["mass"]["inputs"]; e = res["ledger"]["energy"]["inputs"]; k = {x["key"]: x for x in res["kpi"]}
    return dict(ore_wet_t=m["Wet ore"], reductant_t=m["Reductant coal"], fuel_t=m["Kiln fuel"] + m["Dryer fuel"], flux_t=m["Flux"], electrode_t=m["Electrodes"], electricity_mwh=e["Electricity"] / 3.6, ni_made_t=k["kwh_ni"]["denominator"], ni_tapped_t=k["saleable_ni"]["value"], direct_co2_t=res["series"]["c_co2"][-1], hours=res["times"][-1] / 60)


ITEMS = [("ore_wet_t", "ore_per_wmt", "Ore"), ("reductant_t", "reductant_per_t", "Reductant"), ("fuel_t", "fuel_per_t", "Fuel"), ("flux_t", "flux_per_t", "Flux"), ("electrode_t", "electrode_per_t", "Electrodes"), ("electricity_mwh", "electricity_per_mwh", "Electricity")]


def evaluate(res, prices: dict, factors: dict, captive_share=0.0):
    q = quantities(res); rows, miss = [], []
    for a, p, n in ITEMS:
        v = prices.get(p); rows.append(dict(item=n, quantity=q[a], unit="MWh" if "mwh" in a else "t", price=v, cost=None if v is None else v * q[a]))
        if v is None: miss.append(n)
    dem = prices.get("demand_charge_per_h"); fx = prices.get("fixed_per_h")
    for n, v in (("Demand charge", dem), ("Fixed cost", fx)):
        rows.append(dict(item=n, quantity=q["hours"], unit="h", price=v, cost=None if v is None else v * q["hours"]))
    known = [r["cost"] for r in rows if r["cost"] is not None]; ni = q["ni_made_t"]
    tot = sum(known) if not miss else None
    val = prices.get("ni_value_per_t"); pay = prices.get("ni_payable_pct", 100.0)
    rev = None if val is None else val * ni * (pay if pay is not None else 100) / 100
    ef = factors.get("purchased_power_t_mwh"); s2 = None if ef is None else q["electricity_mwh"] * (1 - captive_share) * ef
    cap = factors.get("captive_power_t_mwh"); s1p = 0.0 if captive_share == 0 else (None if cap is None else q["electricity_mwh"] * captive_share * cap)
    s1 = q["direct_co2_t"]
    return dict(currency=prices.get("currency") or "USD", quantities=q, rows=rows, missing_prices=miss, total_cost=tot, partial_cost=sum(known) if known else None, cost_per_t_ni=None if tot is None or ni <= 0.05 else tot / ni, revenue=rev, margin=None if rev is None or tot is None else rev - tot,
                emissions=dict(direct_process_t=s1, captive_power_t=s1p, purchased_power_t=s2, total_t=None if s2 is None or s1p is None else s1 + s2 + s1p, per_t_ni=None if s2 is None or s1p is None or ni <= 0.05 else (s1 + s2 + s1p) / ni, ch4_n2o="not included: no factor supplied", notes=["Direct CO2 is the carbon balance of the run (fuel, reductant, electrodes, carbonate)", "Captive power fuel is counted only through its factor, so it is not double counted"]),
                excluded=["labour, maintenance, refractory, logistics, royalties, financing unless entered as fixed cost"], basis="make basis: contained Ni made during the run", status="illustrative arithmetic on synthetic quantities; not verified compliance or financial advice")
