"""Write docs/openapi.json and the reference response fixture, or verify them with --check."""
import json, os, sys, tempfile
os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "x.db")); root = os.path.join(os.path.dirname(__file__), ".."); sys.path.insert(0, root)
from app.main import SimRequest, app, simulate, user
spec = json.dumps(app.openapi(), indent=1, sort_keys=True); p = os.path.join(root, "docs", "openapi.json")
if "--check" in sys.argv:
    if open(p).read() != spec: sys.exit("docs/openapi.json is out of date: run python scripts/export_openapi.py")
    print("openapi.json is current"); sys.exit()
open(p, "w").write(spec); r = simulate(SimRequest(), user(None)); [r.pop(k, None) for k in ("timestamp_utc", "cached")]
os.makedirs(os.path.join(root, "docs", "fixtures"), exist_ok=True); json.dump(SimRequest().model_dump(), open(os.path.join(root, "docs", "fixtures", "simulate_request.json"), "w"), indent=1); json.dump(r, open(os.path.join(root, "docs", "fixtures", "simulate_response.json"), "w"), indent=1); print("written")
