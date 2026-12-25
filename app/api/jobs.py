"""Bounded background worker. One process owns every run; the queue refuses work instead of growing."""
from __future__ import annotations
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from ..config import Scenario
from ..control.trials import build_controller
from ..engine.run import run
from ..storage import db


def weather_for(sc: Scenario):
    if sc.sim.weather == "constant" and not sc.sim.hidden_mismatch:
        return None
    from ..ml.generator import hidden_shortfall, make_weather
    w = make_weather(sc.sim.seed * 97 + 5, sc.sim.hours + 8, {"constant": 0.0, "dry": 0.15, "monsoon": 0.8}[sc.sim.weather]) if sc.sim.weather != "constant" else (lambda t: dict(rain=sc.operation.rain_mm_h, wind=sc.operation.wind_m_s, ambient=sc.operation.ambient_C))
    if not sc.sim.hidden_mismatch:
        return w
    r = hidden_shortfall(w, sc.sim.campaign_day, sc.sim.seed)
    return lambda t: {**w(t), "short_mw": r(t)}


def execute(sc: Scenario, progress=None, cancel=None) -> dict:
    model = None
    if sc.sim.policy != "fixed":
        from ..control.trials import resolve_model
        model = resolve_model(sc, progress=(lambda f: progress(0.3 * f)) if progress else None)
    c = build_controller(sc, sc.sim.policy, sc.sim.campaign_day, tuple(sc.sim.mvs), model=model)
    res = run(sc, controller=c, weather=weather_for(sc), progress=progress, cancel=cancel)
    res["model_basis"] = None if model is None else dict(basis=model.get("basis"), key=model["key"], method=model["method"])
    return res


class Jobs:
    def __init__(self, store, workers, limit):
        self.s = store; self.ex = ThreadPoolExecutor(workers, thread_name_prefix="sim"); self.limit = limit; self.live = {}; self.lock = threading.Lock(); self.prog = {}

    def submit(self, rid, sc, version):
        with self.lock:
            if len(self.live) >= self.limit:
                return False
            ev = threading.Event(); self.live[rid] = ev; self.prog[rid] = 0.0
        self.ex.submit(self._work, rid, sc, version, ev)
        return True

    def cancel(self, rid):
        ev = self.live.get(rid)
        if ev:
            ev.set()
        return ev is not None

    def _work(self, rid, sc, version, ev):
        R = db.runs
        try:
            if ev.is_set():
                raise InterruptedError
            with self.s.e.begin() as c:
                c.execute(R.update().where(R.c.id == rid).values(status="running"))
            res = execute(sc, lambda f: self.prog.__setitem__(rid, float(f)), ev.is_set); res["run_id"], res["version"] = rid, version
            blob = db.pack(res); import json
            summ = {k["key"]: k["value"] for k in res["kpi"]} | dict(calcine_T=res["series"]["calcine_T"][-1], superheat=res["series"]["superheat"][-1], alarms=len(res["alarms"]))
            with self.s.e.begin() as c:
                if ev.is_set():                              # late result after a cancel is discarded
                    raise InterruptedError
                c.execute(R.update().where(R.c.id == rid).values(status="done", progress=1.0, result=blob, finished_at=db.now(), summary=json.dumps(summ), error=None))
                c.execute(db.versions.insert().values(run_id=rid, version=version, scenario=sc.model_dump_json(), result=blob, created_at=db.now()))
        except InterruptedError:
            with self.s.e.begin() as c:
                c.execute(R.update().where(R.c.id == rid).values(status="cancelled", finished_at=db.now(), error="Cancelled by user"))
        except Exception as ex:                              # noqa: BLE001 - recorded, never hidden
            traceback.print_exc()
            with self.s.e.begin() as c:
                c.execute(R.update().where(R.c.id == rid).values(status="failed", finished_at=db.now(), error=f"{type(ex).__name__}: {ex}"[:500]))
        finally:
            with self.lock:
                self.live.pop(rid, None); self.prog.pop(rid, None)
