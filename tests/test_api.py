import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from .conftest import wait
REF = dict(product="FeNi", wet_tph=100, moisture_pct=32, ni_pct=1.8, fe_pct=17, carbon_tph=2.6, flux_tph=2, kiln_mw=49, ef_mw=32, hybrid=True, stale=False)


def mk(c, h=3, pol="fixed", **k):
    r = c.post("/api/v1/runs", json=dict(name="t", sim=dict(hours=h, policy=pol, dt_s=60), **k)); assert r.status_code == 202, r.text; return r.json()["id"]


@pytest.fixture(scope="module")
def rid(client):
    i = mk(client, 6, "mpc_hybrid", events=[dict(t_min=60, kind="set", target="wet_tph", value=110)]); assert wait(client, i)["status"] == "done"; return i


def test_health_ready_config(client):
    assert client.get("/health").json()["status"] == "ok" and client.get("/ready").json()["status"] == "ready"
    c = client.get("/api/v1/config").json(); assert "ADVISORY" not in c["allowed_modes"] and len(c["presets"]) == 5 and c["series"]["slag_T"]["unit"] == "degC" and c["limits"]["plant.kiln.brick"]["options"]


def test_reference_case(client):
    r = client.post("/api/v1/simulate", json=REF); assert r.status_code == 200; d = r.json()
    assert set(("case", "mode", "model", "baseline", "controlled")) <= set(d) and abs(d["case"]["dry_tph"] - 68) < 1e-9 and abs(d["case"]["ni_feed_tph"] - 1.224) < 1e-9
    for t in (d["baseline"], d["controlled"]): assert len(t["elapsed_min"]) == len(t["kiln_T_C"]) and max(t["energy_residual"]) < 1e-5
    assert 820 < d["baseline"]["kiln_T_C"][-1] < 930 and 14 < d["baseline"]["make_grade_pct"][-1] < 21 and "NaN" not in r.text


def test_stale_reference_never_moves(client):
    d = client.post("/api/v1/simulate", json=REF | dict(stale=True)).json(); assert all(m["status"] == "NO_MOVE" and m["reason"] == "STALE_DATA" for m in d["controlled"]["mpc"]) and d["controlled"]["kiln_mw"] == d["baseline"]["kiln_mw"]


@pytest.mark.parametrize("bad", [dict(moisture_pct=95), dict(ni_pct=-1), dict(wet_tph=0), dict(extra=1), dict(product="matte"), dict(ni_pct="a")])
def test_invalid_inputs_422(client, bad):
    r = client.post("/api/v1/simulate", json=REF | bad); e = r.json()["error"]; assert r.status_code == 422 and e["field"] and e["correlation_id"] and e["remediation"]


def test_nan_rejected(client):
    r = client.post("/api/v1/simulate", content=json.dumps(REF | dict(ni_pct=float("nan"))), headers={"content-type": "application/json"}); assert r.status_code == 422


def test_unknown_and_conflicts(client, rid):
    assert client.get("/api/v1/runs/doesnotexist").status_code == 404 and client.get("/api/v1/nope").status_code == 404
    e = dict(event_id="e1", t_min=120, kind="set", target="ef_mw", value=33)
    assert client.post(f"/api/v1/runs/{rid}/events", json=dict(base_version=9, events=[e])).status_code == 409


def test_run_surfaces(client, rid):
    d = client.get(f"/api/v1/runs/{rid}/result").json(); assert d["ledger"]["max_residual"]["energy"] < 1e-5 and d["snapshots"][0]["kiln"]["Tb"] and d["streams"]
    h = client.get(f"/api/v1/runs/{rid}/history", params=dict(keys="slag_T,bin_t", size=5, page=2)).json(); assert len(h["time_min"]) == 5 and h["series"]["slag_T"]["unit"] == "degC"
    assert client.get(f"/api/v1/runs/{rid}/history", params=dict(keys="zz")).status_code == 422
    b = client.get(f"/api/v1/runs/{rid}/balances").json(); assert abs(b["ledger"]["nickel"]["residual_t"]) < 1e-9
    f = client.get(f"/api/v1/runs/{rid}/field").json(); assert f["furnace"]["shell_side_max"] < 250 and len(f["furnace"]["T"]) == len(f["furnace"]["z"])
    assert client.get(f"/api/v1/runs/{rid}/observer").json()["observability"]["rank"] == 6
    assert client.get(f"/api/v1/runs/{rid}/reconcile").json()["rows"] and not client.get(f"/api/v1/runs/{rid}/reconcile", params=dict(gross="Ni fed")).json()["consistent"]


def test_replay_hides_unreleased_labs(client, rid):
    a = client.get(f"/api/v1/runs/{rid}/replay", params=dict(t_min=90)).json(); assert all(l["released_min"] <= 90 for l in a["labs_released"]) and any(l["due_min"] > 90 for l in a["labs_pending"])


def test_lab_revision_is_versioned(client):
    i = mk(client, 4, events=[dict(t_min=200, kind="lab", target="s_Ni", value=0.21, event_id="rev1")]); wait(client, i)
    a, b = (client.get(f"/api/v1/runs/{i}/replay", params=dict(t_min=t)).json() for t in (190, 210)); assert a["latest"]["s_Ni"]["version"] == 1 and any(l["version"] == 2 and l["value"] == 0.21 for l in b["labs_released"])


def test_exports(client, rid):
    c = client.get(f"/api/v1/runs/{rid}/export?format=csv"); L = c.text.splitlines(); assert L[0].startswith("# run_id") and any(l.startswith("time_min,") for l in L) and "attachment" in c.headers["content-disposition"]
    p = client.get(f"/api/v1/runs/{rid}/export?format=pdf"); assert p.content[:5] == b"%PDF-" and p.content.rstrip().endswith(b"%%EOF")
    assert client.get(f"/api/v1/runs/{rid}/export?format=json").json()["ledger"]


def test_events_idempotent_and_versioned(client):
    i = mk(client, 2); wait(client, i); q = dict(base_version=1, events=[dict(event_id="p1", t_min=30, kind="set", target="ef_mw", value=30)])
    assert client.post(f"/api/v1/runs/{i}/events", json=q).json()["version"] == 2; r = wait(client, i); assert r["version"] == 2 and r["status"] == "done"
    assert client.post(f"/api/v1/runs/{i}/events", json=q).json()["duplicate"]
    a, b = (client.get(f"/api/v1/runs/{i}/result", params=dict(version=v)).json()["series"]["ef_mw"][-1] for v in (1, 2)); assert a == 32 and b == 30     # the original prediction is preserved
    assert client.post(f"/api/v1/runs/{i}/events", json=dict(base_version=2, events=[dict(t_min=1, kind="set", target="ef_mw", value=30)])).status_code == 422


def test_idempotency_key(client):
    h = {"Idempotency-Key": "abc"}; a = client.post("/api/v1/runs", json=dict(sim=dict(hours=1)), headers=h).json(); b = client.post("/api/v1/runs", json=dict(sim=dict(hours=1)), headers=h).json(); assert a["id"] == b["id"] and b["repeated"]; wait(client, a["id"])


def test_mpc_review_cycle(client, rid):
    r = client.post(f"/api/v1/runs/{rid}/mpc/solve", json=dict()).json(); m = r["result"]; assert m["status"] in ("MOVE", "HOLD", "NO_MOVE") and len(r["times_min"]) == 36
    if m["status"] == "MOVE":
        u = f"/api/v1/recommendations/{r['recommendation_id']}/review"; assert m["high_fidelity"]["ok"]
        assert client.post(u, json=dict(decision="accept", reason="within plan", version=7)).status_code == 409
        a = client.post(u, json=dict(decision="accept", reason="within plan", version=1)).json(); assert a["equipment_written"] is False
        assert client.post(u, json=dict(decision="reject", reason="second thoughts", version=2)).status_code == 409
    L = client.get(f"/api/v1/runs/{rid}/recommendations").json(); assert L["audit"]["ok"]
    assert client.post("/api/v1/recommendations/none/review", json=dict(decision="accept", reason="xxx", version=1)).status_code == 404


def test_forecast(client, rid):
    f = client.post(f"/api/v1/runs/{rid}/forecast", json=dict(hours=2, moves=dict(ef_mw=34))).json(); assert f["proposed"]["slag_T"][-1] > f["no_change"]["slag_T"][-1] and all(a <= b for a, b in zip(*f["scenario_range"]["calcine_T"]))


def test_cancel(client):
    i = mk(client, 48); j = mk(client, 48); assert client.post(f"/api/v1/runs/{j}/cancel").status_code == 200; assert client.post(f"/api/v1/runs/{i}/cancel").status_code == 200
    assert wait(client, i)["status"] == "cancelled" and wait(client, j)["status"] == "cancelled" and client.get(f"/api/v1/runs/{j}/result").status_code == 409


def test_parallel_runs_are_isolated(client):
    def one(p): i = mk(client, 2, operation=dict(ef_mw=p)); wait(client, i); return client.get(f"/api/v1/runs/{i}/result").json()["series"]["ef_mw"][-1]
    with ThreadPoolExecutor(2) as ex: assert list(ex.map(one, (28, 35))) == [28, 35]


def test_cors(client):
    h = lambda o: client.options("/api/v1/simulate", headers={"Origin": o, "Access-Control-Request-Method": "POST"}).headers.get("access-control-allow-origin")
    assert h("https://desk.example.com") == "https://desk.example.com" and h("https://evil.example") is None


def test_no_actuator_route(client):
    p = client.get("/openapi.json").json()["paths"]; assert not [k for k in p if any(w in k.lower() for w in ("write", "actuat", "setpoint", "opcua", "plc", "command"))]


def test_static_blend_thermo_models(client):
    s = client.post("/api/v1/static", json=dict(target_grade=17)).json(); assert s["feasible"] and abs(s["furnace_mw"] - 32) < 4 and abs(s["pyro_fuel_mw"] - 49) < 6
    assert not client.post("/api/v1/static", json=dict(target_grade=5.5)).json()["feasible"]
    lots = [dict(name="A", moisture_pct=30, assay=dict(Ni=2, Fe=14, SiO2=42, MgO=24), wet_tph=60, stock_t=9000), dict(name="B", moisture_pct=36, assay=dict(Ni=1.5, Fe=26, SiO2=30, MgO=14), wet_tph=40)]
    b = client.post("/api/v1/blend", json=dict(lots=lots, dry_target_tph=68, limits=dict(Ni=[1.7, None], S_M=[1.5, 2.2]))).json(); assert b["optimum"]["status"] == "OPTIMAL"
    x = client.post("/api/v1/blend", json=dict(lots=lots, dry_target_tph=68, limits=dict(Ni=[1.95, None], Fe=[22, None]))).json(); assert x["optimum"]["status"] == "INFEASIBLE" and x["optimum"]["conflicts"]
    assert len(client.get("/api/v1/thermo").json()["reactions"]) >= 35; m = client.get("/api/v1/models").json(); assert m["residual"]["card"]["approval"].startswith("synthetic") and len(m["predictors"]) == 5


def test_economics_nulls(client, rid):
    u = f"/api/v1/runs/{rid}/economics"; a = client.post(u, json=dict()).json(); assert a["total_cost"] is None and "Ore" in a["missing_prices"] and a["emissions"]["purchased_power_t"] is None
    p = dict(ore_per_wmt=40, reductant_per_t=120, fuel_per_t=80, flux_per_t=60, electrode_per_t=900, electricity_per_mwh=60); b = client.post(u, json=dict(prices=p, factors=dict(purchased_power_t_mwh=0.8))).json(); assert b["total_cost"] > 0 and abs(b["total_cost"] - sum(r["cost"] or 0 for r in b["rows"])) < 1e-6
    assert client.post(u, json=dict(prices=dict(ore_per_wmt=-4))).status_code == 422


def test_import(client):
    t = client.get("/api/v1/templates/materials").text; v = lambda n, c: client.post("/api/v1/import/validate", json=dict(template=n, csv=c)).json(); assert v("materials", t)["ok"]
    bad = v("materials", t.replace("LOT-001,SP-A,8000,32,1.8", "LOT-001,SP-A,-5,132,abc")); assert bad["rejected_count"] == 1 and {r["field"] for r in bad["rejected"]} == {"wet_t", "moisture_pct_wet", "Ni_pct_dry"} and all(r["suggestion"] for r in bad["rejected"])
    lab = client.get("/api/v1/templates/lab_results").text; assert v("lab_results", lab)["ok"] and not v("lab_results", lab.replace("2026-12-01T10:00:00Z", "2026-12-01T10:00:00"))["ok"]
    for n in [q["name"] for q in client.get("/api/v1/templates").json()["templates"]]: assert v(n, client.get(f"/api/v1/templates/{n}").text)["header_error"] is None


def test_reference_response_matches_stored_fixture(client):
    import os
    d = os.path.join(os.path.dirname(__file__), "..", "docs", "fixtures"); q = json.load(open(os.path.join(d, "simulate_request.json"))); want = json.load(open(os.path.join(d, "simulate_response.json"))); got = client.post("/api/v1/simulate", json=q).json()
    for side in ("baseline", "controlled"):
        for k in ("kiln_T_C", "furnace_T_C", "grade_pct", "alloy_tph", "slag_ni_pct"):
            assert len(got[side][k]) == len(want[side][k]) and all(abs(a - b) <= 1e-4 * max(abs(b), 1) for a, b in zip(got[side][k], want[side][k])), (side, k)
