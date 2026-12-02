#!/usr/bin/env python
"""WRF soil moisture for the Tablero de Guayas (TEST site; production output is unchanged).

    soil_fields.py                 newest cycles in the production latest.json that lack a soil file (at most --n, default 4)
    soil_fields.py 2026112612      one WRF cycle
    soil_fields.py --force         rebuild even when the member set did not change

Percent of saturation of the top soil layer (0-10 cm) from the WRF land-surface model, SMOIS[layer 0] / MAXSMC,
per member, at hour 0 and at the end of every tablero period (meta.json periods), over land (LANDMASK = 1, soil
type not water).  MAXSMC per soil type (ISLTYP, STAS 19 classes) from SOILPARM.TBL, the table both LSMs in the
ensemble read: Noah (sf_surface_physics = 2, most members) and Noah-MP (= 4, gfs-hernmynn; opt_soil = 1 reads the
same SOILPARM.TBL).  MPAS members carry SMOIS from 2026112712 (mpas2wrf.py, nearest MPAS cell); older MPAS files have none and are left out.  The 0-40 cm root-zone mean
((0.1*SMOIS0 + 0.3*SMOIS1) / 0.4 / MAXSMC) is kept for the basin numbers only.

Writes under OUT (default /data/elnino-ec/a/snesbitt/tablero_guayas_test/soil, or $TABLERO_SOIL_OUT):
  <cycle>.bin.gz   uint8, shape (slots, 3, ny, nx): p10/center/p90 across members (center = p50, or the ensemble mean
                   with TABLERO_SOIL_CENTER=mean; `center` in the JSON says which) of % saturation, 255 = not land soil;
                   same grid and row order as fields.bin (meta.json grid)
  <cycle>.json     slots (hours from init, valid UTC), members, per-member basin/province means, canton p10/p50/p90
"""
import argparse, datetime as dt, gzip, json, os, sys, tempfile
from pathlib import Path

import numpy as np
from netCDF4 import Dataset
from shapely.geometry import Point
from shapely.prepared import prep

sys.path.insert(0, str(Path(__file__).parent))
import build as B                                    # roster, file lookup, grid and masks: the tablero's own

TABLE = Path("/data/elnino-ec/a/snesbitt/wrf_ec2/wrfbuild/run/SOILPARM.TBL")
OUT = Path(os.environ.get("TABLERO_SOIL_OUT", "/data/elnino-ec/a/snesbitt/tablero_guayas_test/soil"))
WATER = 14                                           # STAS water class
# center value of the map/canton numbers: "median" (default: production unchanged) or "mean" (ensemble mean; the test site
# uses it since 2026-11-28, Steve).  p10/p90 stay the range either way.
CENTER = os.environ.get("TABLERO_SOIL_CENTER", "median").strip().lower()
if CENTER not in ("median", "mean"):
    raise SystemExit(f"TABLERO_SOIL_CENTER must be median or mean, not {CENTER!r}")


def log(*a):
    print(dt.datetime.utcnow().strftime("%H:%M:%S"), "soil:", *a, flush=True)


def maxsmc():
    """MAXSMC by STAS soil class from SOILPARM.TBL (first block)."""
    L = TABLE.read_text().splitlines()
    i = L.index("STAS"); n = int(L[i + 1].split(",")[0])
    hdr = L[i + 1].replace("'", " ").split()
    col = hdr.index("MAXSMC")                        # header "19,1 BB DRYSMC F11 MAXSMC ..."; rows "class, BB, DRYSMC, F11, MAXSMC, ..."
    out = np.full(n + 1, np.nan)
    for r in L[i + 2:i + 2 + n]:
        v = [x.strip() for x in r.split(",")]
        out[int(v[0])] = float(v[col])
    return out


def wjson(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(json.dumps(obj, separators=(",", ":"), allow_nan=False).encode())
    os.chmod(tmp, 0o644); os.replace(tmp, path)       # mkstemp is 0600: the web root needs 0644


def wbin(path, arr):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(gzip.compress(np.ascontiguousarray(arr).tobytes(), 6))
    os.chmod(tmp, 0o644); os.replace(tmp, path)


def member_file(c, d, m, h):
    """wrfout for hour h of member (d, m); the time-lagged member's first LAG_H hours come from gfs-arg (as build.py)."""
    if (d, m) == B.LAG:
        return B.files(c, "gfs", "arg")[h] if h < B.LAG_H else B.files(c, d, m)[h - B.LAG_H]
    return B.files(c, d, m)[h]


def build_cycle(c, force=False):
    mp = B.DATA / "data" / c / "meta.json"
    if not mp.exists():
        return None
    meta = json.loads(mp.read_text())
    B.NH = meta["nh"]
    mem = [(d, m) for d, m in B.core(c) + B.ai(c) + B.lags(c) if B.complete(c, d, m)]
    wrf = []
    for d, m in mem:
        with Dataset(member_file(c, d, m, 0)) as nc:
            if "SMOIS" in nc.variables and "ISLTYP" in nc.variables:
                wrf.append((d, m))
    if not wrf:
        log(f"{c}: no member with SMOIS"); return None
    names = [f"{d}-{m}" for d, m in wrf]
    oj = OUT / f"{c}.json"
    if oj.exists() and not force and json.loads(oj.read_text()).get("members") == names \
            and json.loads(oj.read_text()).get("center", "median") == CENTER:
        return "unchanged"
    cant, prov, seats = B.province()
    bas = B.basin()
    sl, la, lo = B.grid(c, prov, bas)
    ny, nx = la.shape
    assert (ny, nx) == (meta["grid"]["ny"], meta["grid"]["nx"]), "grid differs from meta.json"
    inprov, cm = B.masks(la, lo, prov, cant)
    pb = prep(bas)
    inbasin = np.array([[pb.contains(Point(x, y)) for x, y in zip(r1, r2)] for r1, r2 in zip(lo, la)])
    hours = sorted({0} | {p["h1"] for p in meta["periods"]})
    smax = maxsmc()
    S = np.full((len(wrf), len(hours), ny, nx), np.nan, "f4"); RZ = np.full_like(S, np.nan)
    land = None
    for i, (d, m) in enumerate(wrf):
        for j, h in enumerate(hours):
            with Dataset(member_file(c, d, m, h)) as nc:
                sm = np.asarray(nc["SMOIS"][0, :2][:, sl[0], sl[1]], "f4")
                st = np.asarray(nc["ISLTYP"][0][sl]).astype(int)
                lm = np.asarray(nc["LANDMASK"][0][sl]) > 0.5
            mx = smax[np.clip(st, 0, len(smax) - 1)]
            ok = lm & (st != WATER) & np.isfinite(mx) & (mx > 0) & (mx < 1)
            land = ok if land is None else land & ok
            S[i, j] = np.where(ok, 100 * np.minimum(sm[0] / mx, 1), np.nan)
            RZ[i, j] = np.where(ok, 100 * np.minimum((0.1 * sm[0] + 0.3 * sm[1]) / 0.4 / mx, 1), np.nan)
        log(f"  {c} {d}-{m}")
    Sl = np.where(land, S, np.nan)
    P = np.nanpercentile(Sl, [10, 50, 90], axis=0)              # (3, slots, ny, nx)
    if CENTER == "mean":
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)        # all-NaN (not land) cells stay NaN
            P[1] = np.nanmean(Sl, axis=0)                          # ensemble mean in the center slot
    P = np.transpose(P, (1, 0, 2, 3))
    U8 = np.where(np.isfinite(P), np.clip(np.round(P), 0, 100), 255).astype("u1")
    OUT.mkdir(parents=True, exist_ok=True)
    wbin(OUT / f"{c}.bin.gz", U8)
    mean = lambda A, msk: [[round(float(np.nanmean(A[i, j][msk & land])), 1) for j in range(len(hours))] for i in range(len(wrf))]
    def q3(v):
        q = [round(float(x), 1) for x in np.percentile(v, [10, 50, 90])]
        if CENTER == "mean": q[1] = round(float(np.mean(v)), 1)
        return q
    cant_out = {}
    for nm, msk in cm.items():
        mm = msk & land
        if mm.sum() == 0:
            continue
        cant_out[nm] = [q3([np.nanmean(S[i, j][mm]) for i in range(len(wrf))]) for j in range(len(hours))]
    init = dt.datetime.strptime(c, "%Y%m%d%H")
    doc = dict(v=1, cycle=c, generated=dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), members=names,
               excluded=[f"{d}-{m}" for d, m in mem if (d, m) not in wrf], hours=hours,
               valid=[(init + dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ") for h in hours],
               shape=[len(hours), 3, ny, nx], stats=["p10", "mean" if CENTER == "mean" else "p50", "p90"], center=CENTER, layer="0-10 cm", table=str(TABLE),
               basin_top=mean(S, inbasin), basin_rz=mean(RZ, inbasin), prov_top=mean(S, inprov), cantons=cant_out)
    ctr = (lambda a: np.mean(a, axis=0)) if CENTER == "mean" else (lambda a: np.median(a, axis=0))
    doc["basin_top_center"] = [round(float(x), 1) for x in ctr(np.array(doc["basin_top"]))]
    doc["basin_rz_center"] = [round(float(x), 1) for x in ctr(np.array(doc["basin_rz"]))]
    doc["prov_top_center"] = [round(float(x), 1) for x in ctr(np.array(doc["prov_top"]))]
    wjson(oj, doc)
    b = np.array(doc["basin_top"])
    log(f"{c}: {len(wrf)} WRF members, {len(hours)} times; basin top-10cm {CENTER} "
        + " ".join(f"h{h}:{v:.0f}%" for h, v in zip(hours, doc["basin_top_center"])))
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cycle", nargs="?")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--n", type=int, default=4)
    a = ap.parse_args()
    cycles = [a.cycle] if a.cycle else json.loads((B.DATA / "data/latest.json").read_text())["cycles"][:a.n]
    for c in cycles:
        try:
            build_cycle(c, a.force)
        except Exception as e:                       # one bad cycle must not stop the others (or the deploy)
            log(f"{c}: failed: {type(e).__name__}: {e}")
    have = sorted([p.stem for p in OUT.glob("??????????.json")], reverse=True)
    for old in have[12:]:                            # keep the newest 12 cycles
        for ext in (".json", ".bin.gz"):
            (OUT / f"{old}{ext}").unlink(missing_ok=True)
    wjson(OUT / "index.json", {"cycles": have[:12]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
