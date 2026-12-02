#!/usr/bin/env python
"""Build the Tablero de Guayas data for the newest complete WRF ensemble cycle.

    build.py                 newest cycle whose eight core members (GFS/IFS, plus ICON from 2026110100) are done
    build.py 2026102700      one cycle
    build.py --force         rebuild even if nothing changed
    build.py --no-summary    skip the UIUC.chat briefing

Writes under DATA/data/: static/ (cantons, seats, rivers) once, and per cycle
meta.json, fields.bin.gz and point blocks pt_<by>_<bx>.bin.gz.  A cycle is
rebuilt when more members are available than at its last build (the AI members
are separate jobs and often finish later, and the time-lagged 06Z/18Z GFS-ARG
member arrives about an hour after the 00Z/12Z ensemble).
"""
import time, urllib.error
import argparse, datetime as dt, glob, gzip, json, os, re, shutil, sys, tempfile, urllib.request, html
from pathlib import Path

import numpy as np
import pandas as pd
from netCDF4 import Dataset, num2date
from shapely.geometry import shape, Point, mapping, Polygon, MultiPolygon
from shapely.ops import unary_union
from shapely.prepared import prep

EC2 = "/data/elnino-ec/a/snesbitt/wrf_ec2"
DATA = Path(os.environ.get("TABLERO_DATA", "/data/elnino-ec/a/snesbitt/tablero_guayas"))
GADM = "/data/keeling/a/snesbitt/python/alertas/gadm41_ECU_2.json"
BASIN = "/data/keeling/a/snesbitt/python/alertas/gis/guayas_basin.geojson"   # HydroBASINS L6, same outline as alertas/verif
SEATS = Path(__file__).with_name("seats.json")
GG_WEB = Path("/data/elnino-ec/a/web/geoglows/data")
SECRET = "/data/keeling/a/snesbitt/.secrets/lumen.env"
CLAUDE_SECRET = "/data/keeling/a/snesbitt/.secrets/anthropic.env"   # ANTHROPIC_API_KEY=...; fallback when Lumen fails
CLAUDE_MODEL = "claude-opus-5-5"
TZ_H = -5
NH = 72          # set per cycle in main(): 72 h runs before 2026102800, 82 h after


def run_hours(c):
    return 72 if str(c) < "2026102800" else 82
# The roster changed at 2026110100: ICON joined, the wet IFS ALEJ/HERN and the GFS ALEJ/HERN members
# left, GFS gained two MYNN-PBL members.  Older cycles keep the roster they ran with.
ROSTER_SWITCH = "2026110100"
CORE_OLD = [("gfs", m) for m in ("arg", "alej", "hern", "argnssl")] + [("ifs", m) for m in ("arg", "alej", "hern", "argnssl")]
CORE_NEW = ([("gfs", m) for m in ("arg", "argnssl", "argmynn", "hernmynn")]
            + [("ifs", m) for m in ("arg", "argnssl")] + [("icon", m) for m in ("arg", "argnssl")])


# 2026111900: the GFS MYNN member argmynn (wettest PBL in the Nov comparison) gave way to argacm2 (ACM2 PBL,
# Pleim-Xiu surface layer and LSM).
ACM2_SWITCH = "2026111900"
CORE_ACM2 = [(d, "argacm2" if (d, m) == ("gfs", "argmynn") else m) for d, m in CORE_NEW]


# 2026112200: gfs-argnssl and icon-hern gave way to two MPAS-A members (15-3.5 km mesh, convection-permitting
# suite), converted to the d02 grid by mpas/tools/mpas2wrf.py.  The core loses gfs-argnssl; the MPAS pair sits
# with AIFS as members that join when complete but never hold the cycle (they finish ~08:15Z / ~20:15Z).
MPAS_SWITCH = "2026112200"
CORE_MPAS = [dm for dm in CORE_ACM2 if dm != ("gfs", "argnssl")]
MPAS = [("gfs", "mpascp"), ("icon", "mpascp"), ("ifs", "mpascp")]   # ifs-mpascp added (not a swap), ~11:00Z / ~23:00Z

# 2026112500: for IFS and ICON, argnssl gave way to combomynnweno (MYNN-EDMF PBL + WENO-PD moisture advection +
# Kevin's combo dynamics, Thompson as ARG).  A one-for-one swap: the core keeps its size.
COMBO_SWITCH = "2026112500"
CORE_COMBO = [(d, "combomynnweno" if d in ("ifs", "icon") and m == "argnssl" else m) for d, m in CORE_MPAS]
# 2026112800: gfs-hernmynn dropped (wettest member against IMERG over the basin, +43% in Nov): 10 members.
HERN_DROP = "2026112800"
CORE_10 = [dm for dm in CORE_COMBO if dm != ("gfs", "hernmynn")]


def core(c):
    c = str(c)
    return (CORE_OLD if c < ROSTER_SWITCH else CORE_NEW if c < ACM2_SWITCH
            else CORE_ACM2 if c < MPAS_SWITCH else CORE_MPAS if c < COMBO_SWITCH else CORE_COMBO if c < HERN_DROP
            else CORE_10)


CORE = CORE_ACM2
AI = [("aifs", "arg"), ("aigfs", "arg")]
# Stands in for AIGFS when NOAA's AWS feed has no cycle (ai_prefetch_ec2.sh submits it): HERN physics,
# the fastest member (~85 min), on ICON ICs from 2026110800 (GFS before).  Used only when aigfs-arg is incomplete.
AIGFS_BACKUP = [("icon", "hern"), ("gfs", "hern")]


def ai(c):
    if str(c) >= MPAS_SWITCH:
        return [("aifs", "arg")] + MPAS
    b = None if complete(c, "aigfs", "arg") else next((b for b in AIGFS_BACKUP if complete(c, *b)), None)
    if b:
        return [("aifs", "arg"), b]
    return AI
# Time-lagged member: the operational GFS-ARG control started 6 h later (the 06Z run for the 00Z cycle,
# 18Z for 12Z).  Its first 6 h, before it starts, are filled from this cycle's gfs-arg (same physics).
LAG = ("gfs", "arglag6")
LAG_H = 6
LAG_SWITCH = "2026110100"


def lags(c):
    return [LAG] if str(c) >= LAG_SWITCH else []


def lag_cycle(c):
    return (dt.datetime.strptime(c, "%Y%m%d%H") + dt.timedelta(hours=LAG_H)).strftime("%Y%m%d%H")
PERIODS = [(0, 24), (24, 48), (48, 72), (0, 72)]
# Accumulation days start at 17 local for the 12Z run and 05 local for the 00Z run (both f10);
# the run ends at f72, so Day 3 is short.
START_H = {0: 10, 12: 10}
REGIONS = {   # English key -> (Spanish name, cantons by GADM id)
    "north": ("norte", ["ElEmpalme", "Balzar", "Colimes", "Palestina", "SantaLucia"]),
    "center": ("centro", ["UrbinaJado", "Daule", "Nobol", "Samborondón", "Durán", "SanJacintodeYaguachi"]),
    "west": ("oeste", ["PedroCarbo", "LomasdeSargentillo", "IsidroAyora"]),
    "east (Andean foothills)": ("este (estribaciones andinas)", ["AlfredoBaquerizoMoreno", "SimonBolivar", "Milagro", "Naranjito",
                                "GeneralAntonioElizalde", "CoronelMarcelinoMaridueña", "ElTriunfo"]),
    "southwest": ("suroeste", ["Guayaquil", "Playas"]),
    "south": ("sur", ["Naranjal", "Balao"]),
}
REGION_OF = {c: r for r, (_, cs) in REGIONS.items() for c in cs}


def periods_for(init):
    h = START_H.get(init.hour, 0)
    d = [(min(h + 24 * k, NH), min(h + 24 * (k + 1), NH)) for k in range(3)]
    # then 12-hour windows (05-17 and 17-05 local), kept after the days so indices 0-3 stay the same
    half = [(a, min(a + 12, NH)) for a in range(h, NH, 12) if min(a + 12, NH) - a >= 6]
    return d + [(h, d[-1][1])] + half
THR = (25, 50, 100)
RP_T = (2, 5, 10, 25, 50, 100)
BLK = 16
KEEP = 60
PCTL = [0, 1, 2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98, 99, 99.5, 99.9, 100]


def log(*a):
    print(dt.datetime.utcnow().strftime("%H:%M:%S"), *a, flush=True)


def member_dir(c, drv, m):
    if (drv, m) == LAG:
        return member_dir(lag_cycle(c), "gfs", "arg")
    if drv in ("gfs", "ifs") and m == "arg":
        return f"{EC2}/fcsts/{c}-WRF4.7.1-{drv.upper()}-GUAYAS2-ARG"
    return f"{EC2}/ens/fcsts/{c}-{drv}-{m}"


def files(c, drv, m):
    y = lag_cycle(c)[:4] if (drv, m) == LAG else c[:4]
    return sorted(glob.glob(f"{member_dir(c, drv, m)}/wrfout_d02_{y}-*"))


def complete(c, drv, m):
    need = run_hours(c) + 1 - (LAG_H if (drv, m) == LAG else 0)
    return len(files(c, drv, m)) >= need


ENSLOG = "/data/elnino-ec/a/snesbitt/wrf_ec2/ens/logs"


def driver_done(c, drv):
    """True when an ens_cycle.sh job for this cycle and driver has finished (any rc), per its log."""
    pat = re.compile(rf"cycle {c} {drv} \(\w+\) done rc=")
    cut = time.time() - 3 * 86400
    for f in glob.glob(f"{ENSLOG}/cycle-*.out"):
        try:
            if os.path.getmtime(f) < cut:
                continue
            with open(f, errors="replace") as fh:
                if pat.search(fh.read()):
                    return True
        except OSError:
            pass
    return False


def latest_cycle():
    # A cycle is ready when every core member is complete, or when at most one is missing and that
    # member's driver job has already finished (a failed member must not hold the site on an old cycle).
    # From 2026112200 the site publishes in stages (user, 2026-11-22): first once the GFS- and ICON-driven WRF
    # members are done (~08:00Z / ~20:00Z), then rebuilds as each later member lands (MPAS ~08:15, WRF-IFS ~10:20,
    # MPAS-IFS ~11:00, the 06Z/18Z lagged GFS ~11:40), since build() rebuilds whenever the member count grows.
    # So IFS no longer gates the cycle, and cycles are found by a GFS member (the IFS dirs appear only at ~10:20Z).
    # found by gfs-argacm2 (from 2026111900) or gfs-hernmynn (until 2026112712; dropped from 2026112800)
    cs = sorted({os.path.basename(d).split("-")[0] for g in ("hernmynn", "argacm2")
                 for d in glob.glob(f"{EC2}/ens/fcsts/*-gfs-{g}")}, reverse=True)
    for c in cs[:8]:
        gate = [dm for dm in core(c) if not (str(c) >= MPAS_SWITCH and dm[0] == "ifs")]
        miss = [(d, m) for d, m in gate if not complete(c, d, m)]
        if not miss:
            return c
        if len(miss) == 1 and driver_done(c, miss[0][0]):
            log(f"{c}: {miss[0][0]}-{miss[0][1]} missing after its job finished; building without it")
            return c
    return None


def wjson(path, obj, gz=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp")
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    with os.fdopen(fd, "wb") as f:
        f.write(gzip.compress(raw, 6) if gz else raw)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def wbin(path, arr):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(gzip.compress(np.ascontiguousarray(arr).astype("<u2").tobytes(), 6))
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def merc_y(lat):
    return np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))


def inv_merc(y):
    return np.degrees(2 * np.arctan(np.exp(y)) - np.pi / 2)


# ---------------------------------------------------------------- geography
def province():
    g = json.load(open(GADM))
    gy = [f for f in g["features"] if f["properties"]["NAME_1"] == "Guayas"]
    seats = json.load(open(SEATS))
    cant = [(f["properties"]["NAME_2"], shape(f["geometry"])) for f in gy]
    # GADM cantons do not abut exactly; the raw union keeps ~240 sliver holes along shared edges
    u = unary_union([c[1] for c in cant])
    parts = [Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area > 5 / 12321]) for p in getattr(u, "geoms", [u])]
    return cant, MultiPolygon(parts), seats


def basin():
    return shape(json.load(open(BASIN))["features"][0]["geometry"])


def grid(c, prov, bas):
    """The maps cover the province AND the Guayas basin, which reaches north and east into the Andes."""
    first = next((m for m in core(c) + ai(c) if files(c, *m)), CORE[0])   # any member: GFS ARG may be missing
    with Dataset(files(c, *first)[0]) as nc:
        la = np.asarray(nc["XLAT"][0]); lo = np.asarray(nc["XLONG"][0])
    b = unary_union([prov, bas]).bounds; pad = 0.06
    m = (lo >= b[0] - pad) & (lo <= b[2] + pad) & (la >= b[1] - pad) & (la <= b[3] + pad)
    iy, ix = np.where(m)
    sl = (slice(iy.min(), iy.max() + 1), slice(ix.min(), ix.max() + 1))
    return sl, la[sl], lo[sl]


def masks(la, lo, prov, cant):
    pp = prep(prov)
    inprov = np.array([[pp.contains(Point(x, y)) for x, y in zip(r1, r2)] for r1, r2 in zip(lo, la)])
    cm = {}
    for nm, geom in cant:
        pg = prep(geom)
        cm[nm] = np.array([[pg.contains(Point(x, y)) for x, y in zip(r1, r2)] for r1, r2 in zip(lo, la)])
        if cm[nm].sum() < 2:          # tiny canton: nearest cells to its centroid
            p = geom.representative_point()
            d = (lo - p.x) ** 2 + (la - p.y) ** 2
            cm[nm] = d <= np.sort(d.ravel())[1]
    return inprov, cm


def static(prov, cant, seats, rivers, bas):
    feats = [{"type": "Feature", "properties": {"id": nm, "name": seats[nm]["name"]},
              "geometry": mapping(geom)} for nm, geom in cant]
    pts = [{"type": "Feature", "properties": {"id": k, "name": v["seat"], "canton": v["name"]},
            "geometry": {"type": "Point", "coordinates": [v["lon"], v["lat"]]}} for k, v in seats.items()]
    wjson(DATA / "data/static/geo.json", {
        "cantons": {"type": "FeatureCollection", "features": feats},
        "province": {"type": "Feature", "properties": {}, "geometry": mapping(prov)},
        "basin": {"type": "Feature", "properties": {"name": "Cuenca del Río Guayas"}, "geometry": mapping(bas.simplify(0.002))},
        "seats": {"type": "FeatureCollection", "features": pts}})
    wjson(DATA / "data/static/rivers.json", rivers, gz=True)


# ---------------------------------------------------------------- ensemble
def read_member(fs, sl):
    acc, wnd = [], []
    for f in fs[:NH + 1]:
        with Dataset(f) as nc:
            a = np.asarray(nc["RAINNC"][0][sl], "f4") + np.asarray(nc["RAINC"][0][sl], "f4")
            if "RAINSH" in nc.variables:
                a += np.asarray(nc["RAINSH"][0][sl], "f4")
            acc.append(a); wnd.append(np.asarray(nc["WSPD10MAX"][0][sl], "f4"))
    acc = np.stack(acc)
    return np.clip(np.diff(acc, axis=0), 0, None), np.stack(wnd)[1:]      # (72,ny,nx) each


def q(a, p, axis=0):
    return np.percentile(a, p, axis=axis)


def u16(a, scale):
    return np.clip(np.round(np.nan_to_num(a) * scale), 0, 65535).astype("<u2")


def coverage(R, inprov, cm, init):
    """Heavy-rain extent and timing per day, from each member's own field: the ensemble median smooths
    isolated storms away, so extent is measured member by member and then summarized."""
    rmask = {rg: np.any([cm[c] for c in cs], axis=0) for rg, (_, cs) in REGIONS.items()}
    loc = lambda h: (init + dt.timedelta(hours=h + TZ_H))
    out = []
    for k, (h0, h1) in enumerate(PERIODS[:3]):
        tot = R[:, h0:h1].sum(1)                                            # (nm, ny, nx)
        f25 = 100 * (tot[:, inprov] >= 25).mean(1)                          # % of the province, per member
        f50 = 100 * (tot[:, inprov] >= 50).mean(1)
        c25, c50 = float(np.median(f25)), float(np.median(f50))
        n25 = int(round(100 * (f25 >= 1).mean()))
        if c25 >= 50: lab = "WIDESPREAD"
        elif c25 >= 15: lab = "SCATTERED"
        elif c25 >= 1 or n25 >= 30: lab = "ISOLATED"
        else: lab = "NONE"
        where = sorted(((float(np.median(100 * (tot[:, rmask[rg]] >= 25).mean(1))), rg) for rg in REGIONS), reverse=True)
        where = [f"{rg} {round(v)}%" for v, rg in where if v >= 5]
        # timing: share of the province raining >= 5 mm/h each hour, averaged over members
        prof = 100 * (R[:, h0:h1][:, :, inprov] >= 5).mean(-1).mean(0)
        line = (f"Heavy rain extent day{k + 1}: {lab}. In the typical member, {round(c25)}% of the province gets 25mm or more "
                f"and {round(c50)}% gets 50mm or more; {n25}% of members put 25mm or more over at least 1% of the province. "
                f"Regions with the most area at 25mm or more (typical member): {', '.join(where) if where else 'none'}.")
        if prof.max() >= 0.5:
            i = int(np.argmax(prof)); a = b = i
            while a > 0 and prof[a - 1] >= prof[i] / 2: a -= 1
            while b < len(prof) - 1 and prof[b + 1] >= prof[i] / 2: b += 1
            fmt = lambda t: t.strftime("%a %d %b %H:00")
            line += (f" Heaviest hours (rain of 5mm per hour or more) from {fmt(loc(h0 + a))} to {fmt(loc(h0 + b + 1))} local, "
                     f"peaking around {loc(h0 + i).strftime('%H:00')} local.")
        else:
            line += " No concentrated period of heavy hourly rain."
        out.append(line)
    return out


RAIN_TYPES = ["little or no rain", "scattered light rain", "widespread light rain", "scattered heavy rain", "widespread heavy rain"]


def rain_type(R, inprov, init, mem, od=None):
    """Hourly rain type over the province, member by member (2026-11-17).
    Per member and hour: wet area = % of the province with >= 0.5 mm/h, heavy area = % with >= 5 mm/h.
    Type: heavy area >= 20% widespread heavy; >= 3% scattered heavy; else wet area >= 40% widespread light;
    >= 5% scattered light; else little or none.  Each hour gets the most common type across members and the
    share of members giving it; consecutive hours with the same type are merged (one-hour blips are folded
    into the hour before)."""
    r = R[:, :, inprov]
    wet = 100 * (r >= 0.5).mean(-1); hv = 100 * (r >= 5).mean(-1)                       # (nm, NH)
    cls = np.where(hv >= 20, 4, np.where(hv >= 3, 3, np.where(wet >= 40, 2, np.where(wet >= 5, 1, 0))))
    nm = cls.shape[0]
    mode = np.array([np.bincount(cls[:, h], minlength=5).argmax() for h in range(cls.shape[1])])
    share = np.array([100 * (cls[:, h] == mode[h]).mean() for h in range(cls.shape[1])])
    names = [f"{d}-{m}" for d, m in mem]
    loc = lambda h: init + dt.timedelta(hours=h + TZ_H)
    out = ["HOURLY RAIN TYPE over the province (each member classified hour by hour: wet = 0.5 mm/h or more, "
           "heavy = 5 mm/h or more; agreement = share of the members giving that type):"]
    hourly = []
    for k, (h0, h1) in enumerate(PERIODS[:3]):
        m = mode[h0:h1]
        runs, a = [], 0
        for i in range(1, len(m) + 1):
            if i == len(m) or m[i] != m[a]:
                runs.append([a, i, int(m[a])]); a = i
        while len(runs) > 1 and min(b - a for a, b, _ in runs) < 2:       # fold periods under 2 h into a neighbor
            j = min(range(len(runs)), key=lambda r: runs[r][1] - runs[r][0])
            nb = j - 1 if j > 0 else 1
            lo, hi = min(runs[j][0], runs[nb][0]), max(runs[j][1], runs[nb][1])
            keep = runs[nb][2]
            runs[min(j, nb)] = [lo, hi, keep]; del runs[max(j, nb)]
        parts = []
        for a, b, t in runs:
            hs = list(range(h0 + a, h0 + b))
            mt = [int(np.bincount(cls[j, hs], minlength=5).argmax()) for j in range(nm)]   # each member's type
            agree = round(100 * mt.count(t) / nm)
            cnt = ", ".join(f"{mt.count(c)} {RAIN_TYPES[c].replace(' rain', '')}" for c in range(4, -1, -1) if mt.count(c))
            w = round(float(np.median(wet[:, hs].mean(1)))); x = round(float(np.median(hv[:, hs].mean(1))), 1)
            parts.append(f"{loc(h0 + a).strftime('%a %H:00')}-{loc(h0 + b).strftime('%H:00')} {RAIN_TYPES[t]} "
                         f"(agreement {agree}%; members: {cnt}; typical wet area {w}%, heavy area {x}%)")
        out.append(f"  day{k + 1}: " + "; ".join(parts))
    for h in range(cls.shape[1]):
        hourly.append({"t": loc(h).strftime("%Y-%m-%dT%H:00"), "type": int(mode[h]), "agree": int(round(share[h])),
                       "wet50": round(float(np.median(wet[:, h])), 1), "heavy50": round(float(np.median(hv[:, h])), 1)})
    if od is not None:
        wjson(od / "raintype.json", {"types": RAIN_TYPES, "members": names, "hourly": hourly,
                                      "per_member": cls.tolist(), "note": rain_type.__doc__})
    return out


def areal_totals(R, inprov, inbasin):
    """Area-mean rain over the province and the Guayas basin, per member, then median / p90 (2026-11-17)."""
    out = []
    for name, m in (("PROVINCE of Guayas", inprov), ("GUAYAS RIVER BASIN", inbasin)):
        if not m.any():
            continue
        parts = []
        for k, (h0, h1) in enumerate(PERIODS[:3]):
            v = R[:, h0:h1].sum(1)[:, m].mean(1)
            parts.append(f"day{k + 1} median {round(float(q(v, 50)), 1)}mm p90 {round(float(q(v, 90)), 1)}mm")
        v = R[:, PERIODS[0][0]:PERIODS[2][1]].sum(1)[:, m].mean(1)
        out.append(f"{name} area-mean rain: " + "; ".join(parts)
                   + f"; 3-day total median {round(float(q(v, 50)), 1)}mm p90 {round(float(q(v, 90)), 1)}mm")
    return out


def top_cantons(rows):
    """Province-wide ranking of canton-mean rain per day, by median and by p90."""
    out = []
    for k in range(3):
        bm = sorted(rows, key=lambda r: -r["per"][k][0])[:3]
        bp = sorted(rows, key=lambda r: -r["per"][k][1])[:3]
        out.append(f"TOP CANTONS day{k + 1}: highest median " + ", ".join(f"{r['name']} [{r['region']}] {r['per'][k][0]}mm" for r in bm)
                   + "; highest p90 " + ", ".join(f"{r['name']} [{r['region']}] {r['per'][k][1]}mm" for r in bp))
    return out


def trend7(seats):
    """Next 7 days from the global ensembles (newest 00/12Z ensemble-viewer cycle), averaged over the 25 canton
    seats' ~28 km cells: the grand ensemble and each model, for the briefing's trend section."""
    try:
        man = json.loads((ENSVIEW / "manifest.json").read_text())
        c = next(x for x in man["cycles"] if x["cycle"][8:10] in ("00", "12") and x.get("cities_summary"))
        doc = json.loads((ENSVIEW / "data" / c["cycle"] / "streams" / c["cities_summary"]).read_text())
    except Exception as e:
        return [f"GLOBAL ENSEMBLES 7-DAY: not available ({e})"]
    now = dt.datetime.utcnow()
    keep = [i for i, d in enumerate(doc["days"]) if dt.datetime.strptime(d["end"], "%Y-%m-%dT%H:%MZ") > now][:7]
    lab = lambda iso: (dt.datetime.strptime(iso, "%Y-%m-%dT%H:%MZ") + dt.timedelta(hours=TZ_H + 12)).strftime("%a %d %b")
    nm = lambda pid, d: (seats.get(pid) or {}).get("name", d)
    out = [f"GLOBAL ENSEMBLES 7-DAY (cycle {c['cycle']}; IFS ENS, AIFS ENS, GEFS, AIGEFS, ICON-EPS; 07:00-07:00 Ecuador days; "
           "rain averaged over the 25 canton seats' ~28 km cells; past day 5 a trend, not an amount):"]
    g = doc["models"].get("grand")
    if g:
        for i in keep:
            p50 = [x[i] for x in (r for r in g["p50"]) if x[i] is not None]
            p90 = [x[i] for x in (r for r in g["p90"]) if x[i] is not None]
            if not p50:
                continue
            j = max(range(len(g["p50"])), key=lambda j: g["p50"][j][i] or -1)
            out.append(f"  {lab(doc['days'][i]['start'])}: grand ensemble median {np.mean(p50):.0f}mm p90 {np.mean(p90):.0f}mm; "
                       f"wettest seat {nm(doc['places'][j]['id'], doc['places'][j]['seat'])} median {g['p50'][j][i]:.0f}mm ({g['n'][i]} members)")
    for k in ("ifs_ens", "aifs_ens", "gefs_p25", "aigefs_ens", "icon_eps"):
        m = doc["models"].get(k)
        if not m:
            continue
        vals = []
        for i in keep:
            v = [x[i] for x in m["p50"] if x[i] is not None]
            vals.append(f"{np.mean(v):.0f}" if v else "-")
        out.append(f"  {m['label']} median by day: " + " / ".join(vals) + "mm")
    return out


def vs_yesterday(c, rows):
    """Same canton rows from the run 24 h earlier, matched on the period's local start; its day k+1 is today's day k."""
    pm = DATA / "data" / (dt.datetime.strptime(c, "%Y%m%d%H") - dt.timedelta(hours=24)).strftime("%Y%m%d%H") / "meta.json"
    if not pm.exists():
        return []
    y = json.loads(pm.read_text())
    yrow = {r["id"]: r for r in y["cantons"]}
    loc = lambda h: (dt.datetime.strptime(c, "%Y%m%d%H") + dt.timedelta(hours=h + TZ_H)).strftime("%Y-%m-%dT%H:%M")
    out = [f"CHANGE SINCE YESTERDAY'S RUN ({y['cycle'][:8]} {y['cycle'][8:]}Z), same local time windows:"]
    for k, (h0, h1) in enumerate(PERIODS[:3]):
        j = next((j for j, p in enumerate(y["periods"][:3]) if p["start_local"] == loc(h0) and p["hours"] == h1 - h0), None)
        if j is None:
            out.append(f"day{k + 1}: not covered by yesterday's run (no comparison possible)"); continue
        def tag(t, p):
            return "WETTER" if t >= 1.3 * p and t - p >= 5 else "DRIER" if p >= 1.3 * t and p - t >= 5 else "SIMILAR"
        tm = np.mean([r["per"][k][0] for r in rows]); ym = np.mean([yrow[r["id"]]["per"][j][0] for r in rows if r["id"] in yrow])
        parts = [f"province {tag(tm, ym)} (mean canton median today {tm:.1f}mm, yesterday {ym:.1f}mm)"]
        for rg in REGIONS:
            rr = [r for r in rows if r["region"] == rg and r["id"] in yrow]
            t = max(r["per"][k][0] for r in rr); p = max(yrow[r["id"]]["per"][j][0] for r in rr)
            t5 = max(r["per"][k][3] for r in rr); p5 = max(yrow[r["id"]]["per"][j][3] for r in rr)
            parts.append(f"{rg} {tag(t, p)} (highest median today {t}mm, yesterday {p}mm; highest chance>=50mm today {t5}%, yesterday {p5}%)")
        out.append(f"day{k + 1} (was yesterday's day{j + 1}): " + "; ".join(parts))
    return out


IMERG = Path("/data/scratch/a/snesbitt/gan-ec/imerg_early")     # GAN-EC ingest: half-hourly mm/h, time = start


def imerg_hours(t0, t1):
    """Hourly IMERG Early fields from t0, contiguous, stopping at the first missing half-hour or t1."""
    got = {}
    for d in pd.date_range(t0.date(), t1.date()):
        f = IMERG / f"imerg_early_{d:%Y%m%d}.nc"
        if not f.exists():
            continue
        with Dataset(f) as nc:
            la, lo = np.asarray(nc["lat"][:]), np.asarray(nc["lon"][:])
            tt = num2date(nc["time"][:], nc["time"].units, only_use_cftime_datetimes=False)
            for i, t in enumerate(tt):
                got[dt.datetime(t.year, t.month, t.day, t.hour, t.minute)] = np.asarray(nc["precipitation"][i], "f4")
    hrs = []
    while t0 + dt.timedelta(hours=len(hrs) + 1) <= t1:
        a = t0 + dt.timedelta(hours=len(hrs))
        h = [got.get(a), got.get(a + dt.timedelta(minutes=30))]
        if any(x is None for x in h):
            break
        hrs.append(0.5 * (h[0] + h[1]))
    return (la, lo, np.stack(hrs)) if hrs else None


def vs_observed(c, sl, la, lo, inprov, cm, seats):
    """Yesterday's Day 1 forecast (run 24 h earlier) against the IMERG Early estimate, over the hours observed so far."""
    yc = (dt.datetime.strptime(c, "%Y%m%d%H") - dt.timedelta(hours=24)).strftime("%Y%m%d%H")
    pm = DATA / "data" / yc / "meta.json"
    if not pm.exists():
        return []
    y = json.loads(pm.read_text()); yi = dt.datetime.strptime(yc, "%Y%m%d%H")
    h0, h1 = y["periods"][0]["h0"], y["periods"][0]["h1"]
    obs = imerg_hours(yi + dt.timedelta(hours=h0), yi + dt.timedelta(hours=h1))
    head = f"YESTERDAY'S FORECAST VS OBSERVED (yesterday's run {yc[:8]} {yc[8:]}Z, its day1):"
    if obs is None or len(obs[2]) < 12:
        return [head, "not enough observed hours yet (no comparison possible)"]
    gla, glo, hr = obs; n = len(hr)
    iy = np.abs(gla[:, None] - la[:, 0][None, :]).argmin(0); ix = np.abs(glo[:, None] - lo[0][None, :]).argmin(0)
    O = np.nan_to_num(hr.sum(0))[np.ix_(iy, ix)]                      # observed total on the WRF grid
    F = []
    for m in y["members"]:
        fs = files(yc, *m.split("-", 1))
        if len(fs) <= h0 + n:
            continue
        acc = []
        for f in (fs[h0], fs[h0 + n]):
            with Dataset(f) as nc:
                acc.append(sum(np.asarray(nc[v][0][sl], "f4") for v in ("RAINNC", "RAINC", "RAINSH") if v in nc.variables))
        F.append(np.clip(acc[1] - acc[0], 0, None))
    if len(F) < 5:
        return [head, "yesterday's model output is no longer available (no comparison possible)"]
    F = np.stack(F)
    loc = lambda h: (yi + dt.timedelta(hours=h + TZ_H)).strftime("%a %d %b %H:00")

    def verdict(o, f):
        lo_, md, hi = f.min(), np.median(f), f.max()
        v = ("FORECAST TOO DRY (observed above every member)" if o > hi and o - hi >= 3 else
             "FORECAST TOO WET (observed below every member)" if o < lo_ and lo_ - o >= 3 else
             "FORECAST ON THE WET SIDE (observed at the dry end of the members)" if o < np.percentile(f, 25) else
             "FORECAST ON THE DRY SIDE (observed at the wet end of the members)" if o > np.percentile(f, 75) else
             "WITHIN THE FORECAST RANGE")
        return f"{v}: observed {o:.1f}mm, forecast median {md:.1f}mm, members {lo_:.1f} to {hi:.1f}mm"

    out = [head, f"Window {loc(h0)} to {loc(h0 + n)} local ({n} h of the 24 h day1 observed so far; forecast totals use "
                 f"the same {n} h). Observed = IMERG Early satellite estimate at about 10 km, which smooths and often "
                 f"underestimates the heaviest local totals; area means are more reliable than single cantons."]
    out.append(f"Province mean: {verdict(O[inprov].mean(), F[:, inprov].mean(1))}")
    for rg, (_, cs) in REGIONS.items():
        msk = np.any([cm[x] for x in cs], axis=0)
        wc = max(cs, key=lambda x: O[cm[x]].mean())
        out.append(f"Region {rg} mean: {verdict(O[msk].mean(), F[:, msk].mean(1))}; wettest observed canton "
                   f"{seats[wc]['name']} {O[cm[wc]].mean():.1f}mm observed, forecast median {np.median(F[:, cm[wc]].mean(1)):.1f}mm")
    o25 = 100 * (O[inprov] >= 25).mean(); f25 = np.median(100 * (F[:, inprov] >= 25).mean(1))
    out.append(f"Area at 25mm or more: observed {round(o25)}% of the province, typical forecast member {round(f25)}%")
    return out


# ---------------------------------------------------------------- GEOGLOWS
def gumbel(amax):
    mu, sd = amax.mean(), amax.std(ddof=1)
    return [float(mu - np.sqrt(6) / np.pi * (0.5772 + np.log(np.log(t / (t - 1)))) * sd) for t in RP_T]


def river_static(prov, bas):
    """Reaches in the province AND the whole Guayas basin, clipped, with Gumbel return periods (cached).

    The basin reaches north and east well beyond the province (Los Ríos, Bolívar, Cotopaxi, Santo
    Domingo), and the floods that reach Guayaquil, Daule and Babahoyo come down from there, so the
    map shows every reach GEOGLOWS forecasts for the basin, not only the stretch inside Guayas.
    The cache is keyed on the reach file's mtime AND the area, so widening it rebuilds."""
    out = DATA / "data/static/rivers.json"
    src = GG_WEB / "reaches.geojson.gz"
    if out.exists() and out.stat().st_mtime > src.stat().st_mtime:
        cached = json.loads(gzip.decompress(out.read_bytes()))
        if cached.get("area") == "province+basin":
            return cached
    rs = json.loads(gzip.decompress(src.read_bytes()))
    # GADM stops at the shoreline (the Guayas outlet reach is in the estuary), and HydroBASINS'
    # outline is coarse at the divide, hence the small buffers.
    prov = prov.buffer(0.03).union(bas.buffer(0.01))
    pp = prep(prov)
    keep = []
    for f in rs["features"]:
        g = shape(f["geometry"])
        if pp.intersects(g):
            c = g.intersection(prov)
            if not c.is_empty and c.length > 0:
                keep.append((f["properties"], c.simplify(0.0008)))
    feats = []
    for p, g in keep:
        rid = str(p["id"]); rp = None; pall = None
        fa = GG_WEB / "archive" / f"{rid}.json.gz"
        if fa.exists():
            r = json.loads(gzip.decompress(fa.read_bytes()))
            s = pd.Series(np.array([np.nan if v is None else v for v in r["q"]], "f8"),
                          index=pd.date_range(r["start"], periods=len(r["q"]), freq="D"))
            if s.notna().sum() > 3650:
                pall = [round(float(x), 3) for x in np.percentile(s.dropna(), PCTL)]   # every day, all seasons
            s = s[s.index.year < s.index.max().year].dropna()
            amax = s.groupby(s.index.year).max()
            if len(amax) >= 20:
                rp = gumbel(amax.to_numpy())
        feats.append({"type": "Feature", "geometry": mapping(g),
                      "properties": {"id": int(rid), "ord": p.get("ord", 1), "km2": p.get("km2"), "pall": pall,
                                     "lon": round(g.interpolate(0.5, normalized=True).x, 3) if g.geom_type == "LineString" else round(g.representative_point().x, 3),
                                     "lat": round(g.interpolate(0.5, normalized=True).y, 3) if g.geom_type == "LineString" else round(g.representative_point().y, 3),
                                     "rp": [round(x, 2) for x in rp] if rp else None}})
    log(f"rivers: {len(feats)} reaches in the province and the Guayas basin")
    return {"type": "FeatureCollection", "area": "province+basin", "features": feats}


GG_FC = Path("/data/accp/a/snesbitt/gauge-ec/geoglows/forecasts/guayas")   # ingest archive, one parquet per 00Z run


class _Cyc:
    def __init__(self, name, path): self.name, self.path = name, path


def gg_cycle(init):
    """Newest archived GEOGLOWS run that started at or before the WRF run."""
    t0 = dt.datetime(init.year, init.month, init.day, init.hour)
    best = None
    for f in GG_FC.glob("init=*.parquet"):
        nm = f.stem.split("=")[1]
        if dt.datetime.strptime(nm, "%Y%m%d%H") <= t0 and (best is None or nm > best.name):
            best = _Cyc(nm, f)
    return best


def rivers_cycle(rivers, init):
    """Per reach: ensemble p10/p50/p90 + det on the WRF window, and per-period flow/percentile/RP."""
    t0 = pd.Timestamp(init)
    cyc = gg_cycle(init)
    if cyc is None:
        return None
    ids = [f["properties"]["id"] for f in rivers["features"]]
    df = pd.read_parquet(cyc.path, filters=[("river_id", "in", ids)])
    df = df[(df.time >= t0 - pd.Timedelta(hours=3)) & (df.time <= t0 + pd.Timedelta(hours=NH + 3))]
    ens = df[df.ensemble < 52].pivot_table(index=["river_id", "ensemble"], columns="time", values="Q")
    det = df[df.ensemble == 52].pivot_table(index="river_id", columns="time", values="Q")
    tq = pd.date_range(t0, t0 + pd.Timedelta(hours=NH), freq="3h")
    out = {"cycle": cyc.name, "t0": t0.strftime("%Y-%m-%dT%H:%MZ"), "step_h": 3, "reaches": {}}
    rids = set(ens.index.get_level_values(0))
    for f in rivers["features"]:
        rid = f["properties"]["id"]
        if rid not in rids:
            continue
        e = ens.loc[rid].dropna(axis=1, how="all")
        te = e.columns
        if len(te) < 2 or te[-1] < tq[-1] or te[0] > tq[0]:
            continue
        E = np.array([np.interp(tq.asi8, te.asi8, m) for m in e.to_numpy()])
        if rid in det.index:
            dd = det.loc[rid].dropna()
            D = np.interp(tq.asi8, dd.index.asi8, dd.to_numpy()) if len(dd) > 1 else np.full(len(tq), np.nan)
        else:
            D = np.full(len(tq), np.nan)
        p10, p50, p90 = q(E, 10), q(E, 50), q(E, 90)
        rp = f["properties"]["rp"]
        per = []
        for h0, h1 in PERIODS:
            w = min(24, h1 - h0)
            days = [p50[(tq >= t0 + pd.Timedelta(hours=a)) & (tq <= t0 + pd.Timedelta(hours=a + w))].mean()
                    for a in range(h0, h1, w) if ((tq >= t0 + pd.Timedelta(hours=a)) & (tq <= t0 + pd.Timedelta(hours=a + w))).any()]
            if not days:
                per.append([None, None, None]); continue
            k = int(np.argmax(days)); v = float(days[k])
            pall = f["properties"].get("pall")
            pc = float(np.interp(v, pall, PCTL, left=0, right=100)) if pall else None
            rpc = sum(v >= x for x in rp) if rp else None
            per.append([round(v, 2), None if pc is None else round(pc, 1), rpc])
        out["reaches"][str(rid)] = {"per": per, "p10": np.round(p10, 2).tolist(), "p50": np.round(p50, 2).tolist(),
                                    "p90": np.round(p90, 2).tolist(),
                                    "det": [None if not np.isfinite(x) else round(float(x), 2) for x in D]}
    log(f"rivers: GEOGLOWS {cyc.name}, {len(out['reaches'])} reaches with a forecast")
    return out


# ---------------------------------------------------------------- briefing
def env():
    """LUMEN_URL (OpenAI-compatible base, e.g. https://.../v1), LUMEN_KEY, LUMEN_MODEL; plus ANTHROPIC_API_KEY
    from CLAUDE_SECRET when that file exists (the fallback)."""
    e = {}
    for f in (SECRET, CLAUDE_SECRET):
      if not os.path.exists(f): continue
      for line in open(f):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1); e[k.strip()] = v.strip().strip('"')
    return e


def ask(cfg, system, user, timeout=420, tries=2):
    """Lumen first; if it fails (5xx, timeout, connection) and an Anthropic key is on file, Claude.  Once Lumen has
    failed in a build, the rest of that build (the translation) goes straight to Claude."""
    if cfg.get("_claude"):
        return _claude(cfg, system, user)
    for i in range(tries):
        try:
            return _ask(cfg, system, user, timeout)
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise
            if i < tries - 1:
                log(f"Lumen failed ({e}); retrying in 30 s"); time.sleep(30); continue
            if not cfg.get("ANTHROPIC_API_KEY"):
                raise
            log(f"Lumen failed ({e}); falling back to {CLAUDE_MODEL}")
            cfg["_claude"] = True
            return _claude(cfg, system, user)


def _claude(cfg, system, user):
    import anthropic
    client = anthropic.Anthropic(api_key=cfg["ANTHROPIC_API_KEY"], timeout=600, max_retries=2)
    kw = {"system": system} if system else {}
    r = client.beta.messages.create(model=CLAUDE_MODEL, max_tokens=16000, output_config={"effort": "high"},
                                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                    messages=[{"role": "user", "content": user}], **kw)
    if r.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined ({getattr(r.stop_details, 'category', None)})")
    if r.stop_reason == "max_tokens":
        raise RuntimeError("Claude hit max_tokens")
    log(f"  {r.model}: {r.usage.input_tokens} in / {r.usage.output_tokens} out tokens")
    return clean("".join(b.text for b in r.content if b.type == "text"))


def _ask(cfg, system, user, timeout=420):
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
    body = {"model": cfg["LUMEN_MODEL"], "messages": msgs, "temperature": 0.1, "stream": False}
    req = urllib.request.Request(cfg["LUMEN_URL"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + cfg["LUMEN_KEY"]})
    msg = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    return clean(msg["choices"][0]["message"]["content"] or "")


def clean(t):
    t = re.sub(r"<think>.*?</think>", "", t, flags=re.S)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"^\s*#+\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*\u2022]\s+", "- ", t, flags=re.M)        # bullets kept, normalized to "- "
    t = re.sub(r"^\s*\|.*$", "", t, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", t.replace("\u2011", "-")).strip()


NUM = re.compile(r"\d+(?:\.\d+)?")


def check(text, table, spanish=False):
    allowed = set()
    for m in NUM.finditer(table):
        v = float(m.group()); allowed |= {m.group(), str(int(round(v))), f"{v:.1f}"}
    allowed |= {"1", "2", "3", "4", "5", "7", "10", "24", "25", "50", "72", "100", "2026"}
    bad = sorted({n for n in NUM.findall(text) if n not in allowed})
    probs = []
    if len(text) < 200: probs.append(f"too short ({len(text)})")
    if bad: probs.append(f"untraceable numbers {bad[:6]}")
    if spanish and sum(len(re.findall(rf"\b{w}\b", text.lower())) for w in ("la", "los", "de", "que", "en", "del")) < 8:
        probs.append("not Spanish")
    return probs


SYS = ("You write very short forecast briefings for emergency managers of the Prefectura del Guayas, Ecuador. "
       "Rules: use ONLY numbers that appear verbatim in the data and NEVER compute a new number. "
       "'median' and 'p90' are the 50th and 90th percentiles across the ensemble members of canton-mean rain; "
       "'chance' is the share of the ensemble members, i.e. a likelihood. "
       "Describe the province by region (north, center, west, east (Andean foothills), southwest, south), "
       "naming at most one or two cantons per region and only where it matters. "
       "River lines come from the WRF-RRI Hydro model driven by this ensemble (each reach compared with its own past "
       "30 days) or, only when WRF-RRI Hydro is missing, from GEOGLOWS, a global model biased high in this basin (describe it by return "
       "period and percentile of all days in the record). Never give river flow in cubic meters per second. "
       "Spell canton names exactly as given. Format: the section heading asked for, on its own line, "
       "followed by short bullet lines starting with '- '. No other markdown, no tables, no bold. No disclaimer.")


def briefing(init, nm, table, must=(), lag=None):
    cfg = env()
    loc = lambda h: (init + dt.timedelta(hours=h + TZ_H)).strftime("%a %d %b %H:%M")
    head = (f"WRF/MPAS 3 km ensemble ({nm} members) initialized {init:%Y-%m-%d %H}Z. Local time is UTC-5. "
            + ", ".join(f"Day {k + 1} = {loc(a)} to {loc(b)} local ({b - a} h)" for k, (a, b) in enumerate(PERIODS[:3]))
            + (". Day 3 is shorter than 24 h because the forecast ends; say so if you mention Day 3 totals."
               if PERIODS[2][1] - PERIODS[2][0] < 24 else "."))
    if lag:   # (lag cycle, UTC time its run finished)
        lc, t = lag
        head += (f" This is an updated forecast: the ensemble now includes an 11th, time-lagged member, the GFS-driven WRF run "
                 f"initialized at {lc[8:10]}Z, which finished at {t:%H:%M} UTC ({t + dt.timedelta(hours=TZ_H):%H:%M} Ecuador time). "
                 "Begin the first bullet with one short sentence saying the forecast was updated with this time-lagged WRF run, "
                 "giving its finish time in Ecuador time.")
    # One model call per section, each given only its own data (2026-11-18: Lumen started cutting off single
    # requests at ~370 s, and the one-call briefing reasoned for longer than that).
    # Section 2 is two calls (2a timing, 2b heavy-rain extent) whose bullets are merged: as one call it ran into the
    # Lumen cutoff on 3 of 4 first attempts (2026-11-18).
    blocks = {1: [], "2a": [], "2b": [], 3: [], 4: []}; cur = None
    for ln in table.splitlines():
        if not ln.strip(): continue
        if ln.startswith(("PROVINCE of", "GUAYAS RIVER BASIN")): cur = 1
        elif ln.startswith("Heavy rain extent"): cur = "2b"
        elif ln.startswith("HOURLY RAIN TYPE"): cur = "2a"
        elif ln.startswith(("TOP CANTONS", "REGIONS (", "Region ")): cur = 3
        elif ln.startswith("GLOBAL ENSEMBLES"): cur = 4
        elif not ln[0].isspace(): cur = None           # the full canton list and anything else: not sent
        if cur: blocks[cur].append(ln)
    base = head.split(" This is an updated forecast")[0]
    HEADS = {1: "1) Overall rain, next 3 days", 2: "2) Coverage and timing", 3: "3) Where rain is heaviest", 4: "4) 7-day trend"}
    TASK = {
        1: "Rain over the Guayas River basin and over the province of Guayas on Day 1, Day 2 and Day 3, from the BASIN "
           "and PROVINCE lines (median and p90); say which day is wettest.",
        "2a": "From the HOURLY RAIN TYPE lines, give each day's sequence in local time using only these types: widespread "
              "heavy rain, scattered heavy rain, widespread light rain, scattered light rain, little or no rain; say how "
              "well the members agree (agreement % and the member counts).",
        "2b": "From the Heavy rain extent lines, say which regions the heavy rain covers on each day and how widespread "
              "it is.",
        3: "The cantons with the highest median and the highest p90 (TOP CANTONS), and where 50 mm or 100 mm is a real "
           "possibility (chance of 30% or more). Name a region as dry only where the data marks it DRY. Every region "
           "marked MUST MENTION must be named.",
        4: "From the GLOBAL ENSEMBLES 7-DAY lines, whether the coming week turns wetter or drier, which days look "
           "wettest, and whether the models agree. Beyond day 5 describe a trend, not an amount."}
    CALLS = (1, "2a", "2b", 3, 4)
    HD = lambda k: HEADS[2] if k in ("2a", "2b") else HEADS[k]
    data = {k: (head if k == 1 else base) + "\n\n" + "\n".join(blocks[k]) for k in CALLS}
    prompt = lambda k: (f"{data[k]}\n\nWrite ONE section of a four-section briefing: the heading line '{HD(k)}' "
                        + ("followed by 1 to 2 bullet lines starting with '- '. At most 40 words. " if k in ("2a", "2b")
                           else "followed by 1 to 3 bullet lines starting with '- '. At most 60 words. ")
                        + f"{TASK[k]} Do not discuss past forecasts, verification or observed rain.\n")
    if os.environ.get("TABLERO_DUMP_PROMPT"):         # debugging: the exact prompts sent
        Path(os.environ["TABLERO_DUMP_PROMPT"]).write_text(SYS + "".join(f"\n\n===== section {k}\n\n" + prompt(k) for k in CALLS))
        if os.environ.get("TABLERO_DUMP_ONLY"):
            raise RuntimeError("prompt dumped, model call skipped (TABLERO_DUMP_ONLY)")
    log("summary: prompts " + " / ".join(str(len(SYS) + len(prompt(k))) for k in CALLS) + " chars")
    ords = lambda t: re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: m[1] + ("th" if 10 <= int(m[1]) % 100 <= 20 else
                            {1: "st", 2: "nd", 3: "rd"}.get(int(m[1]) % 10, "th")), t)       # "72th" -> "72nd"

    words = {"north": "north", "center": "cent", "west": "west", "east (Andean foothills)": "east",
             "southwest": "southwest", "south": "south"}

    def missing(text):
        low = text.lower(); out = []
        for rg, k, cs in must:
            w = words[rg]
            hit = (re.search(rf"\b{w}", low) and not (rg == "south" and not re.search(r"\bsouth(?!west)", low))
                   and not (rg == "west" and not re.search(r"(?<!south)west", low))) or any(c.lower() in low for c in cs)
            if not hit: out.append(f"{rg} day{k + 1}")
        return out

    def section(k):
        usr = prompt(k)
        for attempt in range(2):
            t0 = time.time()
            out = ords(ask(cfg, SYS, usr))
            bul = [ln for ln in out.splitlines() if ln.startswith("- ")]
            txt = HD(k) + "\n" + "\n".join(bul)
            probs = ([] if bul else ["no bullet lines"]) + check(txt, data[k])
            if k in ("2a", "2b") and len(txt) >= 100:          # half-sections are legitimately under 200 chars
                probs = [p for p in probs if not p.startswith("too short")]
            if k == 3:
                probs += [f"left out MUST MENTION {m}" for m in missing(txt)]
            log(f"  section {k}: {time.time() - t0:.0f} s" + (f", problems: {'; '.join(probs)}" if probs else ""))
            if not probs: return txt
            usr = prompt(k) + f"\nYour previous draft had these problems: {'; '.join(probs)}. Fix them.\n"
        raise RuntimeError(f"section {k} failed validation: " + "; ".join(probs))

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(len(CALLS)) as ex:
        got = dict(zip(CALLS, ex.map(section, CALLS)))
    got[2] = got.pop("2a") + "\n" + got.pop("2b").split("\n", 1)[1]      # one heading, timing then extent bullets
    en = "\n".join(got[k] for k in HEADS)
    table = head + "\n" + table
    es = ask(cfg, "", "TAREA: traducir. No respondas nada mas que la traduccion.\n"
             "Escribe en espanol latinoamericano. Conserva el formato exacto: cada titulo numerado en su propia linea y "
             "cada vineta en su propia linea empezando con '- '. Sin otro markdown, sin tablas, sin negritas.\n"
             "Conserva cada numero, unidad y nombre de canton exactamente igual.\n\nTEXTO A TRADUCIR:\n" + en)
    bad = check(es, table, spanish=True)
    if sorted(NUM.findall(en)) != sorted(NUM.findall(es)):
        bad.append("Spanish and English carry different numbers")
    if bad:
        raise RuntimeError("Spanish briefing failed validation: " + "; ".join(bad))
    def split(t):        # one string per section: "heading\n- bullet\n- bullet"
        secs = []
        for ln in (x.strip() for x in t.splitlines()):
            if not ln:
                continue
            if ln.startswith("- ") and secs:
                secs[-1] += "\n" + ln
            else:
                secs.append(ln)
        return secs
    en_s, es_s = split(en), split(es)
    if len(en_s) != 4 or len(es_s) != 4 or any("\n- " not in x for x in en_s + es_s):
        raise RuntimeError(f"briefing layout: expected 4 sections with bullets, got {len(en_s)} / {len(es_s)}")
    return {"en": en_s, "es": es_s, "format": "sections"}


# ---------------------------------------------------------------- RRI (Modelo hidrológico WRF)
RRI_OUT = Path("/data/elnino-ec/a/snesbitt/tablero_guayas/rri")


def rri_cycle(c):
    """Build (or reuse) the tablero RRI rivers file for WRF cycle c and return it; None when RRI is unavailable.
    Never fatal: the briefing then falls back to the GEOGLOWS lines."""
    try:
        os.environ.setdefault("TABLERO_RRI_OUT", str(RRI_OUT))
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import rri_rivers
        rri_rivers.build(c)
        p = Path(os.environ["TABLERO_RRI_OUT"]) / f"{c}.json"
        if not p.exists():
            return None
        b = p.read_bytes()
        d = json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        return d if d.get("reaches") else None
    except Exception as e:
        log(f"rri rivers for the briefing failed: {type(e).__name__}: {e}")
        return None


def rri_lines(d):
    """Table lines for the briefing from the RRI rivers file: per day, how many reaches go above their 30-day p90 / max."""
    R = d["reaches"]; L = []
    run = d["rri_cycle"]; fb = d.get("fallback")
    src = (f"WRF-RRI Hydro run {run[6:8]}/{run[4:6]} {run[8:]}Z" + (", the newest complete run" if fb else "")
           + f", {d['n']} of {d['expected']} members")
    for k in range(3):
        v = [r["per"][k] for r in R if r["per"][k][0] is not None]
        if not v:
            L.append(f"Rivers day{k + 1}: beyond the end of the WRF-RRI Hydro forecast; say nothing about rivers for this day")
            continue
        tid = sum(1 for x in v if x[1] == 2); cmp_ = len(v) - tid
        L.append(f"Rivers day{k + 1} (WRF-RRI Hydro model, {src}): {cmp_} river reaches compared with their own past 30 days; "
                 f"{sum(1 for x in v if x[1] == 1)} above their highest flow of the past 30 days; "
                 f"{sum(1 for x in v if x[1] == 3)} more above their usual high (30-day 90th percentile); "
                 f"{tid} tidal estuary reaches not compared")
        src = "same run"
    cap = next((p for p in d.get("points", []) if p["id"] == "LaCapilla"), None)
    rp = (cap or {}).get("rp")
    if cap and rp and rp.get("T_med") is not None:
        T = rp["T_med"]
        L.append("Daule River at La Capilla: " + ("the most likely forecast peak stays below the 2-year flood of the gauge record"
                                                   if T < 2 else f"the most likely forecast peak reaches about the {T:g}-year flood of the gauge record")
                 + f" ({rp['years']} years of record)")
    return L


# ---------------------------------------------------------------- WRF-Hydro rivers for the briefing (opt-in)
# TEST site since 2026-11-28 (Steve approved): the river lines come from WRF-Hydro (wrfhydro/ops/products.py cycle JSON) when
# TABLERO_RIVERS=wrfh; RRI stays the fallback when that file is missing.  Unset / "rri" (production default): unchanged.
WRFH_STORE = Path(os.environ.get("TABLERO_WRFH_STORE", "/data/elnino-ec/a/snesbitt/tablero_guayas_test/wrfh"))


def rivers_source():
    return os.environ.get("TABLERO_RIVERS", "rri").strip().lower()


def wrfh_cycle(c):
    """The WRF-Hydro product JSON for WRF cycle c, or None (missing, unreadable or without reaches)."""
    try:
        b = (WRFH_STORE / f"{c}.json").read_bytes()
        d = json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        return d if d.get("reaches") and d.get("n") else None
    except Exception:
        return None


def wrfh_lines(d):
    """Table lines for the briefing from the WRF-Hydro cycle JSON, in the rri_lines() format: per day, how many reaches go
    above their 30-day p90 / max.  Tidal reaches (RRI's "Tramo con marea" class mapped onto WRF-Hydro, `tidal` / status 2,
    since 2026-11-28; older files: `est`) and reaches without a 30-day reference (status -1, e.g. the reservoir) are not
    counted."""
    R = d["reaches"]; L = []
    c = d["cycle"]
    src = f"WRF-Hydro run {c[6:8]}/{c[4:6]} {c[8:]}Z, {d['n']} of {d['expected']} members"
    for k in range(3):
        v = [(r["per"][k], int(r.get("tidal", r.get("est", 0)) or r["per"][k][1] == 2)) for r in R
             if len(r["per"]) > k and r["per"][k][0] is not None]
        if not v:
            L.append(f"Rivers day{k + 1}: beyond the end of the WRF-Hydro forecast; say nothing about rivers for this day")
            continue
        est = sum(1 for x, e in v if e)
        cmp_ = [x for x, e in v if not e and x[1] in (0, 1, 3)]
        L.append(f"Rivers day{k + 1} (WRF-Hydro model, {src}): {len(cmp_)} river reaches compared with their own past 30 days; "
                 f"{sum(1 for x in cmp_ if x[1] == 1)} above their highest flow of the past 30 days; "
                 f"{sum(1 for x in cmp_ if x[1] == 3)} more above their usual high (30-day 90th percentile); "
                 f"{est} tidal estuary reaches not compared (WRF-Hydro has no tide; the tidal reaches are as in WRF-RRI Hydro)")
        src = "same run"
    cap = next((p for p in d.get("points", []) if p["id"] == "LaCapilla"), None)
    rp = (cap or {}).get("rp")
    if cap and rp and rp.get("T_med") is not None:
        T = rp["T_med"]
        L.append("Daule River at La Capilla: " + ("the most likely forecast peak stays below the 2-year flood of the gauge record"
                                                   if T < 2 else f"the most likely forecast peak reaches about the {T:g}-year flood of the gauge record")
                 + f" ({rp['years']} years of record)")
    return L


RIVER_PREFIXES = ("Rivers day", "Guayas River at Guayaquil", "Daule River at La Capilla")


def wrfh_table(c, table):
    """table with its river lines replaced by WRF-Hydro's when TABLERO_RIVERS=wrfh and the WRF-Hydro cycle exists, else None."""
    if rivers_source() != "wrfh":
        return None
    d = wrfh_cycle(c)
    if not d:
        log(f"rivers in the briefing: TABLERO_RIVERS=wrfh but no WRF-Hydro file for {c}; RRI kept")
        return None
    tl = [ln for ln in table.splitlines() if not ln.startswith(RIVER_PREFIXES)]
    return "\n".join(tl + wrfh_lines(d))


def text_summary(meta, rv, rivers, s10=None, seats=None):
    """Plain-text digest of everything on the page, for other agents."""
    L = []; P = meta["periods"]
    hh = lambda p: p["start_local"][11:16] + "-" + p["end_local"][11:16]
    lab = ([f"Day {k + 1}" + ("" if p["hours"] == 24 else f" ({p['hours']} h, forecast ends)") for k, p in enumerate(P[:3])]
           + [f"{P[3]['hours']} h total"]
           + [f"12 h period {p['start_local'][:10]} {hh(p)} local" + ("" if p["hours"] == 12 else f" ({p['hours']} h)") for p in P[4:]])
    L += ["GUAYAS DASHBOARD / TABLERO DE GUAYAS - plain-text summary",
          "URL: https://elnino-ec.climas.illinois.edu/tablero-guayas/",
          "Unofficial forecast of the Department of Climate, Meteorology & Atmospheric Sciences, University of Illinois.",
          "Legal notice: https://elnino-ec.climas.illinois.edu/tablero-guayas/aviso-legal.html",
          "Always check official warnings and alerts from INAMHI (https://www.inamhi.gob.ec/).", "",
          f"Copyright (c) {dt.datetime.utcnow().year} Board of Trustees of the University of Illinois.",
          "License: Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0),",
          "https://creativecommons.org/licenses/by-nc/4.0/ . You may share and adapt this material for non-commercial",
          "purposes, with attribution. Legal notice and full terms: https://elnino-ec.climas.illinois.edu/tablero-guayas/aviso-legal.html#license",
          "Cite: Guayas Dashboard / Tablero de Guayas, Department of Climate, Meteorology & Atmospheric Sciences,",
          "University of Illinois Urbana-Champaign, https://elnino-ec.climas.illinois.edu/tablero-guayas/",
          "Third-party data, under their own terms: WRF and MPAS driven by NCEP GFS and AIGFS (NOAA, public domain), ECMWF IFS and",
          "AIFS (ECMWF Open Data, CC BY 4.0) and DWD ICON (ICON (c) Deutscher Wetterdienst, CC BY 4.0); global ensembles IFS ENS,",
          "AIFS ENS (ECMWF, CC BY 4.0), GEFS, AIGEFS (NOAA, public domain), ICON-EPS ((c) Deutscher Wetterdienst, CC BY 4.0);",
          "rivers from GEOGLOWS (ECMWF and Brigham Young University); boundaries from GADM.", "",
          f"Forecast cycle: {meta['cycle']} (initialized {meta['init']}); generated {meta['generated']}",
          f"Model: WRF/MPAS 3 km ensemble, {len(meta['members'])} members ({', '.join(meta['members'])})",
          "Times are Ecuador local time (UTC-5). Accumulation days start at 17:00 local (12Z run) or 05:00 local (00Z run):"]
    for k, p in enumerate(P):
        L.append(f"  {lab[k]}: {p['start_local'].replace('T', ' ')} to {p['end_local'].replace('T', ' ')} local")
    L += ["", "== FORECAST SUMMARY (automatic, written by an LLM from the numbers below and checked against them) =="]
    s = meta.get("summary")
    if s:
        L += ["[English]"] + s["en"] + ["", "[Español]"] + s["es"]
    else:
        L.append("Not available for this cycle.")
    L += ["", "== CANTON RAINFALL ==",
          "Canton-mean rain in mm. median = 50th percentile across ensemble members, p90 = 90th percentile.",
          f"P>=25/50/100 = percent of members whose canton-mean rain reaches 25, 50, 100 mm "
          f"({len(meta['members'])} members: steps of {'' if 100 % len(meta['members']) == 0 else '~'}{100 / len(meta['members']):.0f}%).",
          "Each table is sorted by that period's p90. Alert colors on the page: >=25 mm yellow, >=50 mm orange, >=100 mm red.", ""]
    for k in range(len(P)):
        L.append(f"-- {lab[k]} ({P[k]['start_local'].replace('T', ' ')} to {P[k]['end_local'].replace('T', ' ')}) --")
        L.append(f"{'canton':28s}{'median':>8s}{'p90':>8s}{'P>=25':>7s}{'P>=50':>7s}{'P>=100':>7s}")
        for r in sorted(meta["cantons"], key=lambda r: -r["per"][k][1]):
            a = r["per"][k]
            L.append(f"{r['name']:28s}{a[0]:8.1f}{a[1]:8.1f}{a[2]:6d}%{a[3]:6d}%{a[4]:6d}%")
        L.append("")
    L += ["== RIVERS (GEOGLOWS v2) =="]
    if not rv:
        L.append("No GEOGLOWS forecast available for this cycle.")
    else:
        rp = {f["properties"]["id"]: f["properties"] for f in rivers["features"]}
        L += [f"GEOGLOWS forecast run {rv['cycle']} (IFS ENS-driven, 51 members), window {rv['t0']} + 72 h.",
              "GEOGLOWS is strongly biased high in the Guayas basin; use percentiles and return periods, not m3/s.",
              "Percentile = forecast daily-mean flow (ensemble median) against every day of the reach's own daily record,",
              "all seasons, 1940-present. Return period = Gumbel fit to the reach's annual daily-mean maxima.",
              "Only reaches inside the Guayas basin are modeled; coastal and southern rivers of the province are not covered.", ""]
        R = rv["reaches"]
        rpname = lambda c: "n/a" if c is None else "<2 yr" if c == 0 else f">={RP_T[c - 1]} yr"
        for k in range(3):
            v = [x["per"][k] for x in R.values()]
            L.append(f"{lab[k]}: {len(v)} reaches; above 2-yr return period: {sum(1 for x in v if x[2])}; "
                     f"above 10-yr: {sum(1 for x in v if (x[2] or 0) >= 3)}; above all-days 90th pct: {sum(1 for x in v if (x[1] or 0) >= 90)}")
        out = R.get("670063921")
        if out:
            L.append("Guayas River at Guayaquil (basin outlet, reach 670063921, 33,563 km2): " + "; ".join(
                f"{lab[k]} P{out['per'][k][1]} {rpname(out['per'][k][2])}" for k in range(3)))
        L += ["", "Main-stem reaches (drainage area >= 500 km2), largest first; pct = percentile of the daily-mean ensemble median among all days 1940-present:",
              f"{'reach':>11s}{'km2':>8s}{'lon':>9s}{'lat':>8s}  {'D1 pct':>7s}{'D2 pct':>7s}{'D3 pct':>7s}  return period (72 h)"]
        big = sorted([(rid, x) for rid, x in R.items() if (rp[int(rid)].get("km2") or 0) >= 500],
                     key=lambda t: -(rp[int(t[0])].get("km2") or 0))
        for rid, x in big:
            pr = rp[int(rid)]
            pc = [x["per"][k][1] for k in range(3)]
            L.append(f"{rid:>11s}{pr['km2']:8.0f}{pr.get('lon', 0):9.3f}{pr.get('lat', 0):8.3f}  "
                     + "".join(f"{('-' if q is None else round(q)):>7}" for q in pc) + f"  {rpname(x['per'][3][2])}")
    L += ["", "== WIND ==",
          "Map shows the ensemble median of the period's maximum 10 m wind (WRF WSPD10MAX: peak 10 m speed at any model",
          "time step in the hour; not a measured gust). Point series (p10/p50/p90) are available on the page.", "",
          *ensemble_text(s10, seats),
          "== MACHINE-READABLE DATA ==",
          f"https://elnino-ec.climas.illinois.edu/tablero-guayas/data/{meta['cycle']}/meta.json  (canton table, periods, summary)",
          f"https://elnino-ec.climas.illinois.edu/tablero-guayas/data/{meta['cycle']}/rivers.json  (gzip; per-reach hydrographs)",
          "https://elnino-ec.climas.illinois.edu/tablero-guayas/data/latest.json  (newest cycle id)"]
    return "\n".join(L) + "\n"


ENSVIEW = Path("/data/elnino-ec/a/web/ens-view")      # the ensemble viewer's PUBLISHED tree


def ensemble_text(s10, seats):
    """The 10-day section and its city popup as plain text: global ensembles (grand and per model) and
    the UIUC WRF ensemble at the 25 canton seats, on 12-12 UTC (07-07 Ecuador) days."""
    L = []
    pct = lambda a, q: float(np.percentile(a, q))
    fmt = lambda v: "-" if v is None else f"{v:.0f}"
    names = {k: (v["seat"] if v["seat"] == v["name"] else f"{v['seat']} ({v['name']})") for k, v in (seats or {}).items()}
    NW = max([len(x) for x in names.values()] + [16]) + 2     # name column fits the longest "seat (canton)"

    def lab(iso):                       # a 07-07 day is named for the local date it mostly covers
        t = dt.datetime.strptime(iso, "%Y-%m-%dT%H:%MZ") + dt.timedelta(hours=TZ_H + 12)
        return t.strftime("%a %d %b")

    # UIUC WRF ensemble at the seats
    if s10 and s10.get("days"):
        L += ["== UIUC WRF/MPAS ENSEMBLE AT THE CANTON SEATS (07:00-07:00 Ecuador days) ==",
              f"Daily rain (mm) at each seat's nearest 3 km cell (spot value), across the {len(s10['members'])} ensemble members (WRF and MPAS): p10 / median / p90.",
              "These are point values for the town, unlike the canton means above. The 10-day chart on the page instead",
              "averages WRF over the global ensembles' ~28 km cell, so the two sources are compared on the same area.", "",
              f"{'seat':{NW}s}" + "".join(f"{lab(d['start']):>20s}" for d in s10["days"])]
        for k, rows in s10.get("spot", s10["seats"]).items():
            L.append(f"{names.get(k, k):{NW}s}" + "".join(f"{f'{pct(r, 10):.0f} / {pct(r, 50):.0f} / {pct(r, 90):.0f}':>20s}" for r in rows))
        L.append("")

    # global ensembles, from the newest 00/12Z cycle the ensemble viewer published
    try:
        man = json.loads((ENSVIEW / "manifest.json").read_text())
        c = next(x for x in man["cycles"] if x["cycle"][8:10] in ("00", "12") and x.get("cities_summary"))
        doc = json.loads((ENSVIEW / "data" / c["cycle"] / "streams" / c["cities_summary"]).read_text())
    except Exception as e:
        return L + ["== GLOBAL ENSEMBLES, NEXT 10 DAYS ==", f"Not available ({e}).", ""]
    now = dt.datetime.utcnow()
    keep = [i for i, d in enumerate(doc["days"]) if dt.datetime.strptime(d["end"], "%Y-%m-%dT%H:%MZ") > now][:10]
    base = f"https://elnino-ec.climas.illinois.edu/ens-view/data/{c['cycle']}/streams/"
    L += ["== GLOBAL ENSEMBLES, NEXT 10 DAYS (07:00-07:00 Ecuador days) ==",
          f"Ensemble viewer cycle {c['cycle']}: IFS ENS and AIFS ENS (ECMWF), GEFS and AIGEFS (NOAA), ICON-EPS (DWD).",
          "Daily rain (mm) in the ~28 km cell containing each canton seat (not a station): median / p90 across members.",
          "Grand ensemble = all models pooled; members per day are listed because ICON-EPS ends at day 7 and GEFS at day 10.",
          "Past day 5 read these as a trend (wetter or drier), not an exact amount. For days 1-3 the WRF/MPAS ensemble is the better guide.",
          "Credits: ECMWF Open Data, CC BY 4.0; ICON-EPS (c) Deutscher Wetterdienst, CC BY 4.0; NOAA Open Data, public domain.", ""]
    order = ["grand", "ifs_ens", "aifs_ens", "gefs_p25", "aigefs_ens", "icon_eps"]
    for k in [x for x in order if x in doc["models"]]:
        m = doc["models"][k]
        L.append(f"-- {m['label']} ({m['members']} members) --")
        L.append(f"{'seat':{NW}s}" + "".join(f"{lab(doc['days'][i]['start']):>13s}" for i in keep))
        L.append(f"{'members that day':{NW}s}" + "".join(f"{m['n'][i]:>13d}" for i in keep))
        for j, pl in enumerate(doc["places"]):
            L.append(f"{names.get(pl['id'], pl['seat']):{NW}s}" + "".join(
                f"{fmt(m['p50'][j][i]) + ' / ' + fmt(m['p90'][j][i]):>13s}" for i in keep))
        L.append("")
    L += [f"Per-member files for this cycle: {base}guayas_cities.json (summary) and {base}guayas_cities_<model>.csv", ""]
    return L


# ---------------------------------------------------------------- WRF-GFS loop
LOOP_BOX = (-82.5, -77.5, -4.5, 0.5)
RAIN_LV = [1, 2.5, 5, 10, 15, 20, 25, 50, 100]
RAIN_C = ["#e3f0fb", "#c6dff5", "#9ec9ec", "#6fabdf", "#4a8fd1", "#2f74bf", "#f5d327", "#f08a1c", "#d7261e"]


def wrf_loop(c, od, lagged=False):
    """Hourly PNG frames of simulated IR (OLR brightness temperature) with hourly rain, deterministic WRF-GFS.
    With lagged, from the 6 h later GFS-ARG control (the time-lagged member), the freshest run available."""
    from PIL import Image
    sys.path.insert(0, "/data/keeling/a/snesbitt/python/goes-view")
    from goesview import config as gvc
    src = lag_cycle(c) if lagged else c
    fs = files(src, "gfs", "arg")[:NH + 1]
    if len(fs) < NH + 1:
        return None
    with Dataset(fs[0]) as nc:
        la = np.asarray(nc["XLAT"][0]); lo = np.asarray(nc["XLONG"][0])
    x0, x1, y0, y1 = LOOP_BOX
    m = (lo >= x0) & (lo <= x1) & (la >= y0) & (la <= y1)
    iy, ix = np.where(m)
    sl = (slice(iy.min(), iy.max() + 1), slice(ix.min(), ix.max() + 1))
    la, lo = la[sl], lo[sl]
    ny, nx = la.shape
    ramp = np.array(gvc.ir_ramp(255), np.uint8)
    rc = np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in RAIN_C], np.uint8)
    wd = od / "wrf"; wd.mkdir(parents=True, exist_ok=True)
    prev, times = None, []
    for k, f in enumerate(fs):
        with Dataset(f) as nc:
            acc = np.asarray(nc["RAINNC"][0][sl], "f4") + np.asarray(nc["RAINC"][0][sl], "f4")
            if "RAINSH" in nc.variables:
                acc += np.asarray(nc["RAINSH"][0][sl], "f4")
            olr = np.asarray(nc["OLR"][0][sl], "f4")
        if k == 0:
            prev = acc; continue
        rain = np.clip(acc - prev, 0, None); prev = acc
        img = np.zeros((ny, nx, 4), np.uint8)
        ok = olr > 1.0
        tb = np.where(ok, (np.where(ok, olr, 1) / 5.670374e-8) ** 0.25, np.nan)
        idx = np.clip(np.rint((tb - gvc.IR_MIN) / (gvc.IR_MAX - gvc.IR_MIN) * 254), 0, 254)
        idx = np.where(ok, idx, 0).astype(int)
        img[..., :3] = ramp[idx]; img[..., 3] = np.where(ok, 255, 0)
        rim = np.zeros((ny, nx, 4), np.uint8)
        cls = np.digitize(rain, RAIN_LV) - 1                      # -1 below 1 mm
        wet = cls >= 0
        rim[wet, :3] = rc[cls[wet]]; rim[wet, 3] = 235
        for nm, arr in ((f"ir{k:02d}.png", img), (f"r{k:02d}.png", rim)):
            Image.fromarray(arr[::-1]).save(wd / ".tmp.png", optimize=True)
            os.chmod(wd / ".tmp.png", 0o644); os.replace(wd / ".tmp.png", wd / nm)
        times.append((dt.datetime.strptime(src, "%Y%m%d%H") + dt.timedelta(hours=k)).strftime("%Y-%m-%dT%H:%MZ"))
    sy0, sy1 = merc_y(la[0, 0]), merc_y(la[-1, 0])
    dy = (sy1 - sy0) / (ny - 1); dlon = (lo[0, -1] - lo[0, 0]) / (nx - 1)
    bottom, top = inv_merc(sy0 - dy / 2), inv_merc(sy1 + dy / 2)
    left, right = lo[0, 0] - dlon / 2, lo[0, -1] + dlon / 2
    log(f"wrf loop: {len(times)} frames {nx}x{ny}")
    return {"corners": [[float(left), float(top)], [float(right), float(top)], [float(right), float(bottom)], [float(left), float(bottom)]],
            "times": times, "ir": [f"wrf/ir{k:02d}.png" for k in range(1, len(times) + 1)],
            "rain": [f"wrf/r{k:02d}.png" for k in range(1, len(times) + 1)],
            "box": LOOP_BOX, "run": os.path.basename(member_dir(src, "gfs", "arg")),
            "init": dt.datetime.strptime(src, "%Y%m%d%H").strftime("%Y-%m-%dT%H:%MZ")}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cycle", nargs="?")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--keep-summary", action="store_true", help="reuse the summary already published for this cycle")
    a = ap.parse_args()
    c = a.cycle or latest_cycle()
    if not c:
        log("no complete cycle"); return 0
    mem = [(d, m) for d, m in core(c) + ai(c) + lags(c) if complete(c, d, m)]
    od = DATA / "data" / c
    done = od / ".complete"
    init = dt.datetime.strptime(c, "%Y%m%d%H")
    global PERIODS, NH
    NH = run_hours(c)
    PERIODS = periods_for(init)
    gg = gg_cycle(init); gg = gg.name if gg else None
    if done.exists() and not a.force:
        prev = json.loads(done.read_text())
        if prev.get("n", 0) >= len(mem) and prev.get("gg") == gg:
            log(f"{c}: already built with {len(mem)} members, GEOGLOWS {gg}"); return 0
    log(f"{c}: building with {len(mem)} members, GEOGLOWS {gg}")
    cant, prov, seats = province()
    bas = basin()
    sl, la, lo = grid(c, prov, bas)
    ny, nx = la.shape
    inprov, cm = masks(la, lo, prov, cant)
    pb = prep(bas)
    inbasin = np.array([[pb.contains(Point(x, y)) for x, y in zip(r1, r2)] for r1, r2 in zip(lo, la)])

    R, W = [], []
    for d, m in mem:
        if (d, m) == LAG:              # hours 0-5 from this cycle's gfs-arg, the rest from the 6 h later run
            k = mem.index(("gfs", "arg"))
            r, w = read_member(files(c, d, m)[:NH - LAG_H + 1], sl)
            r = np.concatenate([R[k][:LAG_H], r]); w = np.concatenate([W[k][:LAG_H], w])
        else:
            r, w = read_member(files(c, d, m), sl)
        R.append(r); W.append(w)
        log(f"  read {d}-{m}")
    R = np.stack(R); W = np.stack(W)            # (nm,72,ny,nx)
    nm = len(mem)
    A = np.cumsum(R, axis=1)

    # map fields, one grid per (product, period)
    flds, names = [], []
    for k, (h0, h1) in enumerate(PERIODS):
        tot = R[:, h0:h1].sum(1)
        wmx = W[:, h0:h1].max(1)
        for nmf, arr, sc in (("p50", q(tot, 50), 10), ("p90", q(tot, 90), 10),
                             *[(f"pe{t:03d}", 100 * (tot >= t).mean(0), 1) for t in THR],
                             ("w50", q(wmx, 50), 10)):
            flds.append(u16(arr, sc)); names.append([nmf, k, sc])
    od.mkdir(parents=True, exist_ok=True)
    wbin(od / "fields.bin.gz", np.stack(flds))

    # point series in blocks: rain p10/50/90, accum p10/50/90, wind p10/50/90, each 72 h
    P = np.stack([*q(R, [10, 50, 90]), *q(A, [10, 50, 90]), *q(W, [10, 50, 90])])      # (9,72,ny,nx)
    P = np.concatenate([u16(P[:6], 10), u16(P[6:], 10)])
    for by in range(0, ny, BLK):
        for bx in range(0, nx, BLK):
            b = P[:, :, by:by + BLK, bx:bx + BLK]                   # (9,72,h,w)
            wbin(od / f"pt_{by // BLK}_{bx // BLK}.bin.gz", b.transpose(2, 3, 0, 1))   # (h,w,9,72)

    # canton seats, per member, on 12-12 UTC days (07-07 Ecuador time): the same days as the global
    # ensembles' city streams, so the 10-day popup can draw the WRF ensemble on their axis. Members,
    # not percentiles, so the page can accumulate from whichever day it starts at. Nearest 3 km cell.
    first = (12 - init.hour) % 24
    wins = [(h, h + 24) for h in range(first, NH - 23, 24)]
    # Two values per seat: "seats" averages every 3 km cell inside the 0.25 deg cell that contains the seat
    # (the global ensembles' cell, centred on multiples of 0.25 deg, as ens-view's city CSVs record), so the
    # popup compares like with like; "spot" is the nearest 3 km cell, the rain at the town itself.
    seat_out, spot_out, frac = {}, {}, {}
    for cn, v in seats.items():
        d2 = (la - v["lat"]) ** 2 + ((lo - v["lon"]) * np.cos(np.radians(v["lat"]))) ** 2
        j, i = np.unravel_index(int(np.argmin(d2)), d2.shape)
        spot_out[cn] = [[round(float(x), 1) for x in R[:, h0:h1, j, i].sum(1)] for h0, h1 in wins]
        cy, cx = round(v["lat"] * 4) / 4, round(v["lon"] * 4) / 4
        inc = (np.abs(la - cy) <= 0.125) & (np.abs(lo - cx) <= 0.125)
        frac[cn] = int(inc.sum())
        seat_out[cn] = [[round(float(x), 1) for x in R[:, h0:h1][:, :, inc].sum(1).mean(-1)] for h0, h1 in wins]
    s10 = {
        "window": "12-12 UTC (07-07 Ecuador time)", "members": [f"{d}-{m}" for d, m in mem],
        "days": [{"start": (init + dt.timedelta(hours=h0)).strftime("%Y-%m-%dT%H:%MZ"),
                  "end": (init + dt.timedelta(hours=h1)).strftime("%Y-%m-%dT%H:%MZ")} for h0, h1 in wins],
        "seats": seat_out, "spot": spot_out, "cells_in_average": frac,
        "note": "seats = mean over the 0.25 deg cell containing the seat (the global ensembles' cell); spot = nearest 3 km cell"}
    wjson(od / "seats10.json", s10)

    # canton table: canton-mean totals per member, then percentiles
    rows, lines = [], []
    for cn, geom in cant:
        msk = cm[cn]
        per = []
        for h0, h1 in PERIODS:
            v = R[:, h0:h1].sum(1)[:, msk].mean(1)
            per.append([round(float(q(v, 50)), 1), round(float(q(v, 90)), 1),
                        *[int(round(100 * (v >= t).mean())) for t in THR]])
        # first 07-07 Ecuador day (12-12 UTC, the global ensembles' day): median, P90 of the canton total
        v = R[:, wins[0][0]:wins[0][1]].sum(1)[:, msk].mean(1)
        rows.append({"id": cn, "name": seats[cn]["name"], "region": REGION_OF.get(cn), "per": per,
                     "d77": [round(float(q(v, 50)), 1), round(float(q(v, 90)), 1)]})
        lines.append(seats[cn]["name"] + f" [{REGION_OF.get(cn)}]: " + "; ".join(
            f"day{i + 1} median {p[0]}mm p90 {p[1]}mm chance>=50mm {p[3]}% chance>=100mm {p[4]}%"
            for i, p in enumerate(per[:3])))
    rows_unsorted = list(rows)
    rows.sort(key=lambda r: -r["per"][3][1])
    # canton-mean hourly series (rain, accumulated rain, max wind), percentiles across members
    cser = {}
    for cn, geom in cant:
        msk = cm[cn]
        rc = R[:, :, msk].mean(-1); ac = np.cumsum(rc, axis=1); wc = W[:, :, msk].mean(-1)       # (nm, NH)
        cser[cn] = {k: np.round(q(arr, pc), 1).tolist()
                    for k, arr, pc in (("r10", rc, 10), ("r50", rc, 50), ("r90", rc, 90), ("a10", ac, 10), ("a50", ac, 50),
                                       ("a90", ac, 90), ("w10", wc, 10), ("w50", wc, 50), ("w90", wc, 90))}
    wjson(od / "cantons.json", cser, gz=True)
    reg, must = [], []
    for rg in REGIONS:
        rr = [r for r in rows if r["region"] == rg]
        parts = []
        for k in range(3):
            w = max(rr, key=lambda r: r["per"][k][0])
            h = max(rr, key=lambda r: r["per"][k][1])
            dry = "DRY (every canton median below 10mm)" if w["per"][k][0] < 10 else "not dry"
            if max(r["per"][k][3] for r in rr) >= 50:
                dry += ", MUST MENTION (a canton has chance>=50mm of 50% or more)"
                must.append((rg, k, [r["name"] for r in rr]))
            parts.append(f"day{k + 1} {dry}; highest median {w['name']} {w['per'][k][0]}mm; highest p90 {h['name']} {h['per'][k][1]}mm; "
                         f"highest chance>=50mm {max(r['per'][k][3] for r in rr)}% chance>=100mm {max(r['per'][k][4] for r in rr)}%")
        reg.append(f"Region {rg}: " + "; ".join(parts))
    lines = [ln for ln, r in zip(lines, [x for x in rows_unsorted]) if max(p[0] for p in r["per"][:3]) >= 10
             or max(p[3] for p in r["per"][:3]) >= 20] or lines[:5]
    lines = (areal_totals(R, inprov, inbasin) + [""] + top_cantons(rows) + [""]
             + ["REGIONS (cantons in brackets below):"] + reg + [""] + coverage(R, inprov, cm, init) + [""]
             + rain_type(R, inprov, init, mem, od) + [""]
             + trend7(seats) + [""] + ["CANTONS (only those with a median of 10mm or more, or a 20% chance of 50mm, on some day):"] + lines)
    # Yesterday's verification and run-to-run change were dropped from the briefing (2026-11-01, at the
    # PI's request): vs_observed() and vs_yesterday() are kept for reference but no longer fed to the model.

    # rivers
    rivers = river_static(prov, bas)
    static(prov, cant, seats, rivers, bas)
    rv = rivers_cycle(rivers, init)
    if rv:
        wjson(od / "rivers.json", rv, gz=True)
        per = [[r["per"][k] for r in rv["reaches"].values()] for k in range(3)]
        for k in range(3):
            n2 = sum(1 for x in per[k] if x[2]); n10 = sum(1 for x in per[k] if (x[2] or 0) >= 3)
            p90n = sum(1 for x in per[k] if (x[1] or 0) >= 90)
            lines.append(f"Rivers day{k + 1}: {len(per[k])} reaches in province; {n2} above 2-year return period; "
                         f"{n10} above 10-year; {p90n} above the 90th percentile of all days in their record")
        out = rv["reaches"].get("670063921")
        if out:
            rpt = lambda c: "return period unknown" if c is None else "below the 2-year return period" if c == 0 \
                else f"above the {RP_T[c - 1]}-year return period"
            lines.append("Guayas River at Guayaquil (basin outlet): " + "; ".join(
                f"day{k + 1} at the {round(out['per'][k][1])}th percentile of all days in its record, {rpt(out['per'][k][2])}" for k in range(3)))

    table = "\n".join(lines)
    summary = None; summary_args = None
    old_meta = od / "meta.json"
    if a.keep_summary and old_meta.exists() and json.loads(old_meta.read_text()).get("summary"):
        summary = json.loads(old_meta.read_text())["summary"]
        log("summary: reused")
    elif not a.no_summary:
        try:
            lag = None
            if LAG in mem:
                t = dt.datetime.utcfromtimestamp(os.path.getmtime(files(c, *LAG)[NH - LAG_H]))
                lag = (lag_cycle(c), t)
            summary_args = (init, nm, table, must, lag)       # written once meta exists (briefing v2 reads meta)
        except Exception as e:                      # the page shows "summary unavailable"
            log(f"summary failed: {e}")

    try:
        wloop = wrf_loop(c, od, LAG in mem) or wrf_loop(c, od)
    except Exception as e:
        log(f"wrf loop failed: {e}"); wloop = None
    sy0, sy1 = merc_y(la[0, 0]), merc_y(la[-1, 0])
    dy = (sy1 - sy0) / (ny - 1); dlon = (lo[0, -1] - lo[0, 0]) / (nx - 1)
    bottom, top = inv_merc(sy0 - dy / 2), inv_merc(sy1 + dy / 2)
    left, right = lo[0, 0] - dlon / 2, lo[0, -1] + dlon / 2
    loc = lambda h: (init + dt.timedelta(hours=h + TZ_H)).strftime("%Y-%m-%dT%H:%M")
    meta = {"cycle": c, "init": init.strftime("%Y-%m-%dT%H:%MZ"), "generated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"),
            "members": [f"{d}-{m}" for d, m in mem], "lag": lag_cycle(c) if LAG in mem else None, "tz_h": TZ_H, "nh": NH,
            # staged publishing (2026112200+): the first build has no IFS-driven WRF members yet
            "preliminary": str(c) >= MPAS_SWITCH and any(d == "ifs" and not complete(c, d, m) for d, m in core(c)),
            # when the last member (the 6 h later GFS control) is normally in: 11:36Z / 23:40Z measured, so init + 11 h 45
            "final_eta": (init + dt.timedelta(hours=11, minutes=45)).strftime("%Y-%m-%dT%H:%MZ"),
            "pending": [f"{d}-{m}" for d, m in core(c) + ai(c) + lags(c) if (d, m) not in mem],
            "periods": [{"h0": h0, "h1": h1, "hours": h1 - h0, "start_local": loc(h0), "end_local": loc(h1)} for h0, h1 in PERIODS],
            "grid": {"ny": ny, "nx": nx, "blk": BLK, "lat0": float(la[0, 0]), "lat1": float(la[-1, 0]),
                     "lon0": float(lo[0, 0]), "lon1": float(lo[0, -1]),
                     "corners": [[left, top], [right, top], [right, bottom], [left, bottom]],
                     "inprov": "".join("1" if v else "0" for v in inprov.ravel()),
                     "inbasin": "".join("1" if v else "0" for v in inbasin.ravel())},
            "fields": names, "thresholds": THR, "rp_years": RP_T,
            "series": ["r10", "r50", "r90", "a10", "a50", "a90", "w10", "w50", "w90"],
            "cantons": rows, "rivers": rv["cycle"] if rv else None, "wrfloop": wloop,
            "summary": summary, "table": table}
    # RRI rivers (primary since 2026-11-26) replace the GEOGLOWS lines the briefing sees; GEOGLOWS stays when RRI is missing.
    # rri_rivers reads this cycle's meta.json (init, periods), so write a provisional one that keeps any earlier summary.
    try:
        prov_meta = dict(meta)
        if prov_meta["summary"] is None and old_meta.exists():
            prov_meta["summary"] = json.loads(old_meta.read_text()).get("summary")
        wjson(od / "meta.json", prov_meta)
        wt = wrfh_table(c, table)                  # opt-in (TABLERO_RIVERS=wrfh); None in production
        rri = None if wt else rri_cycle(c)
        if wt:
            meta["table"] = table = wt
            if summary_args:
                summary_args = summary_args[:2] + (table,) + summary_args[3:]
            log(f"rivers in the briefing: WRF-Hydro {c}")
        if rri:
            tl = [ln for ln in table.splitlines() if not ln.startswith(("Rivers day", "Guayas River at Guayaquil"))]
            meta["table"] = table = "\n".join(tl + rri_lines(rri))
            if summary_args:
                summary_args = summary_args[:2] + (table,) + summary_args[3:]
            log(f"rivers in the briefing: RRI {rri['rri_cycle']}")
    except Exception as e:
        log(f"rri lines skipped: {type(e).__name__}: {e}")
    if summary_args:
        # Briefing v2 (2026-11-22): one sentence for the public + one bullet for emergency managers per section,
        # weekdays and clock times, whole mm (scripts/briefing2.py).  The older briefing() is the fallback.
        try:
            import briefing2
            d = briefing2.run(c, meta=meta, cser=cser, write=False)
            meta["summary"] = {"en": d["en"], "es": d["es"], "format": "sections", "v": 2}
        except Exception as e:
            log(f"briefing v2 failed ({e}); falling back to the v1 briefing")
            try:
                meta["summary"] = briefing(*summary_args)
            except Exception as e2:
                log(f"summary failed: {e2}")
    wjson(od / "meta.json", meta)
    if os.environ.get("TABLERO_RRI") == "1":     # RRI rivers product (scripts/rri_rivers.py); off unless asked, never fatal
        try:
            import rri_rivers
            rri_rivers.build(c, force=True)
        except Exception as e:
            log(f"rri rivers failed: {type(e).__name__}: {e}")
    txt = text_summary(meta, rv, rivers, s10, seats)
    newest = all(p.name <= c for p in (DATA / "data").iterdir() if p.name.isdigit())
    for pth in [od / "summary.txt"] + ([DATA / "data" / "summary.txt"] if newest else []):
        fd, tmp = tempfile.mkstemp(dir=pth.parent, prefix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f: f.write(txt)
        os.chmod(tmp, 0o644); os.replace(tmp, pth)
    wjson(done, {"n": nm, "gg": rv["cycle"] if rv else None})
    cycles = sorted([p.name for p in (DATA / "data").iterdir() if p.name.isdigit() and (p / ".complete").exists()], reverse=True)
    wjson(DATA / "data/latest.json", {"cycle": c if c >= cycles[0] else cycles[0], "cycles": cycles[:KEEP]})
    for old in cycles[KEEP:]:
        shutil.rmtree(DATA / "data" / old)   # holds a wrf/ loop folder since late Oct
    log(f"{c}: done ({nm} members, summary {'ok' if meta.get('summary') else 'missing'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
