---
title: "RKEF-TWIN deployment guide"
subtitle: "Two GitHub repositories, FastAPI backend and static frontend on Render"
author: "Extractmet Private Limited"
date: "Version 1.1.1, December 2026"
---

# Before you start

You have two archives. Each one is a complete repository and must become its own GitHub repository.

| Archive | Repository | Runs as |
|---|---|---|
| `rkef-backend.zip` | `rkef-backend` | Render Web Service, Python 3.12 |
| `rkef-frontend.zip` | `rkef-frontend` | Render Static Site, built with Node 22 |

You need a GitHub account, a Render account, and for local trials Python 3.12 (64-bit) and Node 20 or later (tested on 22 and 26).

**What has been tested.** Both repositories were installed from the final archives into clean folders on Linux, tested, and exercised together in a real browser. The Render steps below follow Render's documentation as read on 24 December 2026. No Render or GitHub deployment has been made from here, because that needs your accounts. The Windows commands were not run on Windows here. A user report showed that the frontend's local server returned "Not found" on Windows in version 1.1.0; version 1.1.1 corrects it, tested with Windows path rules. The service was also run against a local PostgreSQL 16 database, restarted, backed up and restored.

# 1. Run it on your own computer

Do this first. It takes a few minutes and proves the archives are intact.

## Backend, Windows PowerShell

```powershell
cd rkef-backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import app.main"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Backend, macOS or Linux

```bash
cd rkef-backend
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -c "import app.main"
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/health>. You should see `{"status":"ok","revision":"1.1.0"}`.

## Frontend, any system, in a second terminal

```bash
cd rkef-frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5173> and choose **Run reference case**. The first run takes about 5 to 15 seconds.

# 2. Put each folder on GitHub

Create two **empty private** repositories, `rkef-backend` and `rkef-frontend`. Do not let GitHub add a README or licence.

The root of the backend repository is the folder that contains the `app` folder, `requirements.txt` and `.python-version`. The root of the frontend repository is the folder that contains `package.json`. If you see one extra folder level on GitHub, the root is wrong.

## With the terminal

Run this inside each folder, changing the repository name:

```bash
git init
git add .
git status
git commit -m "RKEF-TWIN 1.1.0"
git branch -M main
git remote add origin https://github.com/YOUR-ACCOUNT/rkef-backend.git
git push -u origin main
```

Read the `git status` list before you commit. It must include `.github/workflows/ci.yml` and `.python-version` (or `.node-version`). It must not include `.env`, `.venv`, `node_modules`, `*.db` or any plant data.

## With GitHub Desktop

1. Choose **File, Add local repository**, pick the folder, then **create a repository**.
2. Check that the changes list shows `.github/workflows/ci.yml`. Windows Explorer hides nothing here, but macOS Finder hides names that start with a dot: press Cmd+Shift+Period to see them.
3. Commit, then **Publish repository** and keep it private.

Do not drag files into the GitHub web page: hidden folders such as `.github` are easily lost that way.

# 3. Deploy the backend on Render

1. In Render choose **New, Web Service** and connect `rkef-backend`.
2. Enter these values:

| Field | Value |
|---|---|
| Language | Python 3 |
| Branch | main |
| Root directory | leave empty |
| Build command | `python -m pip install -r requirements.txt` |
| Start command | `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |

3. Add environment variables:

| Name | Value | Note |
|---|---|---|
| `PYTHON_VERSION` | `3.12.3` | Needed. New Render services default to Python 3.14. The full three-part number is required here. |
| `TWIN_MODE` | `SIMULATION` | |
| `ALLOWED_ORIGINS` | `http://localhost:5173` for now | You replace this in step 5. |
| `DATABASE_URL` | the internal URL of a Render PostgreSQL database | Optional for a demonstration. Without it, runs are kept in a local file that is lost at every restart. |
| `API_KEYS` | `viewer:LONG-RANDOM,metallurgist:LONG-RANDOM` | Set this for anything other people can reach. Empty means open. |

4. Deploy, then open `https://YOUR-BACKEND.onrender.com/health` and `/docs`.

# 4. Deploy the frontend on Render

1. Choose **New, Static Site** and connect `rkef-frontend`.
2. Enter these values:

| Field | Value |
|---|---|
| Branch | main |
| Build command | `npm ci && npm run build` |
| Publish directory | `dist` |

3. Add environment variables:

| Name | Value |
|---|---|
| `API_BASE_URL` | `https://YOUR-BACKEND.onrender.com` (no path, no trailing slash) |
| `NODE_VERSION` | `22.24.0` |

The address is written into the page during the build. If the backend address changes, change this variable and deploy again.

# 5. Connect the two

1. Copy the static site's address, for example `https://rkef-frontend.onrender.com`.
2. In the backend service set `ALLOWED_ORIGINS` to exactly that address: scheme included, no trailing slash. Separate several addresses with commas.
3. Save and let the backend redeploy.
4. Open the static site and run the reference case.

# 6. Check the deployment

Replace the address and run these from any terminal:

```bash
API=https://YOUR-BACKEND.onrender.com
curl $API/health
curl $API/ready
curl -X POST $API/api/v1/simulate -H "Content-Type: application/json" \
  -d '{"product":"FeNi","wet_tph":100,"moisture_pct":32,"ni_pct":1.8,"fe_pct":17,"carbon_tph":2.6,"flux_tph":2,"kiln_mw":49,"ef_mw":32,"hybrid":true,"stale":false}'
curl -i -X OPTIONS $API/api/v1/simulate -H "Origin: https://not-allowed.example" -H "Access-Control-Request-Method: POST"
```

The last command must **not** return an `access-control-allow-origin` header.

In the browser check that:

- the top bar says **Online**;
- the reference run ends near calcine 872 °C, slag 1,583 °C and 480 kWh/t calcine;
- **Mass and energy** shows **Closed**;
- after you stop the backend, the desk says **Offline** and keeps the last result on screen.

In PowerShell use `curl.exe` and put the JSON in a file: `curl.exe -X POST "$API/api/v1/simulate" -H "Content-Type: application/json" -d "@docs/fixtures/simulate_request.json"`.

# 7. Free instances are for demonstrations only

Render's documentation says that a free web service stops after 15 minutes without traffic, takes about one minute to start again, and loses local files on every restart or redeploy. A free PostgreSQL database expires 30 days after creation and has no backups. Do not rely on free instances for anything people depend on.

A shared fraction of a CPU is also slower than the machine used for testing. If a run takes too long, use a paid instance, raise the time step to 60 s, or shorten the run.

# 8. Production checklist

| Topic | Action |
|---|---|
| Identity | Put the desk behind your single sign-on or a reverse proxy. API keys alone suit a small pilot. |
| Workers | Run one backend instance. Runs are owned by one process; two instances would not share the queue. Raise `SIM_WORKERS` only with spare CPU. |
| Database | Use managed PostgreSQL with daily backups. Restore one into a scratch database every quarter and open a stored run from it. |
| Migrations | The service applies pending schema versions when it starts. Back up first. `Store.downgrade()` drops the newest schema version and its data. |
| Monitoring | Alert on `/ready`, 5xx rate, queue length and failed runs. |
| Logs | The service does not log request bodies or keys. Keep it that way in any proxy. |
| Plant data | Do not send plant data to a public cloud without the owner's approval. Run on an approved host inside the correct network zone. |
| Releases | Tag both repositories with the same version. Deploy to a staging pair first. |

## Rollback

Frontend, backend and model files form one set. To go back:

1. In Render open each service, choose **Events**, find the last good deploy and choose **Rollback**. Do both services.
2. If the database schema changed, restore the backup taken before the release.
3. Check `/health`: the first two numbers of the revision must match the frontend release. Frontend 1.1.1 works with backend 1.1.0.

# 9. Fixes for common problems

| Symptom | Cause | Fix |
|---|---|---|
| `Could not open requirements file` | Wrong repository root | `requirements.txt` must be at the top level of the repository, or set **Root directory**. |
| pip builds NumPy or SciPy from source and fails | Python is not 3.12 | Set `PYTHON_VERSION` to `3.12.3` and clear the build cache. |
| `No module named app` | Started from the wrong folder | Start from the folder that contains `app`. |
| `Missing script: build` | Wrong frontend root | `package.json` must be at the top level. |
| `API_BASE_URL must be an origin` | A path or slash was added | Use only `https://host`. |
| `npm run dev` runs, but the page says "Not found" (Windows, frontend 1.1.0) | The local server misread the home page address | Use frontend 1.1.1, or open `http://127.0.0.1:5173/index.html` |
| npm warns about install scripts for esbuild | npm 11 asks before it runs install scripts | No action if the terminal then shows `dist ready` |
| Page loads, but "Cannot reach the service" | CORS, or the backend is asleep | Open `/health` first. Then compare `ALLOWED_ORIGINS` with the address bar, character by character. |
| 404 on an API path | Wrong base or path | API paths start with `/api/v1`. |
| 401 | Keys are set | Choose **Enter access key** on the desk. |
| 422 | Value outside its range | The message names the field and the correction. |
| 429 | Queue full or too many requests | Wait for a run to finish, or cancel it. |
| Old screens after a deploy | Cached build | In Render choose **Clear build cache and deploy**, then Ctrl+F5. |
| Runs disappeared | Local file database on an ephemeral disk | Set `DATABASE_URL` to PostgreSQL. |
| Run status `interrupted` | The service restarted during the run | Submit it again. Runs are never resumed silently. |

# Sources

Render documentation, read 24 December 2026: [free instances](https://render.com/docs/free), [Python version](https://render.com/docs/python-version), [Node version](https://render.com/docs/node-version), [FastAPI](https://render.com/docs/deploy-fastapi), [static sites](https://render.com/docs/static-sites). The rollback menu name is from general knowledge of Render, not from these pages.
