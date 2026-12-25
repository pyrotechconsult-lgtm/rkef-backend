import math
import numpy as np
import pytest
from app.config import Event, Scenario
from app.domain import reactions as rx
from app.domain.assay import coal_species, ore_species, lhv
from app.domain.species import ATOMS, IX, MW, h, h_i, mass, solve_T, vec
from app.engine.run import run, warm_state
from app.engine.simulator import PlantSim
S = lambda **k: Scenario(**k)


def test_every_reaction_closes_by_integer_atoms():
    assert rx.STOICH.dtype.kind == "i" and not np.any(ATOMS.T @ rx.STOICH) and len(rx.RXN) >= 35
    assert np.abs(MW @ rx.STOICH).max() < 1e-9


# independent oracles: published linear dG(T) correlations typed here, not used by the model
@pytest.mark.parametrize("name,A,B,tol", [("wus_fe_CO", -17490, 21.0, 0.03), ("mag_wus_CO", 29790, -38.28, 0.05)])
def test_iron_gas_equilibria(name, A, B, tol):
    for T in (1073, 1173, 1273):
        k = math.exp(-(A + B * T) / (8.314 * T)); assert abs(rx.y_eq_CO(name, T) - 1 / (1 + k)) < tol


def test_landmark_temperatures():
    from scipy.optimize import brentq
    f = lambda n, a, b: brentq(lambda T: rx.dG0(n, T), a, b) - 273.15
    assert abs(f("boudouard", 700, 1300) - 705) < 25 and abs(f("calcite", 900, 1500) - 890) < 25 and abs(f("wgs", 800, 1500) - 820) < 40


def test_enthalpy_inverse_and_iron_heat():
    n = vec({"Fe": 2, "SiO2": 1, "CO2": .3})
    for T in (300, 900, 1800): assert abs(solve_T(n, float(n @ h(T))) - T) < 1e-4
    assert 350 < (h_i("Fe_m", 1873.15) - h_i("Fe", 298.15)) / 55.845 / 3.6 < 420        # kWh/t liquid iron, handbook ~380


def test_ore_speciation_and_basis():
    a = Scenario().materials.ore.model_dump(); o = ore_species(a); assert o["flag"] == "ok" and abs(mass(o["n"]) - 1) < 1e-9
    with pytest.raises(ValueError): ore_species({**a, "Ni": -1})
    assert ore_species({**a, "SiO2": 60, "MgO": 35})["flag"] == "infeasible"
    with pytest.raises(ValueError): coal_species(50, 40, 20, 10)
    assert 22 < lhv(coal_species(45, 38, 7, 10, .5)) / 1000 < 27


def test_closure_every_step():
    s = warm_state(S()); worst = dict(mass=0, element=0, energy=0)
    for _ in range(240):
        s.step(30); worst = {k: max(worst[k], s.res_now[k]) for k in worst}
    assert worst["mass"] < 1e-6 and worst["element"] < 1e-6 and worst["energy"] < 1e-5


def test_closure_under_hard_disturbances():
    ev = [Event(t_min=10, kind="ring", value=0.3), Event(t_min=20, kind="ore", target="moisture", value=42), Event(t_min=30, kind="power_cap", value=15, duration_min=90), Event(t_min=60, kind="ramp", target="kiln_mw", value=55, duration_min=30), Event(t_min=40, kind="delay", value=60), Event(t_min=50, kind="dust_return", value=0.1)]
    sc = S(); sc.sim.hours = 5; sc.events = ev; r = run(sc); m = r["ledger"]["max_residual"]
    assert m["mass"] < 1e-6 and m["element"] < 1e-6 and m["energy"] < 1e-5


def test_no_negative_inventory_and_heel(base_run):
    _, r = base_run; s = r["series"]
    assert min(s["metal_inv"]) > 100 and min(s["slag_inv"]) > 300 and min(s["bin_t"]) >= 0 and len(r["taps"]) >= 3


def test_feed_step_has_no_instant_effect_downstream():
    sc = S(); sc.sim.hours = 2; sc.sim.out_min = 1; a = run(sc)["series"]; sc.events = [Event(t_min=1, kind="ore", target="Ni", value=2.4)]; b = run(sc)["series"]
    i = 60; assert abs(a["bin_t"][15] - b["bin_t"][15]) < 1e-9 and abs(a["make_grade"][i] - b["make_grade"][i]) < 1e-5      # only the upwind scheme's numerical tail, below 1e-5 %
    d = Scenario().plant.transfer.delay_min
    s = warm_state(S()); s.sp["kiln_mw"] = 60; s.av["kiln_mw"] = 60; T0 = s.trf[0].T_bin
    q = warm_state(S())
    for _ in range(int(d * 2 - 2)): s.step(30); q.step(30)
    assert abs(s.trf[0].T_bin - q.trf[0].T_bin) < 1e-2 and s.kil[0].T[-1] > q.kil[0].T[-1] + 1


def last(ev=None, key="calcine_T", hrs=6, **op):
    sc = S(); sc.sim.hours = hrs; sc.sim.dt_s = 60; sc.events = ev or []
    for k, v in op.items(): setattr(sc.operation, k, v)
    return run(sc)["series"][key][-1]


def test_signed_responses():
    b = last(); assert last(kiln_mw=50.5) > b + 5 and last([Event(t_min=1, kind="set", target="wet_tph", value=108)]) < b - 5
    assert last([Event(t_min=1, kind="set", target="ef_mw", value=35)], "slag_T") > last(key="slag_T") + 5
    g = last(key="make_grade"); assert last(key="make_grade", carbon_tph=3.2) < g - 1
    assert last(key="rec_inst", carbon_tph=3.2) > last(key="rec_inst")                 # more iron in metal: lower grade, higher Ni recovery


def test_carbon_limited_reduction():
    sc = S(); sc.operation.carbon_tph = 0.3; sc.sim.hours = 6; r = run(sc); s = r["series"]
    # with almost no reductant the alloy make must collapse and slag Ni must rise
    assert s["alloy_tph"][-1] < 3.5 and s["s_Ni"][-1] > 0.3


def test_dryer_cannot_be_forced_dry():
    sc = S(); sc.materials.moisture_pct = 45; sc.plant.dryer.hgg_max_mw = 6; sc.sim.hours = 3; r = run(sc)
    assert r["series"]["moisture_out"][-1] > 22 and any(a["code"] == "DRYER_WET" for a in r["alarms"])


def test_time_and_mesh_refinement():
    def T(dt, n):
        sc = S(); sc.sim.hours = 6; sc.sim.dt_s = dt; sc.plant.kiln.cells = n; return run(sc)["series"]["calcine_T"][-1]
    a, b = T(60, 24), T(15, 24); assert abs(a - b) < 10
    t24 = T(30, 24); assert abs(t24 - T(30, 16)) < 12 and abs(t24 - T(30, 36)) < 12
    assert abs(t24 - T(30, 48)) < 25          # declared limitation: the finest mesh runs hotter because the bed is close to carbon ignition


def test_deterministic_replay(base_run):
    sc, r = base_run; q = run(sc); assert q["series"]["slag_T"] == r["series"]["slag_T"] and q["taps"] == r["taps"]


def test_rejected_step_rolls_back():
    s = warm_state(S()); s.step(30); t, Hb = s.t, s.fur[0].Hs; orig = s._check; n = [0]
    def bad():
        n[0] += 1
        if n[0] <= 2:
            from app.engine.simulator import StepFailure
            raise StepFailure("forced")
        orig()
    s._check = bad; dt = s.step(30); assert dt == 7.5 and abs(s.t - t - 7.5) < 1e-9 and s.res_now["energy"] < 1e-5


def test_several_kilns_and_furnaces():
    from app.presets import presets
    for k in ("feni_75_2k", "npi_rect_2f"):
        sc = S(**presets()[k]["scenario"]); sc.sim.hours = 3; r = run(sc); m = r["ledger"]["max_residual"]; assert m["element"] < 1e-6 and m["energy"] < 1e-5 and r["series"]["alloy_tph"][-1] > 4
    with pytest.raises(ValueError): S(plant=dict(n_kilns=2, allocation=[[1.0], [0.5]]))


def test_power_factor_not_applied_twice():
    from app.config import Furnace
    from app.units.furnace import FurnaceUnit
    e = FurnaceUnit(Furnace()).electrical(32000, 28.0); assert abs(3 * (e["I"] * 1000) ** 2 * e["R"] / 1000 / 1e6 - 32) < 1e-6
    assert abs(math.sqrt(3) * 900 * e["I"] * 1000 * e["PF"] / 1e6 - 32) < 1e-6


def test_reaction_set_degeneracy_is_known():
    """Kinetic rate laws may be linearly dependent, but the count must be declared and never change unnoticed."""
    import numpy as np
    from app.domain.reactions import RX
    from app.domain.species import IX, NS

    def rank(zone):
        rows = []
        for stoich, _family, used, _rate, _kind in RX.values():
            if zone in used:
                v = np.zeros(NS)
                for name, nu in stoich.items():
                    v[IX[name]] = nu
                rows.append(v)
        return len(rows), int(np.linalg.matrix_rank(np.array(rows)))
    assert rank("kiln") == (21, 16)
    assert rank("furnace") == (15, 11)


def test_slag_property_correlations_match_the_published_equations():
    """Lee et al., Metals 15 (2025) 1237: sigma regression and ln(eta/poise) = 1.5 - 2.1 ln(sigma) in the fully molten range."""
    import math
    from app.domain import properties as P
    assert abs(P.conductivity(1550, 55 / 30, 15) - 100 * (-3.35 + 1.21 * 30 / 55 + 0.0414 * 15 + 0.00196 * 1550)) < 1e-9
    for t in (1550, 1600):
        for feo, sm in ((17, 55 / 28), (15, 50 / 35), (7, 57 / 36), (7, 63 / 30)):
            eta = 0.1 * math.exp(1.5) * (P.conductivity(t, sm, feo) / 100) ** -2.1
            assert abs(P.viscosity(t, sm, feo) / eta - 1) < 0.15


def test_reference_case_sits_inside_published_ranges():
    import json, os
    sc = Scenario(); sc.sim.hours = 12; s = run(sc)["series"]
    with open(os.path.join(os.path.dirname(__file__), "..", "config", "literature.json"), encoding="utf-8") as f:
        lit = json.load(f)
    area = 3.14159 * sc.plant.furnace.hearth_d_m**2 / 4
    for it in lit["items"]:
        v = s[it["series"]][-1]
        if it.get("ratio"): v /= s[it["ratio"]][-1]
        if it.get("per"): v = 100 * v / s[it["per"]][-1]
        if it.get("perhearth"): v = 1000 * v / area
        tol = it.get("tol", 0)
        assert it["low"] - tol <= v <= it["high"] + tol, (it["name"], v)
    ids = {r["id"] for r in lit["references"]}
    assert all(x in ids for g in ("items", "changes", "kept") for i in lit[g] for x in i["refs"])
    assert all(r["url"].startswith("https://") for r in lit["references"])


def test_exchange_constant_fit_is_reproducible():
    import json, os
    with open(os.path.join(os.path.dirname(__file__), "..", "data", "literature", "partition_fit.json")) as f:
        d = json.load(f)
    k = Scenario().plant.furnace.k_ni_exchange
    assert d["K_mole_p5"] < k < 2 * d["K_mole"] and 0.3 < d["entrained_pct"] < 0.5


def test_calibration_inputs_act_in_the_expected_direction():
    def go(**f):
        sc = Scenario(); sc.sim.hours = 10; sc.sim.dt_s = 60
        for k, v in f.items(): setattr(sc.plant.kiln if hasattr(sc.plant.kiln, k) else sc.plant.furnace, k, v)
        s = run(sc)["series"]; return {k: s[k][-1] for k in ("calcine_T", "s_Ni", "arc_pct", "dust_tph", "s_Nient")}
    b = go()
    assert go(conv_coef=0.30)["calcine_T"] < b["calcine_T"] and go(settle_ref_min=40)["s_Nient"] > b["s_Nient"]
    assert go(k_ni_exchange=30)["s_Ni"] > b["s_Ni"] and go(bath_contact=0.9)["arc_pct"] > b["arc_pct"] and go(dust_pct=30)["dust_tph"] > b["dust_tph"]
