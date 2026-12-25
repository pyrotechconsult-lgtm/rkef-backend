# RKEF-TWIN backend

FastAPI service for a rotary kiln–electric furnace (RKEF) digital twin: dynamic process simulator, balances, state estimation, residual learning and supervisory MPC for laterite nickel smelting (FeNi and NPI).

**Status: synthetic software demonstration.** No plant data are included. Parameters are provisional. There is no route that writes to equipment.

## Run it

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

macOS or Linux:

```bash
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000/docs>. Reference case:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/simulate -H "Content-Type: application/json" -d @docs/fixtures/simulate_request.json
```

## Test it

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## What is inside

| Folder | Content |
|---|---|
| `app/domain` | species, 41 atom-tested reactions, assay bases, blending LP, slag and refractory properties |
| `app/units` | dryer, finite-volume kiln, delayed hot transfer, furnace with taps, static balance, 2-D lining field |
| `app/engine` | scheduler, events, instruments and faults, ledgers, KPIs, scenarios |
| `app/estimation` | weighted least-squares reconciliation, Kalman observer |
| `app/ml` | causal features, separate data generator, gated residual model |
| `app/control` | step-test identification, MPC, independent check, PI baseline, trials |
| `app/api`, `app/storage`, `app/reporting` | HTTP layer, SQL store with audit chain, CSV/JSON/PDF exports, economics |
| `scripts` | retrain, re-identify, tune presets, controller trials, published-plant comparison, OpenAPI export |

## Settings

See `.env.example`. The service reads environment variables; it does not load `.env` by itself. `DATABASE_URL` accepts SQLite or PostgreSQL. `API_KEYS` empty means an open synthetic demo; set keys for any shared deployment.

## After changing physics or presets

```bash
python -m pip install -r requirements-train.txt
python scripts/tune_presets.py
python scripts/identify_presets.py
python scripts/train_residual.py
python scripts/controller_trials.py
python scripts/validate_published.py
python scripts/export_openapi.py
python -m pytest -q
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No module named app` | Start from the folder that contains `app/main.py`. |
| pip tries to compile NumPy or SciPy | Use Python 3.12, 64-bit. |
| Browser shows a CORS error | Add the exact frontend origin to `ALLOWED_ORIGINS`: scheme included, no trailing slash. Restart. |
| 422 | Read `error.field` and `error.remediation` in the response. |
| 409 `RUN_NOT_READY` | Poll `GET /api/v1/runs/{id}` until `status` is `done`. |
| Reload errors | Run `python -c "import app.main"` first; it shows the real import error. |

## Documents

- [Deployment guide](docs/DEPLOYMENT_GUIDE.md): GitHub, Render, checks, fixes, rollback
- [Technical reference](docs/TECHNICAL_REFERENCE.md): equations, assumptions, calibration, control, hazards
- [Closed-loop control specification](docs/CLOSED_LOOP_CONTROL_SPEC.md): requirements for a separate plant project
- [OpenAPI schema](docs/openapi.json)

## Version 1.1.0

Constants revised against published smelter work: `config/literature.json` (ranges, changes, 31 references), `data/literature/partition_fit.json` (slag nickel fit), `data/synthetic/sensitivity.json`. Rebuild with `scripts/build_literature.py`, `scripts/fit_partition.py` and `scripts/sensitivity.py`. After any physics change run, in order: `tune_presets`, `identify_presets`, `train_residual`, `controller_trials`, `validate_published`, `sensitivity`, `export_openapi`. The desk shows the evidence on the **Published evidence** screen.
