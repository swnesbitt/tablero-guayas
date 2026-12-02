#!/usr/bin/env python
"""RRI river product for the Tablero de Guayas (TEST site first; production output is unchanged).

    rri_rivers.py                 every cycle in the production latest.json that has an RRI cycle to show
    rri_rivers.py 2026112612      one WRF cycle
    rri_rivers.py --force         rebuild even when the inputs did not change

Reads, never writes, the /rri/ viewer store (python/rri-view/export.py output: hydro.json.gz, river_h.bin/.idx,
rivers.geojson.gz, flood.png) and the RRI ledger (rri/ops/cycle/forecast/<cycle>/state.json).  Model: RRI
(Rainfall-Runoff-Inundation) set up and operated for the Guayas basin by Deffi Putri (UIUC), run once per
WRF/MPAS ensemble member.

Writes under OUT (default /data/elnino-ec/a/snesbitt/tablero_guayas_test/rri, or $TABLERO_RRI_OUT):
  static/reaches.json     (gzip) RRI river network merged into reaches (confluence to confluence, split to <= MAXC cells),
                          LineStrings with id, km2 (drainage area at the downstream end).  Rebuilt when rivers.geojson changes.
  <wrf cycle>.json        (gzip) per reach and per forecast point: hourly member median and min-max range, the last
                          48 h of the analysis, status per tablero period; the RRI cycle shown and why.  (GEOGLOWS is a
                          separate panel on the page since 2026-11-26; gg_inside() is kept but no longer written.)
  flood/<rri cycle>.png   hardlink of the viewer's flood-probability PNG (already Web-Mercator rows, RGBA).

Status (no invented thresholds, same rules as the /rri/ viewer, decided 2026-11-26):
  tidal reaches (tidal flag of export.py)  -> 25-h mean discharge, no comparison (status 2)
  La Capilla (Daule)                        -> return period of the forecast daily peak from the gauge record (export.py lacapilla_rp)
  everything else                           -> median member peak vs the past 30 days of hourly analysis flow:
                                               status 1 above its max, 3 above its p90 (not the max), 0 at/below the p90
Fallback: if the RRI cycle matching the WRF cycle is not complete, the newest complete RRI cycle at most 36 h older.
"""
import argparse, datetime as dt, gzip, json, math, os, sys, tempfile
from pathlib import Path

import numpy as np
import pandas as pd

VIEW = Path(os.environ.get("RRI_STORE", "/data/elnino-ec/a/snesbitt/rri_view"))
LEDGER = Path("/data/elnino-ec/a/snesbitt/rri/ops/cycle/forecast")
MEMBERS = Path("/data/elnino-ec/a/snesbitt/rri/ops/members.json")
DEM = Path("/data/elnino-ec/a/snesbitt/rri/code/RRI_CUI/Project/Ecuador_test/TIDAL/adem_tidal_damcut.txt")
TABLERO = Path(os.environ.get("TABLERO_DATA", "/data/elnino-ec/a/snesbitt/tablero_guayas")) / "data"
OUT = Path(os.environ.get("TABLERO_RRI_OUT", "/data/elnino-ec/a/snesbitt/tablero_guayas_test/rri"))
MAXC = 24                 # longest reach, in 500 m river cells (~11 km): keeps status detail along long rivers
ANA_H = 48                # analysis hours shown before the forecast
MAX_AGE_H = 36            # oldest RRI cycle used for a WRF cycle
FINAL_H = 12              # an RRI cycle is final this long after its first member, even with a member missing
POINTS = {"Guayas_Guayaquil": "Guayas — Guayaquil", "Guayas_25km": "Guayas — 25 km upstream",
          "LaCapilla": "Daule — La Capilla", "Vinces": "Vinces — Vinces"}


def log(*a):
    print(dt.datetime.utcnow().strftime("%H:%M:%S"), "rri:", *a, flush=True)


def wjson(path, obj, gz=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    b = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(gzip.compress(b, 9) if gz else b)
    os.chmod(tmp, 0o644); os.replace(tmp, path)     # mkstemp is 0600: the web root needs 0644


def q3(v):
    """3 significant figures (discharge), None for missing."""
    if v is None or not np.isfinite(v):
        return None
    v = float(v)
    return 0.0 if v == 0 else float(f"{v:.3g}")


# ---------------------------------------------------------------- static network
def network():
    """RRI river cells (export.py rivers_static order = river_h.bin order) merged into reaches."""
    src = VIEW / "rivers.geojson.gz"
    out = OUT / "static/reaches.json"
    cache = OUT / "static/.reaches_cells.json"
    if out.exists() and cache.exists() and out.stat().st_mtime > src.stat().st_mtime:
        return json.loads(gzip.decompress(out.read_bytes())), json.loads(cache.read_text())
    F = json.loads(gzip.decompress(src.read_bytes()))["features"]
    n = len(F)
    key = lambda c: (round(c[0], 4), round(c[1], 4))
    xy = [f["geometry"]["coordinates"][0] for f in F]
    pos = {key(c): i for i, c in enumerate(xy)}
    down = np.array([pos.get(key(f["geometry"]["coordinates"][1]), -1) for f in F])
    down[down == np.arange(n)] = -1
    acc = np.array([f["properties"]["acc"] for f in F])
    nup = np.zeros(n, int)
    for i in range(n):
        if down[i] >= 0:
            nup[down[i]] += 1
    chains, seen = [], np.zeros(n, bool)
    for s in np.nonzero(nup != 1)[0]:
        c, i = [s], s
        while down[i] >= 0 and nup[down[i]] == 1 and not seen[down[i]]:
            i = down[i]; c.append(i)
        seen[c] = True; chains.append(c)
    for s in np.nonzero(~seen)[0]:                   # loops (should not exist): keep every cell somewhere
        if not seen[s]:
            seen[s] = True; chains.append([s])
    reaches = []
    for c in chains:
        k = max(1, math.ceil(len(c) / MAXC))
        for part in np.array_split(np.array(c), k):
            reaches.append([int(x) for x in part])
    reaches.sort(key=lambda c: -acc[c[-1]])
    feats, cells = [], []
    for rid, c in enumerate(reaches):
        last = c[-1]
        coords = [xy[i] for i in c] + ([xy[down[last]]] if down[last] >= 0 else [F[last]["geometry"]["coordinates"][1]])
        lat = xy[last][1]
        km2 = acc[last] * (0.0041667 * 111.32) ** 2 * math.cos(math.radians(lat))
        feats.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords},
                      "properties": {"id": rid, "km2": round(km2)}})
        cells.append(c[::-1])                        # downstream first: the first cell with flow represents the reach
    geo = {"type": "FeatureCollection", "n_cells": n, "features": feats}
    wjson(out, geo, gz=True); wjson(cache, cells)
    log(f"network: {n} river cells -> {len(feats)} reaches")
    return geo, cells


def dem_mask():
    with open(DEM) as fh:
        h = {}
        for _ in range(6):
            k, v = fh.readline().split()[:2]; h[k.lower()] = float(v)
    z = np.loadtxt(DEM, skiprows=6)
    return h, z > -100


def gg_inside():
    """GEOGLOWS reach ids (tablero static rivers.json) whose midpoint lies in the RRI model area."""
    p = TABLERO / "static/rivers.json"
    if not p.exists():
        return []
    gg = json.loads(gzip.decompress(p.read_bytes()))
    h, valid = dem_mask(); cs = h["cellsize"]; top = h["yllcorner"] + h["nrows"] * cs
    ins = []
    for f in gg["features"]:
        pr = f["properties"]
        c = int((pr["lon"] - h["xllcorner"]) / cs); r = int((top - pr["lat"]) / cs)
        if 0 <= r < valid.shape[0] and 0 <= c < valid.shape[1] and valid[r, c]:
            ins.append(pr["id"])
    return ins


# ---------------------------------------------------------------- which RRI cycle
def rri_status(rc):
    """(usable, complete, n, expected) for an RRI cycle in the viewer store."""
    hp = VIEW / rc / "hydro.json.gz"
    if not hp.exists():
        return None
    st = {}
    sp = LEDGER / rc / "state.json"
    if sp.exists():
        st = json.loads(sp.read_text())
    exp = st.get("expected")
    if not exp:
        exp = json.loads(MEMBERS.read_text()).get(rc[8:10], [])
    H = json.loads(gzip.decompress(hp.read_bytes()))
    mem = H.get("members", [])
    complete = set(exp) <= set(mem)
    final = complete
    if not final and st.get("first_done"):
        final = dt.datetime.utcnow() - dt.datetime.fromisoformat(st["first_done"]) > dt.timedelta(hours=FINAL_H)
    return dict(H=H, n=len(mem), expected=len(exp), complete=complete, final=final, mtime=hp.stat().st_mtime)


def choose(c):
    """The RRI cycle to show for WRF cycle c, with the reason when it is not c itself."""
    t0 = dt.datetime.strptime(c, "%Y%m%d%H")
    avail = sorted([p.name for p in VIEW.iterdir() if p.name.isdigit() and len(p.name) == 10
                    and p.name <= c and (VIEW / p.name / "hydro.json.gz").exists()
                    and t0 - dt.datetime.strptime(p.name, "%Y%m%d%H") <= dt.timedelta(hours=MAX_AGE_H)], reverse=True)
    if not avail:
        return None, None, None
    same = rri_status(c) if c in avail else None
    if same and same["final"]:
        return c, same, None
    for rc in avail:
        if rc == c:
            continue
        s = rri_status(rc)
        if s and s["final"]:
            why = {"reason": "incomplete" if same else "missing", "matching": c}
            if same:
                why.update(n=same["n"], expected=same["expected"])
            return rc, s, why
    if same:                                         # nothing complete in range: show the incomplete one, say so
        return c, same, {"reason": "partial", "matching": c, "n": same["n"], "expected": same["expected"]}
    return None, None, None


# ---------------------------------------------------------------- river_h.bin
def reader(rc, h):
    """Decode chunk k of river_h.bin (export.py hourly_products layout) -> (ana raw or None, {member: q})."""
    idx = np.frombuffer((VIEW / rc / h["idx"]).read_bytes(), "<u4")
    blob = (VIEW / rc / h["file"]).read_bytes()
    nh, nha, K = h["nh"], h["nh_ana"], h["members"]

    def read(k):
        raw = gzip.decompress(blob[idx[k]:idx[k + 1]])
        b = np.frombuffer(raw, np.uint8); half = len(b) // 2
        d = (b[:half].astype(np.uint16) | (b[half:].astype(np.uint16) << 8)).view(np.int16)
        lens = ([nha] if nha else []) + [nh] * (len(K) + len(h.get("rain_members", [])))
        rows, o = [], 0
        for L in lens:
            x = np.cumsum(d[o:o + L].astype(np.int64)) % 65536
            x = np.where(x >= 32768, x - 65536, x); o += L
            v = np.where(x == -32768, np.nan, np.sign(x) * np.expm1(np.abs(x) / h["qscale"]))
            rows.append(v)
        ana = rows.pop(0) if nha else None
        return ana, {m: rows[i] for i, m in enumerate(K)}
    return read


def f25(a):
    return pd.Series(a).rolling(25, center=True, min_periods=13).mean().to_numpy()


def series(ana, q, tidal, h_ana):
    """Member series (25-h means on tidal reaches, filtered with the analysis before them, as /rri/ does),
    their median/min/max, the analysis tail, and the member peaks."""
    M = np.stack(list(q.values()))
    if tidal:
        pre = ana[-h_ana:] if ana is not None and h_ana > 0 else np.zeros(0)
        M = np.stack([f25(np.concatenate([pre, m]))[len(pre):] for m in M])
        if ana is not None:
            med_raw = np.nanmedian(np.stack(list(q.values())), 0)
            ana = f25(np.concatenate([ana, med_raw]))[:len(ana)]
    return M, ana


def p90_of(ana):
    """90th percentile of the raw hourly analysis discharge: the same river_h.bin analysis row (the past 30 days,
    export.py hourly_products/reach_labels) that ana_max is the maximum of."""
    if ana is None:
        return None
    a = ana[np.isfinite(ana)]
    return q3(np.percentile(a, 90)) if len(a) >= 24 * 7 else None


def tidal_ref(ana):
    """2026-11-29 (Steve): tidal reaches get a status too, against the past 30 days of their 25-h mean analysis flow
    (the same quantity shown for them): (max, p90) of the 25-h mean, or (None, None) without a usable analysis."""
    if ana is None:
        return None, None
    a = f25(ana); a = a[np.isfinite(a)]
    if len(a) < 24 * 7:
        return None, None
    return q3(np.max(a)), q3(np.percentile(a, 90))


def per_period(M, h0, periods, ana_max, tidal, p90=None):
    """[v, s, r] per tablero period: v = median of member peaks in the period (m3/s); r = v / 30-day max;
    s status: 1 above the 30-day max, 3 above the 30-day p90 (not the max), 0 at or below the p90,
    2 tidal (no comparison), -1 no value."""
    hrs = h0 + np.arange(M.shape[1])                 # hours from WRF init (hour ending)
    out = []
    for p in periods:
        sel = (hrs > p["h0"]) & (hrs <= p["h1"])
        if sel.sum() < 0.5 * (p["h1"] - p["h0"]):
            out.append([None, -1, None]); continue
        v = float(np.nanmedian(np.nanmax(M[:, sel], 1)))
        if tidal and ana_max is None:
            out.append([q3(v), 2, None]); continue
        if ana_max is None or not ana_max > 0:
            out.append([q3(v), -1, None]); continue
        r = v / ana_max
        st = 1 if r > 1 else 3 if (p90 is not None and v > p90) else 0
        out.append([q3(v), st, round(r, 2)])
    return out


def pack(M, ana, h_ana):
    med = np.nanmedian(M, 0); lo = np.nanmin(M, 0); hi = np.nanmax(M, 0)
    tail = [] if ana is None else [q3(v) for v in ana[-h_ana:]]
    return dict(med=[q3(v) for v in med], lo=[q3(v) for v in lo], hi=[q3(v) for v in hi], ana=tail)


# ---------------------------------------------------------------- one WRF cycle
def build(c, force=False):
    mp = TABLERO / c / "meta.json"
    if not mp.exists():
        return None
    rc, st, why = choose(c)
    if rc is None:
        return None
    out = OUT / f"{c}.json"
    if out.exists() and not force:
        old = json.loads(gzip.decompress(out.read_bytes()))
        if old.get("rri_cycle") == rc and old.get("src_mtime") == st["mtime"] and old.get("v") == 3:
            return "unchanged"
    meta = json.loads(mp.read_text())
    H = st["H"]; h = H.get("hourly") or {}
    if not h.get("file") or not h.get("ana_max"):
        log(f"{c}: RRI {rc} has no hourly river file"); return None
    geo, cells = network()
    init = pd.Timestamp(meta["init"].replace("Z", ""))
    tf0 = pd.Timestamp(H["t_fc"][0].replace("Z", ":00"))
    h0 = int(round((tf0 - init) / pd.Timedelta(hours=1)))       # hour from WRF init of the first RRI value
    nh = h["nh"]
    # analysis hours that end right before the forecast (river_h analysis rows start at t_ana0)
    ta0 = pd.Timestamp(h["t_ana0"].replace("Z", ":00")) if h.get("t_ana0") else None
    gap = int(round((tf0 - ta0) / pd.Timedelta(hours=1))) - h["nh_ana"] if ta0 is not None else None
    h_ana = ANA_H if gap == 0 else 0
    read = reader(rc, h)
    tidal = set(h.get("tidal", [])); amax = h["ana_max"]; periods = meta["periods"]
    R = []
    for rid, chain in enumerate(cells):
        for k in chain:                              # the basin outlet cell carries no flow: step upstream past it
            ana, q = read(k)
            if q and np.nanmax(np.abs(np.stack(list(q.values())))) > 0:
                break
        else:
            continue
        td = k in tidal
        mx, p90 = tidal_ref(ana) if td else (amax[k], p90_of(ana))
        M, A = series(ana, q, td, h["nh_ana"])
        d = dict(id=rid, tidal=int(td), ana_max=mx, ana_p90=p90,
                 per=per_period(M, h0, periods, mx, td, p90))
        d.update(pack(M, A, h_ana))
        R.append(d)
    # forecast points: the river points of the /rri/ viewer, on their own cells
    F = json.loads(gzip.decompress((VIEW / "rivers.geojson.gz").read_bytes()))["features"]
    cxy = np.array([f["geometry"]["coordinates"][0] for f in F])
    P = []
    for name, label in POINTS.items():
        pt = H["points"].get(name)
        if not pt or not pt.get("river"):
            continue
        k = int(np.argmin(np.hypot(cxy[:, 0] - pt["lon"], cxy[:, 1] - pt["lat"])))
        ana, q = read(k); td = k in tidal
        mx, p90 = tidal_ref(ana) if td else (amax[k], p90_of(ana))
        M, A = series(ana, q, td, h["nh_ana"])
        d = dict(id=name, name=label, lon=pt["lon"], lat=pt["lat"], tidal=int(td), ana_max=mx,
                 ana_p90=p90, per=per_period(M, h0, periods, mx, td, p90))
        rp = H.get("summary", {}).get(name, {}).get("rp")
        if rp:
            d["rp"] = rp
        pk = np.nanmax(M, 1)
        d["peak"] = [q3(np.nanmedian(pk)), q3(np.nanmin(pk)), q3(np.nanmax(pk))]
        d.update(pack(M, A, h_ana))
        P.append(d)
    # flood probability PNG: hardlink, it is already Mercator rows (export.py)
    flood = None
    fp = VIEW / rc / "flood.png"
    if fp.exists() and H.get("flood"):
        dst = OUT / "flood" / f"{rc}.png"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_ino != fp.stat().st_ino:
            tmp = dst.with_name(f".{dst.name}.tmp")
            if tmp.exists(): tmp.unlink()
            try:
                os.link(fp, tmp)
            except OSError:
                import shutil; shutil.copy2(fp, tmp); os.chmod(tmp, 0o644)
            os.replace(tmp, dst)
        fl = H["flood"]
        flood = dict(png=f"flood/{rc}.png", bounds=fl["bounds"], ramp=fl["ramp"], pmin=fl["pmin"], res_m=fl["res_m"],
                     km2_50=H.get("flooded_km2"))
    doc = dict(v=3, wrf_cycle=c, rri_cycle=rc, fallback=why, members=H["members"], n=st["n"], expected=st["expected"],
               generated=dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), src_mtime=st["mtime"],
               t0=f"{tf0:%Y-%m-%dT%H}:00Z", h0=h0, nh=nh, h_ana=h_ana, ana_days=h.get("ana_max_days", 30),
               domain=[-80.595, -2.436667, -78.624167, -0.236667], reaches=R, points=P, flood=flood,
               tz_h=-5)
    wjson(out, doc, gz=True)
    log(f"{c}: RRI {rc}{' (fallback: ' + why['reason'] + ')' if why else ''}, {len(R)} reaches, {len(P)} points, "
        f"{st['n']}/{st['expected']} members, {out.stat().st_size // 1024} KB")
    return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cycle", nargs="?")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    cycles = [a.cycle] if a.cycle else json.loads((TABLERO / "latest.json").read_text())["cycles"]
    built = []
    for c in cycles:
        try:
            r = build(c, a.force)
            if r and r != "unchanged":
                built.append(c)
        except Exception as e:                       # one bad cycle must not stop the others (or the deploy)
            log(f"{c}: failed: {type(e).__name__}: {e}")
    have = sorted([p.stem for p in OUT.glob("??????????.json")], reverse=True)
    wjson(OUT / "index.json", {"cycles": have})
    # drop flood PNGs no cycle file refers to any more
    used = set()
    for c in have:
        try:
            d = json.loads(gzip.decompress((OUT / f"{c}.json").read_bytes()))
            if d.get("flood"): used.add(Path(d["flood"]["png"]).name)
        except Exception:
            pass
    for f in (OUT / "flood").glob("*.png") if (OUT / "flood").exists() else []:
        if f.name not in used: f.unlink()
    log(f"built {len(built)} cycle file(s); {len(have)} available")
    return 0


if __name__ == "__main__":
    sys.exit(main())
