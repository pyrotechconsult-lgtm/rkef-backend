"""RKEF-TWIN API. Decision support on a simulated plant. There is no route that writes to equipment."""
from __future__ import annotations
import datetime as dt
import json
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any, Literal, Optional
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .api.errors import ApiError, body, install
from .api.jobs import Jobs, execute
from .config import CODE_REVISION, SCENARIO_VERSION, Event, M, Materials, Operation, Plant, Scenario, settings
from .domain.assay import MINERAL_HOSTS, blend as blend_calc
from .domain.properties import REFRACTORY
from .engine.catalogue import listing
from .engine.meta import CV, MV, S as META
from .presets import presets
from .storage import db

CFG = settings()
log = logging.getLogger("rkef")
ROLES = ["viewer", "metallurgist", "operator_reviewer", "approver", "administrator"]
MODES = ["SIMULATION", "REPLAY", "SHADOW", "ADVISORY"]
KEYS = {k.split(":", 1)[1]: k.split(":", 1)[0] for k in CFG["api_keys"].split(",") if ":" in k}
if any(r not in ROLES for r in KEYS.values()):
    raise RuntimeError("API_KEYS contains an unknown role")
APPROVAL = os.getenv("SITE_APPROVAL_REF", "")
if CFG["mode"] not in MODES or (CFG["mode"] == "ADVISORY" and not APPROVAL):
    raise RuntimeError("TWIN_MODE must be SIMULATION, REPLAY or SHADOW; ADVISORY also needs SITE_APPROVAL_REF")
store = db.Store(CFG["db"]); jobs: Jobs | None = None
_sim_cache: "OrderedDict[str, dict]" = OrderedDict(); _sim_lock = threading.Lock()


@asynccontextmanager
async def life(app):
    global jobs
    store.upgrade(); jobs = Jobs(store, CFG["workers"], CFG["queue"])
    yield
    jobs.ex.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="RKEF-TWIN API", version=CODE_REVISION, lifespan=life, description="Rotary kiln-electric furnace digital twin, process simulator and supervisory advisory service. Synthetic demonstration: no plant data, no equipment writes.")
install(app)
app.add_middleware(GZipMiddleware, minimum_size=1500)
app.add_middleware(CORSMiddleware, allow_origins=CFG["origins"], allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type", "X-API-Key", "Idempotency-Key"], expose_headers=["X-Correlation-ID", "Content-Disposition"], max_age=600)
_hits: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def guard(request: Request, call_next):
    cid = uuid.uuid4().hex[:12]; request.state.cid = cid
    from fastapi.responses import JSONResponse
    if int(request.headers.get("content-length") or 0) > 3_000_000:
        return JSONResponse(body("TOO_LARGE", "Request body above 3 MB", cid, remediation="Split the import."), 413)
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        ip = request.client.host if request.client else "?"; q = _hits[ip]; t = time.monotonic()
        while q and t - q[0] > 60: q.popleft()
        if len(q) >= CFG["rate"]:
            return JSONResponse(body("THROTTLED", "Too many requests", cid, remediation="Wait a minute, then retry."), 429, headers={"Retry-After": "30"})
        q.append(t)
        if len(_hits) > 5000: _hits.clear()
    r = await call_next(request); r.headers["X-Correlation-ID"] = cid; r.headers["X-Content-Type-Options"] = "nosniff"; r.headers["Cache-Control"] = "no-store"
    return r


# ------------------------------------------------------------------ identity
class User:
    def __init__(self, role, name): self.role, self.name = role, name


def user(x_api_key: Optional[str] = Header(None)) -> User:
    if not KEYS:
        return User("administrator" if CFG["mode"] == "SIMULATION" else "viewer", "demo")
    if x_api_key not in KEYS:
        raise ApiError(401, "UNAUTHENTICATED", "A valid X-API-Key header is required", remediation="Ask the administrator for a key.")
    return User(KEYS[x_api_key], f"{KEYS[x_api_key]}:{x_api_key[:4]}")


def need(*roles):
    def f(u: User = Depends(user)):
        if u.role not in roles and u.role != "administrator":
            raise ApiError(403, "FORBIDDEN", f"Role {u.role} cannot do this", remediation="Needs one of: " + ", ".join(roles))
        return u
    return f


WRITE = need("metallurgist", "approver"); REVIEW = need("operator_reviewer", "metallurgist", "approver")


def meta(extra=None):
    return dict(line=CFG["site_label"], mode=CFG["mode"], timestamp_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), source_basis="synthetic", code_revision=CODE_REVISION, scenario_version=SCENARIO_VERSION) | (extra or {})


# ------------------------------------------------------------------ health, configuration
@app.get("/health", tags=["service"])
def health():
    return {"status": "ok", "revision": CODE_REVISION}


@app.get("/ready", tags=["service"])
def ready():
    try:
        store.ping()
    except Exception:
        raise ApiError(503, "DEPENDENCY_UNAVAILABLE", "Storage is not reachable", remediation="Check DATABASE_URL and the database service.")
    return {"status": "ready", "storage": "ok", "queue": len(jobs.live) if jobs else 0}


@app.get("/", include_in_schema=False)
def root():
    return {"service": "RKEF-TWIN API", "docs": "/docs", "health": "/health"}


@app.get("/api/v1/config", tags=["service"])
def config(u: User = Depends(user)):
    d = Scenario(); lim = {}
    def walk(cls, pre=""):
        for k, f in cls.model_fields.items():
            a = f.annotation
            if isinstance(a, type) and issubclass(a, M): walk(a, pre + k + "."); continue
            b = {}
            for m in f.metadata:
                for q in ("ge", "gt", "le", "lt"):
                    if getattr(m, q, None) is not None: b[q] = getattr(m, q)
            ch = getattr(a, "__args__", None) if "Literal" in str(a) and "list" not in str(a) else None
            lim[pre + k] = b | ({"options": list(ch)} if ch else {}) | ({"note": f.description} if f.description else {})
    for k, c in (("plant.", Plant), ("materials.", Materials), ("operation.", Operation)): walk(c, k)
    return meta(dict(role=u.role, auth_required=bool(KEYS), allowed_modes=[m for m in MODES if m != "ADVISORY" or APPROVAL], advisory_gate="approved" if APPROVAL else "ADVISORY is blocked until SITE_APPROVAL_REF is set by the site", site_timezone=CFG["site_tz"], units="SI internally; t/h, MW, degC, wt% at the interface",
                     defaults=d.model_dump(), limits=lim, presets=[dict(id=k, **v) for k, v in presets().items()], scenarios=listing(), series={k: dict(label=v[0], label_id=v[1], unit=v[2], group=v[3]) for k, v in META.items()},
                     cv={k: dict(band=v["band"], hard=v["hard"]) for k, v in CV.items()}, mv={k: dict(low=v[0], high=v[1], max_move_10min=v[2]) for k, v in MV.items()}, refractories={k: v for k, v in REFRACTORY.items()}, mineral_hosts=list(MINERAL_HOSTS),
                     active_models=dict(residual=_residual_id(), predictor="step-response v1"), note="All defaults and envelopes are synthetic. None is a plant limit."))


def _residual_id():
    from .ml.model import load
    try:
        m = load(); return m.d["id"] if m else None
    except ValueError:
        return None


# ------------------------------------------------------------------ reference transaction
class SimRequest(M):
    product: Literal["FeNi", "NPI"] = "FeNi"
    wet_tph: float = Field(100, gt=0, le=250)
    moisture_pct: float = Field(32, ge=0, lt=60)
    ni_pct: float = Field(1.8, ge=0.2, le=6)
    fe_pct: float = Field(17, ge=3, le=50)
    carbon_tph: float = Field(2.6, ge=0, le=20)
    flux_tph: float = Field(2, ge=0, le=30)
    kiln_mw: float = Field(49, ge=5, le=150)
    ef_mw: float = Field(32, ge=2, le=120)
    hybrid: bool = True
    stale: bool = False
    model_config = {"extra": "forbid", "allow_inf_nan": False, "json_schema_extra": {"example": dict(product="FeNi", wet_tph=100, moisture_pct=32, ni_pct=1.8, fe_pct=17, carbon_tph=2.6, flux_tph=2, kiln_mw=49, ef_mw=32, hybrid=True, stale=False)}}


def _traj(r, moves=None):
    s = r["series"]; k = dict(elapsed_min=r["times"], kiln_T_C=s["calcine_T"], furnace_T_C=s["slag_T"], kiln_mw=s["kiln_mw_sp"], ef_mw=s["ef_mw"], grade_pct=s["m_Ni"], make_grade_pct=s["make_grade"], recovery_pct=s["rec_inst"], alloy_tph=s["alloy_tph"], contained_ni_tph=s["ni_tph"], slag_tph=s["slag_tph"], slag_ni_pct=s["s_Ni"], bin_t=s["bin_t"],
             mass_residual=s["res_mass"], element_residual=s["res_elem"], energy_residual=s["res_energy"])
    if moves is not None:
        k["mpc"] = [dict(t_min=m["t_min"], status=m["status"], reason=m["reason"], message=m.get("message"), move=m.get("move"), binding=m.get("binding")) for m in moves]
    return k


@app.post("/api/v1/simulate", tags=["simulation"], summary="Bounded synchronous comparison: fixed policy versus MPC")
def simulate(q: SimRequest, u: User = Depends(user)):
    key = q.model_dump_json()
    with _sim_lock:
        if key in _sim_cache:
            return _sim_cache[key] | meta(dict(cached=True))
        sc = Scenario(name="Reference " + q.product); o = sc.operation
        o.product, o.wet_tph, o.carbon_tph, o.flux_tph, o.kiln_mw, o.ef_mw = q.product, q.wet_tph, q.carbon_tph, q.flux_tph, q.kiln_mw, q.ef_mw
        sc.materials.moisture_pct = q.moisture_pct; sc.materials.ore.Ni, sc.materials.ore.Fe = q.ni_pct, q.fe_pct
        sc.sim.hours, sc.sim.dt_s = 8, 60
        try:
            b = execute(sc)
        except ValueError as ex:
            raise ApiError(422, "INFEASIBLE_INPUT", str(ex), "ni_pct/fe_pct", "Check that the ore assay can close to 100%.")
        c = sc.model_copy(deep=True); c.sim.policy = "mpc_hybrid" if q.hybrid else "mpc_physics"
        if q.stale:
            c.events = [Event(t_min=0, kind="sensor", target="calcine_T", value="stale")]
        r = execute(c)
        dry = q.wet_tph * (1 - q.moisture_pct / 100)
        res = dict(case=q.model_dump() | dict(dry_tph=dry, ni_feed_tph=dry * q.ni_pct / 100, fe_feed_tph=dry * q.fe_pct / 100), model=dict(engine="finite-volume kiln + four-zone furnace", predictor=r["model_basis"], hybrid=q.hybrid, residual_model=_residual_id() if q.hybrid else None), baseline=_traj(b), controlled=_traj(r, r["moves"]),
                   kpi=dict(baseline={k["key"]: k["value"] for k in b["kpi"]}, controlled={k["key"]: k["value"] for k in r["kpi"]}), balance=dict(baseline=b["ledger"]["max_residual"], controlled=r["ledger"]["max_residual"]), scenario_hash=r["provenance"]["scenario_hash"])
        _sim_cache[key] = res
        while len(_sim_cache) > 20: _sim_cache.popitem(last=False)
    return res | meta(dict(cached=False))


# ------------------------------------------------------------------ runs
def _get(rid, u: User, result=False):
    if not rid.isalnum(): raise ApiError(404, "UNKNOWN_RUN", "Run not found")
    R = db.runs
    cols = [c for c in R.c if result or c.name != "result"]
    with store.e.connect() as c:
        r = c.execute(select(*cols).where(R.c.id == rid)).mappings().first()
    if r is None or (KEYS and u.role == "viewer" and r["owner"] != u.name and r["mode"] != "SIMULATION"):
        raise ApiError(404, "UNKNOWN_RUN", f"Run {rid} does not exist", "id", "List runs with GET /api/v1/runs.")
    return r


def _row(r):
    d = {k: r[k] for k in ("id", "name", "status", "version", "mode", "line", "error", "scenario_hash")}
    d["created_at"] = r["created_at"].isoformat() + "Z"; d["finished_at"] = r["finished_at"].isoformat() + "Z" if r["finished_at"] else None
    d["progress"] = jobs.prog.get(r["id"], r["progress"] or 0.0) if jobs else r["progress"]; d["summary"] = json.loads(r["summary"]) if r["summary"] else None
    end = r["finished_at"] or db.now(); d["elapsed_s"] = round((end - r["created_at"]).total_seconds(), 1)
    return d


def _result(rid, u, version=None):
    r = _get(rid, u, True)
    if version is not None and version != r["version"]:
        with store.e.connect() as c:
            v = c.execute(select(db.versions.c.result).where(db.versions.c.run_id == rid, db.versions.c.version == version)).scalar()
        if v is None: raise ApiError(404, "UNKNOWN_VERSION", f"Version {version} of run {rid} does not exist", "version")
        return r, db.unpack(v)
    if r["status"] != "done" or r["result"] is None:
        raise ApiError(409, "RUN_NOT_READY", f"Run is {r['status']}", remediation="Poll GET /api/v1/runs/{id} until status is done.")
    return r, db.unpack(r["result"])


@app.post("/api/v1/runs", status_code=202, tags=["runs"])
def create_run(sc: Scenario, u: User = Depends(WRITE), idempotency_key: Optional[str] = Header(None)):
    if len(sc.events) != len({(e.event_id or id(e)) for e in sc.events}): raise ApiError(409, "DUPLICATE_EVENT", "Two events share the same event_id", "events", "Use a unique event_id per event.")
    from .engine.simulator import scenario_hash
    rid = (uuid.uuid5(uuid.NAMESPACE_URL, u.name + idempotency_key).hex if idempotency_key else uuid.uuid4().hex)[:16]
    try:
        with store.e.begin() as c:
            c.execute(db.runs.insert().values(id=rid, name=sc.name, owner=u.name, line=CFG["site_label"], mode="SHADOW" if sc.sim.shadow else "SIMULATION", status="queued", version=1, progress=0.0, created_at=db.now(), scenario=sc.model_dump_json(), scenario_hash=scenario_hash(sc)))
    except IntegrityError:
        if idempotency_key: return dict(id=rid, status=_get(rid, u)["status"], version=1, repeated=True)
        raise
    if not jobs.submit(rid, sc, 1):
        with store.e.begin() as c: c.execute(db.runs.delete().where(db.runs.c.id == rid))
        raise ApiError(429, "QUEUE_FULL", "The simulation queue is full", remediation="Wait for a run to finish or cancel one.")
    store.log(u.name, "run.create", rid, sc.name)
    return dict(id=rid, status="queued", version=1, poll=f"/api/v1/runs/{rid}")


@app.get("/api/v1/runs", tags=["runs"])
def list_runs(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0), u: User = Depends(user)):
    R = db.runs
    with store.e.connect() as c:
        rows = c.execute(select(*[x for x in R.c if x.name != "result"]).order_by(R.c.created_at.desc()).limit(limit).offset(offset)).mappings().all()
    return dict(runs=[_row(r) for r in rows], limit=limit, offset=offset)


@app.get("/api/v1/runs/{rid}", tags=["runs"])
def run_state(rid: str, u: User = Depends(user)):
    r = _get(rid, u); return meta(_row(r) | dict(scenario=json.loads(r["scenario"])))


@app.post("/api/v1/runs/{rid}/cancel", tags=["runs"])
def cancel_run(rid: str, u: User = Depends(WRITE)):
    _get(rid, u); ok = jobs.cancel(rid); store.log(u.name, "run.cancel", rid)
    if not ok: raise ApiError(409, "NOT_RUNNING", "Run is not queued or running")
    return dict(id=rid, status="cancelling")


class EventPost(M):
    base_version: int = Field(ge=1, description="run version the caller has seen")
    events: list[Event] = Field(min_length=1, max_length=20)


@app.post("/api/v1/runs/{rid}/events", status_code=202, tags=["runs"], summary="Add simulation events; the run is replayed as a new version")
def add_events(rid: str, q: EventPost, u: User = Depends(WRITE)):
    r = _get(rid, u)
    if r["status"] in ("queued", "running"): raise ApiError(409, "RUN_BUSY", "Run is still executing", remediation="Wait for it to finish.")
    ids = [e.event_id for e in q.events]
    if any(not i for i in ids): raise ApiError(422, "EVENT_ID_REQUIRED", "Every event needs an event_id", "events.event_id", "Send a unique event_id so a retry cannot apply the event twice.")
    with store.e.connect() as c:
        have = set(c.execute(select(db.events.c.event_id).where(db.events.c.run_id == rid)).scalars())
    new = [e for e in q.events if e.event_id not in have]
    if not new: return dict(id=rid, status=r["status"], version=r["version"], duplicate=True, note="All events were already applied. Nothing changed.")
    if q.base_version != r["version"]: raise ApiError(409, "VERSION_CONFLICT", f"Run is at version {r['version']}, request was built on {q.base_version}", "base_version", "Reload the run and submit again.")
    sc = Scenario(**json.loads(r["scenario"])); sc.events = sorted(sc.events + new, key=lambda e: e.t_min); v = r["version"] + 1
    with store.e.begin() as c:
        for e in new: c.execute(db.events.insert().values(run_id=rid, event_id=e.event_id, payload=e.model_dump_json(), created_at=db.now()))
        c.execute(db.runs.update().where(db.runs.c.id == rid).values(status="queued", version=v, scenario=sc.model_dump_json(), progress=0.0, created_at=db.now(), finished_at=None))
    if not jobs.submit(rid, sc, v): raise ApiError(429, "QUEUE_FULL", "The simulation queue is full")
    store.log(u.name, "run.events", rid, ",".join(ids)); return dict(id=rid, status="queued", version=v, applied=[e.event_id for e in new])


@app.get("/api/v1/runs/{rid}/result", tags=["runs"], summary="Everything the operator desk needs for one run")
def run_result(rid: str, version: Optional[int] = None, u: User = Depends(user)):
    r, d = _result(rid, u, version); return meta(d | dict(scenario=json.loads(r["scenario"]), name=r["name"], mode=r["mode"]))


@app.get("/api/v1/runs/{rid}/history", tags=["runs"])
def history(rid: str, keys: str = Query("calcine_T,slag_T,make_grade"), t0: float = Query(0, ge=0), t1: float = Query(1e9), page: int = Query(1, ge=1), size: int = Query(500, ge=1, le=2000), every: int = Query(1, ge=1, le=60), u: User = Depends(user)):
    r, d = _result(rid, u); ks = [k for k in keys.split(",") if k]; bad = [k for k in ks if k not in d["series"]]
    if bad: raise ApiError(422, "UNKNOWN_SERIES", "Unknown series: " + ", ".join(bad), "keys", "See series in GET /api/v1/config.")
    ix = [i for i, t in enumerate(d["times"]) if t0 <= t <= t1][::every]; tot = len(ix); ix = ix[(page - 1) * size:page * size]
    return meta(dict(run_id=rid, version=d["version"], total=tot, page=page, size=size, time_min=[d["times"][i] for i in ix], series={k: dict(unit=META[k][2], quality="simulated", values=[d["series"][k][i] for i in ix]) for k in ks}))


@app.get("/api/v1/runs/{rid}/balances", tags=["runs"])
def balances(rid: str, u: User = Depends(user)):
    _, d = _result(rid, u); return meta(dict(run_id=rid, version=d["version"], ledger=d["ledger"], streams=d["streams"], products=d["products"]))


@app.get("/api/v1/runs/{rid}/replay", tags=["runs"], summary="What was known at one moment: released data only")
def replay(rid: str, t_min: float = Query(ge=0), u: User = Depends(user)):
    r, d = _result(rid, u); sc = json.loads(r["scenario"]); n = sum(t <= t_min for t in d["times"])
    labs = [l for l in d["labs"]]
    for e in sc["events"]:
        if e["kind"] == "lab":                               # value revises the latest sample of that tag taken before the event
            c = [l for l in labs if l["tag"] == e["target"] and l["sampled_min"] <= e["t_min"] and l["version"] == 1]
            if c: labs.append(dict(tag=e["target"], sampled_min=c[-1]["sampled_min"], released_min=e["t_min"], value=float(e["value"]), version=2))
    vis = [l for l in labs if l["released_min"] <= t_min]; last = {}
    for l in sorted(vis, key=lambda l: (l["sampled_min"], l["version"])): last[l["tag"]] = l
    return meta(dict(run_id=rid, t_min=t_min, mode="REPLAY", samples_visible=n, labs_released=vis, latest=last, labs_pending=[dict(tag=l["tag"], sampled_min=l["sampled_min"], due_min=l["released_min"]) for l in labs if l["sampled_min"] <= t_min < l["released_min"]], moves=[m for m in d["moves"] if m["t_min"] <= t_min][-1:], taps_done=[t for t in d["taps"] if t["end_min"] <= t_min]))


# ------------------------------------------------------------------ forecast, MPC, review
class ForecastReq(M):
    hours: float = Field(6, gt=0.5, le=12)
    moves: dict[Literal["kiln_mw", "ef_mw", "carbon_tph", "wet_tph"], float] = Field(default_factory=dict, description="absolute set-points for the proposed case")
    uncertainty: bool = True


def _continue(sc: Scenario, hours, sets=None, perturb=None):
    """High-fidelity continuation from the end of a run: same scenario replayed, then extended."""
    from .engine.run import run
    q = sc.model_copy(deep=True); t0 = sc.sim.hours * 60; q.sim.hours = min(sc.sim.hours + hours, 72); q.sim.policy = "fixed"; q.sim.dt_s = 60
    q.events = list(sc.events) + [Event(t_min=t0, kind="set", target=k, value=v, event_id="fc" + k) for k, v in (sets or {}).items()] + [Event(t_min=t0, kind=a, target=b, value=v, event_id=f"pt{b}{a}") for a, b, v in (perturb or [])]
    from .api.jobs import weather_for
    r = run(q, weather=weather_for(q)); i = next(j for j, t in enumerate(r["times"]) if t >= t0 - 1e-6)
    return [t - t0 for t in r["times"][i:]], {k: v[i:] for k, v in r["series"].items()}


@app.post("/api/v1/runs/{rid}/forecast", tags=["advice"])
def forecast(rid: str, q: ForecastReq, u: User = Depends(user)):
    r, d = _result(rid, u); sc = Scenario(**json.loads(r["scenario"])); s = d["series"]; keys = ["calcine_T", "slag_T", "superheat", "bin_t", "make_grade", "m_Ni", "s_Ni", "rec_inst", "ni_tph", "ef_mw", "kiln_mw_sp"]
    last = {k: v for k, v in (("kiln_mw", s["kiln_mw_sp"][-1] / sc.plant.n_kilns), ("ef_mw", s["ef_mw"][-1] / sc.plant.n_furnaces))}
    if sc.sim.policy == "fixed": last = {}
    t, a = _continue(sc, q.hours, last); out = dict(time_min=t, no_change={k: a[k] for k in keys})
    if q.uncertainty:
        lo_hi = [_continue(sc, q.hours, last, p)[1] for p in ([("ore", "moisture", max(sc.materials.moisture_pct - 2, 0)), ("ore", "Ni", sc.materials.ore.Ni * 1.04)], [("ore", "moisture", min(sc.materials.moisture_pct + 2, 58)), ("ore", "Ni", sc.materials.ore.Ni * 0.96), ("carbon_reactivity", "", 0.8)])]
        band = {}
        for k in keys:
            C = [x for x in [a[k]] + [b[k] for b in lo_hi]]; band[k] = [[min((v for v in w if v is not None), default=None) for w in zip(*C)], [max((v for v in w if v is not None), default=None) for w in zip(*C)]]
        out["scenario_range"] = band; out["scenario_note"] = "Range over ore moisture ±2 points, ore Ni ±4 % relative and carbon reactivity −20 %. These are scenarios, not a probability interval."
    if q.moves:
        _, b = _continue(sc, q.hours, last | q.moves); out["proposed"] = {k: b[k] for k in keys}; out["moves"] = q.moves
    return meta(dict(run_id=rid, version=d["version"], origin_min=sc.sim.hours * 60) | out)


class MpcReq(M):
    mvs: list[Literal["kiln_mw", "ef_mw", "carbon_tph", "wet_tph"]] = Field(default_factory=lambda: ["kiln_mw", "ef_mw"], min_length=1, max_length=4)
    hybrid: bool = True
    targets: dict[str, list[float]] = Field(default_factory=dict)
    verify: bool = Field(True, description="re-simulate the first move on the high-fidelity model")


@app.post("/api/v1/runs/{rid}/mpc/solve", tags=["advice"], summary="Preview one MPC decision at the end of a run")
def mpc_solve(rid: str, q: MpcReq, u: User = Depends(user)):
    from .control.trials import build_controller, resolve_model
    from .engine.run import run
    from .api.jobs import weather_for
    r, d = _result(rid, u); sc = Scenario(**json.loads(r["scenario"])); bad = [k for k in q.targets if k not in CV or len(q.targets[k]) != 2 or q.targets[k][0] >= q.targets[k][1]]
    if bad: raise ApiError(422, "BAD_TARGET", "Targets need [low, high] for: " + ", ".join(CV), "targets." + bad[0], "Give two increasing numbers.")
    x = sc.model_copy(deep=True); x.sim.shadow = True; x.sim.mvs = q.mvs; x.targets = q.targets
    model = resolve_model(x); ctl = build_controller(x, "mpc_hybrid" if q.hybrid else "mpc_physics", sc.sim.campaign_day, tuple(q.mvs), model=model)
    if sc.sim.policy != "fixed" and not sc.sim.shadow:         # reproduce the applied moves of the finished run as events, then ask once more
        ev = [Event(t_min=m["t_min"], kind="set", target=k, value=v, event_id=f"rp{m['seq']}{k}") for m in d["moves"] if m.get("applied") for k, v in (m.get("proposed") or {}).items()]; x.events = list(sc.events) + ev
    f = run(x, controller=ctl, weather=weather_for(x)); m = f["moves"][-1]; m["model_basis"] = model.get("basis")
    if q.verify and m["status"] == "MOVE":
        base = {k: v for k, v in m["current"].items()}; t, a = _continue(x, 5, base); _, b = _continue(x, 5, base | m["proposed"]); lim = CV["calcine_T"]["hard"][1]; pk = max(b["calcine_T"])
        m["high_fidelity"] = dict(time_min=t, no_change={c: a[c] for c in CV}, plan={c: b[c] for c in CV}, first_move_only=True, ok=pk < lim, peak_calcine_T=pk)
        if pk >= lim: m.update(status="NO_MOVE", reason="CHECK_FAIL", message="High-fidelity replay exceeds the calcine temperature ceiling", move=None, proposed=None, recovery="Re-identify the predictor at this operating point.")
    rec = f"{rid}-{d['version']}-{uuid.uuid4().hex[:8]}"; exp = db.now() + dt.timedelta(minutes=10)
    with store.e.begin() as c:
        c.execute(db.recs.update().where(db.recs.c.run_id == rid, db.recs.c.status == "OPEN").values(status="SUPERSEDED"))
        c.execute(db.recs.insert().values(id=rec, run_id=rid, run_version=d["version"], seq=m["seq"], status="OPEN" if m["status"] == "MOVE" else m["reason"][:16], version=1, payload=json.dumps(m), created_at=db.now(), expires_at=exp))
    store.log(u.name, "mpc.solve", rec, m["status"]); return meta(dict(recommendation_id=rec, run_id=rid, run_version=d["version"], review_version=1, expires_at=exp.isoformat() + "Z", effect="simulated plant only", result=m, times_min=[i * 10 for i in range(1, len(m["no_change"]["calcine_T"]) + 1)]))


class Review(M):
    decision: Literal["accept", "reject", "comment"]
    reason: str = Field(min_length=3, max_length=500)
    version: int = Field(ge=1)


@app.post("/api/v1/recommendations/{rec}/review", tags=["advice"], summary="Record a decision. This never changes a set-point")
def review(rec: str, q: Review, u: User = Depends(REVIEW)):
    with store.e.begin() as c:
        r = c.execute(select(db.recs).where(db.recs.c.id == rec)).mappings().first()
        if r is None: raise ApiError(404, "UNKNOWN_RECOMMENDATION", "Recommendation not found")
        cur = c.execute(select(db.runs.c.version).where(db.runs.c.id == r["run_id"])).scalar()
        if q.version != r["version"]: raise ApiError(409, "VERSION_CONFLICT", f"Review version is {r['version']}", "version", "Reload the recommendation.")
        if q.decision != "comment":
            if r["status"] != "OPEN": raise ApiError(409, "NOT_OPEN", f"Recommendation is {r['status']}", remediation="Only an open recommendation can be accepted or rejected.")
            if db.now() > r["expires_at"] or cur != r["run_version"]: raise ApiError(409, "STALE", "Recommendation expired or the run changed", remediation="Solve again.")
        st = {"accept": "ACCEPTED", "reject": "REJECTED"}.get(q.decision, r["status"])
        c.execute(db.reviews.insert().values(rec_id=rec, decision=q.decision, reason=q.reason, reviewer=u.name, created_at=db.now())); c.execute(db.recs.update().where(db.recs.c.id == rec).values(status=st, version=r["version"] + 1))
    store.log(u.name, "review." + q.decision, rec, q.reason); return dict(recommendation_id=rec, status=st, version=q.version + 1, equipment_written=False)


@app.get("/api/v1/runs/{rid}/recommendations", tags=["advice"])
def rec_list(rid: str, u: User = Depends(user)):
    _get(rid, u)
    with store.e.connect() as c:
        rs = c.execute(select(db.recs).where(db.recs.c.run_id == rid).order_by(db.recs.c.created_at.desc()).limit(50)).mappings().all(); rv = c.execute(select(db.reviews).where(db.reviews.c.rec_id.in_([r["id"] for r in rs]))).mappings().all()
    return dict(items=[dict(id=r["id"], status=r["status"], version=r["version"], run_version=r["run_version"], created_at=r["created_at"].isoformat() + "Z", expires_at=r["expires_at"].isoformat() + "Z", move=json.loads(r["payload"]).get("move"), message=json.loads(r["payload"]).get("message"),
                            reviews=[dict(decision=v["decision"], reason=v["reason"], reviewer=v["reviewer"], at=v["created_at"].isoformat() + "Z") for v in rv if v["rec_id"] == r["id"]]) for r in rs], audit=store.verify_audit())


# ------------------------------------------------------------------ analysis
@app.get("/api/v1/runs/{rid}/observer", tags=["analysis"])
def observer(rid: str, u: User = Depends(user)):
    from .control.trials import resolve_model
    from .estimation.observer import replay_observer
    r, d = _result(rid, u); sc = Scenario(**json.loads(r["scenario"])); m = resolve_model(sc); o = replay_observer(d["times"], d["series"], m, sc.sim.seed, sc.plant.n_kilns, sc.plant.n_furnaces); o["truth"] = {"Kiln heat shortfall": d["series"]["heat_resid"]}
    return meta(o)


@app.get("/api/v1/runs/{rid}/reconcile", tags=["analysis"])
def reconcile_run(rid: str, gross: Literal["none", "Ni fed", "Ni tapped + stack", "Fe fed", "Fe tapped + stack"] = "none", seed: int = 3, u: User = Depends(user)):
    from .estimation.reconcile import nickel_iron_demo
    _, d = _result(rid, u); return meta(nickel_iron_demo(d, seed, None if gross == "none" else gross))


@app.get("/api/v1/runs/{rid}/field", tags=["analysis"], summary="Furnace lining temperature field and one kiln cross-section")
def field(rid: str, i: int = Query(-1), cell: int = Query(-3), u: User = Depends(user)):
    from .units.field import furnace_field, kiln_section
    r, d = _result(rid, u); sc = Scenario(**json.loads(r["scenario"])); sn = d["snapshots"]; i = max(min(i if i >= 0 else len(sn) + i, len(sn) - 1), 0); n = len(sn[i]["kiln"]["x"]); cell = max(min(cell if cell >= 0 else n + cell, n - 1), 0)
    return meta(dict(t_min=d["times"][i], furnace=furnace_field(sc.plant.furnace, sn[i]["furnace"], sc.operation.ambient_C), kiln=kiln_section(sc.plant.kiln, sn[i], cell)))


class Money(M):
    prices: dict[Literal["currency", "ore_per_wmt", "reductant_per_t", "fuel_per_t", "flux_per_t", "electrode_per_t", "electricity_per_mwh", "demand_charge_per_h", "fixed_per_h", "ni_value_per_t", "ni_payable_pct"], Any] = Field(default_factory=dict)
    factors: dict[Literal["purchased_power_t_mwh", "captive_power_t_mwh"], Optional[float]] = Field(default_factory=dict)
    captive_share: float = Field(0, ge=0, le=1)


@app.post("/api/v1/runs/{rid}/economics", tags=["analysis"])
def economics(rid: str, q: Money, u: User = Depends(user)):
    from .reporting.economics import evaluate
    p = {}
    for k, v in q.prices.items():
        if k == "currency": p[k] = str(v)[:4]; continue
        if v in (None, ""): continue
        try: p[k] = float(v); assert 0 <= p[k] < 1e12
        except (TypeError, ValueError, AssertionError): raise ApiError(422, "BAD_PRICE", f"{k} must be a non-negative number", "prices." + k, "Leave it empty when unknown.")
    _, d = _result(rid, u); return meta(evaluate(d, p, q.factors, q.captive_share))


@app.get("/api/v1/runs/{rid}/export", tags=["runs"])
def export(rid: str, format: Literal["csv", "json", "pdf"] = "csv", u: User = Depends(user)):
    from .reporting.exports import to_csv, to_pdf
    r, d = _result(rid, u); sc = json.loads(r["scenario"]); H = {"Content-Disposition": f'attachment; filename="rkef_{rid}_v{d["version"]}.{format}"'}
    if format == "csv": return Response(to_csv(d, rid, sc), media_type="text/csv", headers=H)
    if format == "pdf": return Response(to_pdf(d, rid, sc, CFG["site_label"]), media_type="application/pdf", headers=H)
    return Response(json.dumps(meta(d | dict(scenario=sc)), allow_nan=False), media_type="application/json", headers=H)


@app.get("/api/v1/models", tags=["analysis"])
def models(u: User = Depends(user)):
    from .control.identify import DIR, gain_table
    from .ml.model import load
    m = load(); pr = []
    for k, v in presets().items():
        from .control.identify import key_for
        p = os.path.join(DIR, key_for(Scenario(**v["scenario"])) + ".json")
        if os.path.exists(p):
            with open(p) as f: g = json.load(f)
            pr.append(dict(preset=k, key=g["key"], method=g["method"], ts_min=g["ts_min"], gains=gain_table(g), steps={a: {c: g["G"][a][c] for c in CV} for a in g["G"]}))
    tr = os.path.join(os.path.dirname(__file__), "..", "data", "synthetic", "controller_trials.json"); vp = os.path.join(os.path.dirname(__file__), "..", "data", "synthetic", "validation.json")
    rd = lambda p: json.load(open(p)) if os.path.exists(p) else None
    return meta(dict(residual=None if m is None else dict(id=m.d["id"], digest=m.d["digest"], features=m.d["features"], conformal=m.d["conformal"], support=dict(lo=m.d["support"]["lo"], hi=m.d["support"]["hi"], d2_limit=m.d["support"]["d2_limit"]), card=m.d["card"]), predictors=pr, controller_trials=rd(tr), validation=rd(vp)))


@app.get("/api/v1/literature", tags=["analysis"], summary="Published evidence behind the model constants, with references")
def literature(u: User = Depends(user)):
    root = os.path.join(os.path.dirname(__file__), "..")
    def rd(*p):
        q = os.path.join(root, *p)
        if not os.path.exists(q): return None
        with open(q, encoding="utf-8") as f: return json.load(f)
    v = rd("data", "synthetic", "validation.json") or {}
    return meta(dict(register=rd("config", "literature.json"), partition=rd("data", "literature", "partition_fit.json"), sweep=v.get("sweep"), sensitivity=rd("data", "synthetic", "sensitivity.json")))


@app.get("/api/v1/thermo", tags=["analysis"])
def thermo(u: User = Depends(user)):
    from .api.thermo_data import curves
    return curves()


class StaticReq(M):
    scenario: Scenario = Scenario()
    calcine_T: float = Field(880, ge=500, le=1050); calcine_C: float = Field(3.0, ge=0, le=12); ni_met: float = Field(0.35, ge=0, le=1); target_grade: float = Field(18, ge=5, le=60); slag_Ni: float = Field(0.15, ge=0.01, le=1); offgas_T: float = Field(240, ge=120, le=600)


@app.post("/api/v1/static", tags=["design"], summary="Steady-state mass, element and heat balance with sizing guidance")
def static(q: StaticReq, u: User = Depends(user)):
    from .units.static_model import static_balance
    try: r = static_balance(q.scenario, q.calcine_T, q.calcine_C, q.ni_met, q.target_grade, q.slag_Ni, q.offgas_T)
    except (ValueError, ZeroDivisionError) as ex: raise ApiError(422, "INFEASIBLE_INPUT", str(ex))
    return meta(json.loads(json.dumps(r, default=float)))


class Lot(M):
    name: str = Field(max_length=60); moisture_pct: float = Field(ge=0, lt=60); assay: dict[str, Optional[float]]; wet_tph: float = Field(0, ge=0); stock_t: Optional[float] = Field(None, ge=0); max_tph: Optional[float] = Field(None, ge=0); price_per_wmt: Optional[float] = Field(None, ge=0)


class BlendReq(M):
    lots: list[Lot] = Field(min_length=1, max_length=20); flux: list[Lot] = Field(default_factory=list, max_length=6); dry_target_tph: Optional[float] = Field(None, gt=0); limits: dict[str, list[Optional[float]]] = Field(default_factory=dict)


@app.post("/api/v1/blend", tags=["design"])
def blend(q: BlendReq, u: User = Depends(user)):
    from .domain.assay import ore_species
    from .domain.blend_opt import AN, optimise
    lots = [l.model_dump() for l in q.lots]
    for i, l in enumerate(lots):
        for k, v in l["assay"].items():
            if k not in Materials().ore.model_dump(): raise ApiError(422, "UNKNOWN_ANALYTE", f"{k} is not supported", f"lots.{i}.assay.{k}")
            if v is not None and not 0 <= v <= 100: raise ApiError(422, "BAD_ASSAY", f"{k} must be 0-100 wt% dry", f"lots.{i}.assay.{k}", "Enter dry-basis wt%.")
    cur = blend_calc(lots) if sum(l["wet_tph"] for l in lots) > 0 else dict(dry_tph=0.0, reason="ZERO_WET_FEED", assay={})
    sp = None
    if cur.get("dry_tph", 0) > 0:
        try: o = ore_species({k: v or 0 for k, v in cur["assay"].items()}); sp = {k: o[k] for k in ("flag", "notes", "unresolved_pct", "loi_pct", "closure_pct")}
        except ValueError as ex: sp = dict(flag="infeasible", notes=[str(ex)])
    ok = set(AN) | {"S_M", "Fe_Ni", "B2"}; bad = [k for k in q.limits if k not in ok or len(q.limits[k]) != 2]
    if bad: raise ApiError(422, "BAD_LIMIT", "Limits need [low, high] on: " + ", ".join(sorted(ok)), "limits." + bad[0])
    opt = optimise(lots, q.dry_target_tph, {k: tuple(v) for k, v in q.limits.items()}, [f.model_dump() for f in q.flux]) if q.dry_target_tph else None
    return meta(dict(current=cur, speciation=sp, stock_hours=[(l["stock_t"] / l["wet_tph"]) if l["stock_t"] and l["wet_tph"] > 0 else None for l in lots], optimum=opt))


# ------------------------------------------------------------------ data pack
@app.get("/api/v1/templates", tags=["data"])
def templates(u: User = Depends(user)):
    from .storage.importer import TEMPLATES
    return dict(templates=[dict(name=k, columns=v[0]) for k, v in TEMPLATES.items()])


@app.get("/api/v1/templates/{name}", tags=["data"])
def template_csv(name: str, u: User = Depends(user)):
    from .storage.importer import TEMPLATES, template
    if name not in TEMPLATES: raise ApiError(404, "UNKNOWN_TEMPLATE", f"No template {name}")
    return Response(template(name), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


class ImportReq(M):
    template: str; csv: str = Field(max_length=2_500_000); known_ids: Optional[list[str]] = None


@app.post("/api/v1/import/validate", tags=["data"])
def import_validate(q: ImportReq, u: User = Depends(WRITE)):
    from .storage.importer import TEMPLATES, validate
    if q.template not in TEMPLATES: raise ApiError(422, "UNKNOWN_TEMPLATE", f"No template {q.template}", "template", "Use one of: " + ", ".join(TEMPLATES))
    return meta(validate(q.template, q.csv, set(q.known_ids) if q.known_ids else None))
