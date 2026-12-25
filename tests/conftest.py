import os, sys
import tempfile; os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "t.db")); os.environ.setdefault("RATE_LIMIT_PER_MIN", "100000"); os.environ.setdefault("ALLOWED_ORIGINS", "http://localhost:5173,https://desk.example.com")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from app.config import Scenario
from app.engine.run import run


@pytest.fixture(scope="session")
def base_run():
    sc = Scenario(); sc.sim.hours = 8
    return sc, run(sc)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def wait(c, rid, s=120):
    import time
    for _ in range(int(s * 5)):
        r = c.get(f"/api/v1/runs/{rid}").json()
        if r["status"] not in ("queued", "running"): return r
        time.sleep(0.2)
    raise AssertionError("timeout")
