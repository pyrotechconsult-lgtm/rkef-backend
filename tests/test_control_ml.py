import copy, json
import numpy as np
import pytest
from app.config import Event, Scenario
from app.control.identify import identify, gain_table
from app.control.mpc import MPC
from app.control.trials import build_controller, metrics
from app.engine.run import run
from app.estimation.observer import Observer
from app.estimation.reconcile import reconcile
from app.ml.features import row
from app.ml.model import PATH, HybridForecaster, ResidualModel, load


def go(ev=(), pol="mpc_physics", hrs=6, weather=None, seed=11, **sim):
    sc = Scenario(); sc.sim.hours = hrs; sc.sim.dt_s = 60; sc.events = list(ev); sc.sim.seed = seed
    for k, v in sim.items(): setattr(sc.sim, k, v)
    c = build_controller(sc, pol); return sc, run(sc, controller=c, weather=weather), c


def test_mpc_beats_fixed_on_feed_step():
    ev = [Event(t_min=60, kind="set", target="wet_tph", value=112)]
    sc, a, _ = go(ev, "fixed", 10); _, b, _ = go(ev, "mpc_physics", 10); ma, mb = metrics(a, sc), metrics(b, sc)
    assert mb["calcine_T_iae"] < 0.3 * ma["calcine_T_iae"] and mb["bin_t_iae"] <= ma["bin_t_iae"]


def test_moves_bounded_and_checked():
    _, r, c = go([Event(t_min=60, kind="ore", target="moisture", value=40)], hrs=8)
    mv = [m for m in r["moves"] if m["status"] == "MOVE"]; assert mv
    for m in mv:
        assert m["check"]["ok"] and all(abs(v) <= c.lim[k][2] + 1e-6 and c.lim[k][0] - 1e-6 <= m["proposed"][k] <= c.lim[k][1] + 1e-6 for k, v in m["move"].items())
    assert max(c.solve_ms) < 500


@pytest.mark.parametrize("tag", ["calcine_T", "bin_t", "burner_mw", "ef_mw"])
def test_missing_critical_signal_blocks_moves(tag):
    _, r, _ = go([Event(t_min=0, kind="sensor", target=tag, value="missing"), Event(t_min=150, kind="sensor", target=tag, value="ok")], hrs=4)
    for m in r["moves"]:
        if m["t_min"] < 150: assert m["status"] == "NO_MOVE" and m["reason"] == "STALE_DATA" and not m.get("proposed") and m["recovery"]
    assert any(m["reason"] != "STALE_DATA" for m in r["moves"] if m["t_min"] > 160)


def test_secondary_fault_does_not_block():
    _, r, _ = go([Event(t_min=30, kind="sensor", target="og_CO", value="drift:0.4")], hrs=3); assert all(m["reason"] != "STALE_DATA" for m in r["moves"])


def test_timeout_and_recovery():
    _, r, _ = go([Event(t_min=60, kind="solver_timeout", value=1, duration_min=30)], hrs=3)
    assert {m["reason"] for m in r["moves"] if 60 < m["t_min"] < 88} == {"SOLVER_TIMEOUT"} and r["moves"][-1]["reason"] != "SOLVER_TIMEOUT"


def test_infeasible_hard_ceiling_gives_no_move():
    m = identify(Scenario()); c = MPC(m); good = lambda v: dict(value=v, quality="good", age=0, sampled=0)
    z = {k: good(v) for k, v in dict(calcine_T=1150, slag_T=1565, bin_t=70, burner_mw=38, ef_mw=32, make_grade=18, s_Ni=.15, heat_resid=0, hgg_mw=11, moisture_in=32).items()}
    r = c.decide(30, z, dict(kiln_mw=49, ef_mw=32, carbon_tph=2.6, wet_tph=100), dict(moisture=32, power_cap=None, weather=lambda t: dict(rain=0, wind=2, ambient=30)))
    assert r["status"] == "NO_MOVE" and r["reason"] == "INFEASIBLE" and r["apply"] is None and r["binding"]


def test_shadow_mode_never_moves_the_plant():
    ev = [Event(t_min=60, kind="set", target="wet_tph", value=112)]; _, a, _ = go(ev, "fixed", 5); _, b, _ = go(ev, "mpc_physics", 5, shadow=True)
    assert a["series"]["calcine_T"] == b["series"]["calcine_T"] and any(m["status"] == "MOVE" and not m["applied"] for m in b["moves"])


def test_power_cap_respected():
    _, r, _ = go([Event(t_min=60, kind="power_cap", value=24, duration_min=120)], hrs=4); s = r["series"]; assert all(p <= 24 + 1e-6 for p, t in zip(s["ef_mw"], r["times"]) if 61 < t < 178)


def test_controllability_table_flags_insensitive_pairs():
    g = {(x["mv"], x["cv"]): x for x in gain_table(identify(Scenario()))}
    assert g["kiln_mw", "calcine_T"]["sensitive"] and g["kiln_mw", "calcine_T"]["gain_8h"] > 5 and g["ef_mw", "slag_T"]["sensitive"] and not g["ef_mw", "s_Ni"]["sensitive"] and g["carbon_tph", "make_grade"]["gain_8h"] < -2


# ---- learning
def test_artifact_integrity_and_quality():
    m = load(); c = m.d["card"]; M = c["metrics"]; assert M["hybrid"]["all"]["mae"] < 0.5 * M["persistence"]["all"]["mae"] < M["physics"]["all"]["mae"] and M["trees_only"]["all"]["mae"] > M["ridge"]["all"]["mae"]
    d = json.load(open(PATH)); d["trees"][0]["v"][0] += 1
    with pytest.raises(ValueError): ResidualModel(d)


def test_features_are_causal():
    w1 = lambda t: dict(rain=5.0 if t < 4 else 0.0, wind=2, ambient=28); w2 = lambda t: dict(rain=5.0, wind=2, ambient=28) if t < 4 else dict(rain=60.0, wind=9, ambient=20)
    assert row(w1, 3, 0, 10, .5, 38, 32) == row(w2, 3, 0, 10, .5, 38, 32)


def _ctx(w): return dict(moisture=32, weather=w, n_kilns=1)
MEAS = lambda v, t: dict(heat_resid=dict(value=v, quality="good", sampled=t), burner_mw=dict(value=38, quality="good"))


def test_out_of_support_disables_correction():
    f = HybridForecaster(load(), 60); r = f.forecast(60, MEAS(.5, 0), {}, _ctx(lambda t: dict(rain=400.0, wind=60, ambient=70)), 36, 10); assert not r["active"] and "OUT_OF_SUPPORT" in r["reason"]
    assert not f.forecast(60, dict(heat_resid=dict(value=None, quality="missing"), burner_mw=dict(value=38)), {}, _ctx(lambda t: dict(rain=0, wind=2, ambient=28)), 36, 10)["active"]


def test_bad_learner_is_rejected_by_drift_gate():
    f = HybridForecaster(load(), 60); w = lambda t: dict(rain=20.0 if t % 8 < 4 else 0.0, wind=2, ambient=28); act = []
    for k in range(1, 14): act.append(f.forecast(60 * k, MEAS(-0.5 - 0.02 * k, 60 * (k - 1)), {}, _ctx(w), 36, 10))      # plant behaves unlike training
    assert act[0]["active"] and not act[-1]["active"] and "DRIFT" in act[-1]["reason"]


# ---- estimation
def test_reconciliation_balances_and_flags():
    A = [[1, -1, -1]]; r = reconcile(["in", "a", "b"], [100, 61, 41], [2, 1, 1], A); x = [q["reconciled"] for q in r["rows"]]; assert abs(x[0] - x[1] - x[2]) < 1e-9 and r["consistent"]
    # hand solution: imbalance -2, V = 4+1+1 = 6, corrections = -R A' V^-1 imb = [+8/6, -2/6, -2/6]
    assert abs(x[0] - (100 + 8 / 6)) < 1e-9 and abs(x[1] - (61 - 2 / 6)) < 1e-9
    g = reconcile(["in", "a", "b"], [100, 90, 41], [2, 1, 1], A); assert not g["consistent"] and any(q["flag"] == "GROSS_ERROR_SUSPECT" for q in g["rows"])
    u = reconcile(["in", "a", "b"], [100, None, None], [2, 1, 1], A); assert [q["flag"] for q in u["rows"]][1:] == ["UNOBSERVABLE"] * 2
    s = reconcile(["in", "a", "b"], [100, 61, None], [2, 1, 1], A); assert abs(s["rows"][2]["reconciled"] - 39) < 1e-9


def test_observer_tracks_and_reports_rank():
    o = Observer(); assert o.observability()["rank"] == 6
    lost = o.observability([1, 2, 3, 4]); assert lost["rank"] < 6 and not lost["observable"]["Kiln heat shortfall"]
    rng = np.random.default_rng(0); T = 0.0; a = np.exp(-10 / 120)
    for k in range(200):
        T = a * T - (1 - a) * 15 * 2.0; r = o.step(dict(calcine_T=T + 4 * rng.standard_normal(), hgg_mw=.2 * rng.standard_normal(), slag_T=None, bin_t=rng.standard_normal(), s_Ni=None, heat_resid=2 + .3 * rng.standard_normal() if k % 6 == 0 else None))
    assert abs(r["x"][0] - 2) < 0.4 and r["nis"] < 3
