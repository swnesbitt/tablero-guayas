# Working on the Tablero de Guayas

How to change the Tablero without breaking the public site. Read this and
[COORDINATION.md](COORDINATION.md) before your first change.

## 1. What it is and who reads it

| | |
|---|---|
| Production | https://elnino-ec.climas.illinois.edu/tablero-guayas/ |
| Test site | https://elnino-ec.climas.illinois.edu/tablero-guayas-test/ (red "SITIO DE PRUEBA" banner, noindex) |
| Backup | https://swnesbitt.github.io/tablero-guayas-backup/ (ICC warm standby, built from control members only) |
| Readers | Emergency managers of the Prefectura del Guayas, and the public. Mostly on phones. Spanish first. |
| What it shows | Rain, rivers (WRF-RRI Hydro), soil moisture and satellite for the 25 cantons of Guayas, from the Ecuador WRF/MPAS ensemble, plus an LLM-written briefing |

It is public and indexed. A wrong number costs more than a stale page.

## 2. System map

```
WRF/MPAS ensemble ──┐   /data/elnino-ec/a/snesbitt/wrf_ec2/ens/fcsts/
GEOGLOWS, ens-view ─┼─> scripts/build.py ──> $DATA/data/<cycle>/ ──┐
RRI viewer store ───┘    (briefing2.py → Lumen LLM)                │
                         scripts/social.py (Instagram JPGs)        │
                                                                   ├─> scripts/deploy.sh ──> /data/elnino-ec/a/web/tablero-guayas/
web/  (app shell) ─────────────────────────────────────────────────┘     (also runs rri_rivers.py, soil_fields.py)
web-test/ + snapshot of $DATA ──> scripts/deploy_test.sh ──> /data/elnino-ec/a/web/tablero-guayas-test/
```

### Where things live on keeling

| Path | Role |
|---|---|
| `/data/keeling/a/snesbitt/python/tablero-guayas/` | **Production checkout.** `cycle.sh` runs from here, and `deploy.sh` publishes `web/` from here. |
| `scripts/cycle.sh` | Slurm job: build lock → `build.py` → (if a cycle was built) `social.py` → `deploy.sh` |
| `scripts/build.py` | Builder: roster, fields, canton table, rivers, seats, summary, briefing call |
| `scripts/briefing2.py`, `briefing_test.py` | LLM briefing (production) and its test wrapper |
| `scripts/social.py` | Instagram images and caption, held as `post.json: pending`. Nothing posts automatically. |
| `scripts/rri_rivers.py`, `rri_refresh.sh` | River views from the RRI store. `rri_refresh.sh` republishes only `rri/` after each RRI member. |
| `scripts/soil_fields.py` | WRF soil-moisture product (`?prod=wsoil`) |
| `scripts/deploy.sh` | Publishes production. **Promoter only.** |
| `scripts/deploy_test.sh` | Publishes the test site |
| `web/`, `web-test/` | App shell: `app.js`, `obs.js`, `ens10.js`, `png.js`, `help.js`, `i18n.js`, `index.html`, and others |
| `/data/elnino-ec/a/snesbitt/tablero_guayas/` | Production data store (`$DATA`): `data/latest.json` (60 cycles), `data/<cycle>/`, `rri/`, `soil/` |
| `/data/elnino-ec/a/snesbitt/tablero_guayas_test/` | Test stores: `briefing/`, `rri/`, `soil/`, `wrfh/` |
| `logs/cycle-*.out`, `logs/rri_refresh.log` | Build and refresh logs |

Python: `/data/NASA/a/snesbitt/mambaforge/envs/py3/bin/python` with `PYTHONNOUSERSITE=1`.

### Triggers

| Trigger | What runs |
|---|---|
| `ens_cycle.sh` (end of each 00/12Z driver run and the 06/18Z GFS control) | `sbatch --export=NONE scripts/cycle.sh` |
| `mpas_member_post.sh` (`TABLERO=1`) | same |
| cron `5 16 * * *` UTC | same (rebuilds 00Z once the day's GEOGLOWS run is in) |
| `rri_ops.py step_products` | `scripts/rri_refresh.sh` (rri/ subtree only) |

`cycle.sh` rebuilds a cycle when more members are available than at its last build.

### Repo vs. production (read this)

As of 2026-12-01, `main` on GitHub is **behind** what runs in production. The production checkout has large
uncommitted edits (`build.py`, `deploy.sh`, `web/*`), and several live files are **not tracked at all**:
`scripts/briefing2.py`, `briefing_test.py`, `deploy_test.sh`, `rri_refresh.sh`, `rri_rivers.py`, `soil_fields.py`,
and the whole `web-test/` directory. Until Steve commits them, a fresh clone does not have the whole system. Treat
the keeling checkout as the source of truth, and do not "fix" this yourself. Ask Steve.

## 3. Roles

| Who | Can | Cannot |
|---|---|---|
| **Promoter** (Steve, or whoever he names in writing on the issue) | Copy `web-test/` → `web/`, edit production scripts, run `deploy.sh`, merge PRs | — |
| **Collaborator** (and their Claude Code) | Branches, PRs, `web-test/`, `deploy_test.sh`, dry runs, test-store builds | Run `deploy.sh`, edit `web/` or production scripts in place, merge to `main` |

### First-time setup of a clone

The map key is not in the repo. `web/config.js` and `web-test/config.js` hold the CARTO basemap key and are
gitignored, so a fresh clone shows no basemap until you create them:

```bash
cp web/config.example.js web/config.js
cp web/config.example.js web-test/config.js
# then put the CARTO key in both files; ask Steve for it (never paste it into an issue, PR or chat log)
```

The CARTO key is restricted by referrer to the elnino-ec domain, so a local copy only shows tiles when served
from those hostnames. Building and checking data works without it.

## 4. Change workflow

1. **Issue.** Open an issue with the "Change" or "Bug" template, or comment on an existing one to claim it.
2. **Claim and branch.** Write a claim in `claims/` (see [COORDINATION.md](COORDINATION.md)). Branch from `main`:
   `git switch -c <you>/<short-topic>`. Work in **your own clone**, never in the production checkout.
3. **Edit.**
   - Front end: edit `web-test/` only.
   - Scripts: test in a way that cannot write production data. Use `TABLERO_DATA=<scratch dir>` for `build.py`
     or `deploy.sh`-style paths, `TABLERO_RRI_OUT` / `TABLERO_SOIL_OUT` for the RRI and soil builders, and
     `briefing_test.py --dump` (no model call) or `briefing_test.py <cycle>`, which writes only to
     `tablero_guayas_test/briefing/`.
4. **Test site.** `./scripts/deploy_test.sh`. It publishes `web-test/` with a **snapshot** of the current data, so
   rerun it to refresh cycles. Only one person at a time: claim it.
5. **Phone check on iOS Safari.** That is where bugs show (canvas size limits, tainted canvases from html2canvas
   SVG). Keeling's headless Chromium has no WebGL, so MapLibre cannot be screenshotted there. Check both ES and EN,
   portrait and landscape, and the PNG export if you touched it.
6. **PR** with phone screenshots, the test URL, and the template checklist filled in.
7. **Promote (promoter only).** Copy the changed files from `web-test/` → `web/`, but leave out the test-only parts:
   the noindex meta, the test banner, `?prelim` preview, and the briefing-test switch. Then run
   `./scripts/deploy.sh`.
8. **Back up before every production edit:** `cp -p <file> <file>.bak.<YYYYMMDD>-<topic>`, the existing
   convention (`*.pre-<topic>-<date>` also appears). Both deploy scripts exclude `*.bak*` and `*.pre-*`, and
   `.gitignore` ignores `*.bak*`. Name the backup in the PR so a rollback is one `cp -p`.

## 5. Hard rules

| Rule | Detail |
|---|---|
| Every number comes from data | The briefing and social images state only numbers read from data and checked by `build.check`. Never type a number into copy. |
| Times are local | Ecuador local time (UTC-5), weekday plus clock time in 24 h ("sábado 19:00"). Never "day 1" or "period A". |
| No jargon | Say "most likely" / "lo más probable" for the median and "wet scenario, 1 in 10" for p90. Never write median, p90 or percentile (river percentiles excepted). |
| No alerts, no safety advice | INAMHI and SNGRE do that. Do not name or issue warnings. Do not discuss past forecasts or model skill. |
| Spanish default, English toggle | New strings go in `i18n.js` (or `data-i18n`). A missing translation falls back to English, never to a blank. Use American spelling in code and English copy. |
| Model naming | The river model is "WRF-RRI Hydro" (es: "el modelo WRF-RRI Hydro"), never a bare "RRI". |
| Operational notice | Optional `$DATA/data/notice.json` (added 2026-12-01): `{"until": ISO-UTC, "es", "en", "link", "link_es", "link_en"}`. `app.js` shows it as a banner under the header until `until`, and a missing or expired file shows nothing. It goes live at the next `deploy.sh` (data rsync). Delete it when done. Promoter writes it. |
| Cache-busting | `deploy.sh` and `deploy_test.sh` rewrite `?v=` on `app/obs/png/i18n/help/copyright/partners/ens10.js` and `illinois.css`. A **new** JS file must be added to that sed, or phones keep stale copies. |
| License | CC BY-NC 4.0 and the legal notice live in `summary.txt` and `aviso-legal.html`. Do not drop them. |
| Secrets | Never print, paste or commit them. They live in `~/.secrets/lumen.env` (Lumen LLM URL, key, model), `~/.secrets/anthropic.env` (Anthropic fallback, currently empty) and `web/config.js` and `web-test/config.js` (CARTO key, gitignored; the template is `web/config.example.js`; see "First-time setup" in §3). Name the file, never the value. |
| Private observations | CELEC and INAMHI station data (ec-gauges ledger private sources, `/verif/stations/`) never go into this repo, an issue, a PR or a screenshot. |
| Argentina is off-limits | Do not touch `wrf_realtime4`, `wxvec-ar`, or anything in the Argentina system. |
| Production deploy | Do not run `deploy.sh`, `cycle.sh` or `rri_refresh.sh`, or `sbatch` a tablero job, unless you are the promoter or the promoter told you to on the issue. |
| Web server | Static only, `.htaccess` 500s the site, symlinks 403. Deploys use `umask 022` and `--chmod=D755,F644`, because `mkstemp` files are 0600 and give a 403. Keep those flags. |
| Publishing location | Never put a backup file in the web root. |

## 6. Roster changes

The ensemble roster changes every week or two. Old cycles must keep the roster they ran with.

1. In `build.py`, add a **new** switch constant (pattern: `ROSTER_SWITCH`, `ACM2_SWITCH`, `MPAS_SWITCH`,
   `COMBO_SWITCH`, `HERN_DROP`) and a branch in `core(c)`, `ai(c)` or `lags(c)`. **Never edit an old list.**
2. Check `AIGFS_BACKUP` and the cycle-discovery glob in `build.py`.
3. Also do not edit old rosters in `rri_rivers.py`.
4. Update the member count in `help.js` / `como-usar.html` (test first).
5. Mirror the change elsewhere. These are outside this repo, so they are the promoter's or Steve's call:
   wrf-ensview (`ensview/config.py`, `ens_viewer_cycle.sh`), wrf-datos `members.py`, wrf-verif (`ens_score.py`,
   `grid_score.py`), RRI `ops/members.json`, and `claude-wrf-ops` `ops_status`. A missed mirror once stalled a
   viewer for two days.

## 7. Debugging checklist

| Symptom | Check |
|---|---|
| Page stale | `cat $DATA/data/latest.json \| head -c 80`. Then `squeue -u snesbitt -n tablero`, then `tail -50 logs/cycle-*.out`. `lock busy` means another build holds `.build.lock`. If no `: done (` line appears, the build decided nothing changed (members not complete yet). |
| Phone shows old app | The cache-bust did not run (deploy failed partway), or a new JS file is missing from the `?v=` sed. |
| 403 | A file or directory mode came from `mkstemp` or `mktemp -d`. Check that the `--chmod=D755,F644` flags are still in the deploy script. Look for a symlink in the tree. |
| 500 | A `.htaccess` got published. |
| Briefing missing or odd | Look in the log for the briefing lines. Lumen returns 500 at ~6 min, and the Anthropic fallback is empty, so v1 `build.briefing()` takes over. If both fail, no summary is shown. Rebuild with `cycle.sh <cycle> --force`, or `--no-summary` if Lumen is down (promoter). Reproduce with `briefing_test.py --dump` / `briefing_test.py <cycle>`. |
| Member missing | Read `wrf_ec2/ens/logs/cycle-*.out`, not the run dir. Then check that `core()/ai()/lags()` know the member for that cycle date. MPAS and AIFS do not gate a cycle; they join when complete. |
| Rivers stale | `logs/rri_refresh.log`. `rri_rivers.py` failure is non-fatal, and the last published `rri/` stays. |
| Soil "not available" | `soil_fields.py` failed or timed out (900 s). Production keeps the last `soil/`. |
| Test site shows old data | It is a snapshot. Rerun `deploy_test.sh`. |
| Map blank on one browser | WebGL blocked (Brave shield, old device). Not a data problem. |

References on keeling: the `tablero` Claude skill (`~/.claude/skills/tablero/`, `ref/build-py.md`,
`ref/briefing.md`, `ref/alertas-social.md`) and the shared site contract `/data/keeling/a/snesbitt/python/WEB.md`.
