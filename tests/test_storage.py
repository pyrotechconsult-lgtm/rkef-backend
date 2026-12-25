import json, os, subprocess, sys
from sqlalchemy import inspect, select
from app.storage import db


def test_migrate_restore_restart(tmp_path):
    p = tmp_path / "a.db"; s = db.Store(f"sqlite:///{p}"); s.upgrade(); s.upgrade()
    with s.e.begin() as c: c.execute(db.runs.insert().values(id="r1", name="x", status="running", version=1, created_at=db.now(), scenario="{}"))
    s.log("a", "b", "c"); s.log("a", "b", "d"); assert s.verify_audit()["ok"]
    b = tmp_path / "backup.db"; b.write_bytes(p.read_bytes()); q = db.Store(f"sqlite:///{b}"); q.upgrade()
    with q.e.connect() as c: assert c.execute(select(db.runs.c.status)).scalar() == "interrupted"           # restart never resumes silently
    with q.e.begin() as c: c.execute(db.audit.update().where(db.audit.c.id == 1).values(detail="edited"))
    assert not q.verify_audit()["ok"]
    q.downgrade(0); assert "runs" not in inspect(q.e).get_table_names(); q.upgrade(); assert "runs" in inspect(q.e).get_table_names()


def _imp(env): return subprocess.run([sys.executable, "-c", "import app.main"], env={**os.environ, "DATABASE_URL": "sqlite:///:memory:", **env}, capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."))


def test_advisory_needs_site_approval():
    assert _imp({"TWIN_MODE": "ADVISORY"}).returncode != 0 and _imp({"TWIN_MODE": "ADVISORY", "SITE_APPROVAL_REF": "MOC-1"}).returncode == 0


def test_roles():
    code = """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    j=dict(sim=dict(hours=1)); f=lambda k: c.post('/api/v1/runs',json=j,headers={'X-API-Key':k} if k else {}).status_code
    print([f(None),f('v1'),f('m1'),f('zz')])"""
    r = subprocess.run([sys.executable, "-c", code], env={**os.environ, "DATABASE_URL": "sqlite:///:memory:", "API_KEYS": "viewer:v1,metallurgist:m1"}, capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), "..")); assert "[401, 403, 202, 401]" in r.stdout, r.stderr
