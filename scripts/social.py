#!/usr/bin/env python3
"""Instagram images and caption for one Tablero cycle, for a person to approve.

    social.py [cycle]          default: the cycle in data/latest.json

Writes data/<cycle>/social/ beside the cycle the Tablero publishes (deploy.sh
carries it to the web, under /data/, which robots.txt keeps crawlers out of):

    1_lluvia24h.jpg   Guayas canton map, median rain for the next 24 h, + top cantons
    2_horas.jpg       every canton hour by hour, 07h-07h, with the day's total (median | P90)
    3_10dias.jpg      main cities x next 10 days, global grand ensemble (median | P90)
    caption.txt       Spanish caption
    post.json         {"status": "pending"} -- nothing posts until a person approves it

Every number is read from the same files the Tablero draws (meta.json, and the
ens-view guayas_cities.json the 10-day table reads); none is typed here. Once a
cycle's post.json says approved or posted, it is never regenerated.
"""
import datetime as dt
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Polygon  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = Path("/data/elnino-ec/a/snesbitt/tablero_guayas/data")
WEB = Path("/data/elnino-ec/a/web")
FONTS = ROOT / "scripts" / "fonts"
LOGO = ROOT / "web" / "assets" / "climas-logo.png"
SITE = "elnino-ec.climas.illinois.edu/tablero-guayas"

# Tablero tokens (web/index.html): Illinois Blue + Orange, and the six pill classes
BLUE, ORANGE, INK, INK2, MUTED, LINE, BG = "#13294b", "#ff5f05", "#13294b", "#4b5a70", "#707372", "#dde3ea", "#f8fafc"
GLOB = "#5b3f99"
EDGES = [1, 10, 25, 50, 100]
FILL = ["#eef1f4", "#d6e7f8", "#93bde9", "#f5d327", "#f08a1c", "#d7261e"]
TEXT = ["#6b7685", "#1d3d66", "#0f2a4d", "#15150f", "#15150f", "#ffffff"]
SCALE = ["< 1", "1–10", "10–25", "25–50", "50–100", "≥ 100"]
DAYS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"]
MON = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
W, H, DPI = 1080, 1350, 100                     # Instagram portrait, 4:5


def k(v):
    return sum(v >= e for e in EDGES) if v is not None else 0


def fit(ax, x, y, text, maxw, **kw):
    """Draw text, trimming it with an ellipsis until it is at most maxw data units wide."""
    t = ax.text(x, y, text, **kw)
    r = ax.figure.canvas.get_renderer()
    while len(text) > 4 and t.get_window_extent(r).width > maxw:
        text = text[:-2].rstrip() + "…"
        t.set_text(text.rstrip("…").rstrip() + "…")
        text = t.get_text()
    return t


def fmt(v):
    return "–" if v is None else (f"{v:.0f}" if v >= 9.5 else f"{v:.1f}".replace(".0", ""))


def fonts():
    for f in FONTS.glob("*.ttf"):
        font_manager.fontManager.addfont(str(f))
    return {"head": "Montserrat", "body": "Source Sans 3"}


F = fonts()


def local(s):
    """'2026-11-01T05:00' (already Ecuador time) -> 'dom 1 nov 05:00'."""
    d = dt.datetime.fromisoformat(s)
    return f"{DAYS[(d.weekday() + 1) % 7]} {d.day} {MON[d.month - 1]} {d:%H:%M}"


def canvas():
    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(H, 0); ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0), W, H, color=BG, zorder=-10))
    return fig, ax


def header(ax, band, title, sub, color=BLUE):
    ax.add_patch(plt.Rectangle((0, 0), W, 150, color=BLUE))
    ax.add_patch(plt.Rectangle((0, 150), W, 8, color=ORANGE))
    ax.text(48, 52, band.upper(), color="#ffffff", alpha=.85, fontsize=17, family=F["body"], weight="bold", va="center")
    ax.text(48, 102, title, color="#ffffff", fontsize=34, family=F["head"], weight="bold", va="center")
    ax.text(48, 200, sub, color=INK2, fontsize=21, family=F["body"], va="center")


def ens_label(meta):
    """'01/11 00Z', or '01/11 00/06Z' once the 6 h later GFS control has joined as the lagged member."""
    c, lag = meta["cycle"], meta.get("lag")
    return f"{c[6:8]}/{c[4:6]} {c[8:10]}" + (f"/{lag[8:10]}Z" if lag else "Z")


def ens_count(meta):
    """'12 miembros', or '10 de 12 miembros' while runs are still pending (preliminary build)."""
    n, tot = len(meta["members"]), len(meta["members"]) + len(meta.get("pending") or [])
    return f"{n} miembros" if n == tot else f"{n} de {tot} miembros"


def footer(ax, label):
    y = H - 118
    ax.add_patch(plt.Rectangle((0, y - 14), W, 1.5, color=LINE))
    if LOGO.exists():
        img = plt.imread(str(LOGO))
        h = 66; w = h * img.shape[1] / img.shape[0]
        ax.imshow(img, extent=(48, 48 + w, y + 18 + h, y + 18), zorder=5)
        x = 48 + w + 18
    else:
        x = 48
    ax.text(x, y + 34, "Pronósticos de la Universidad de Illinois", color=INK, fontsize=22, family=F["body"], weight="bold", va="center")
    ax.text(x, y + 66, f"Experimental, no oficial · Consulte los avisos del INAMHI · Illinois Forecast Ensemble {label}",
            color=INK2, fontsize=17, family=F["body"], va="center")
    ax.text(x, y + 94, SITE, color="#1d58a7", fontsize=17, family=F["body"], va="center")


def pill(ax, x, y, a, b, w=118, h=40, fs=20):
    """The Tablero pill: median on the left, P90 on the right, each colored by its class."""
    for i, v in enumerate((a, b)):
        c = k(v)
        ax.add_patch(FancyBboxPatch((x + i * w / 2 + (2 if i else 0), y - h / 2), w / 2 - 2, h,
                                    boxstyle=f"round,pad=0,rounding_size={h / 2 if False else 8}",
                                    color=FILL[c], zorder=3, linewidth=0))
        ax.text(x + i * w / 2 + w / 4 + (1 if i else 0), y, fmt(v), color=TEXT[c], fontsize=fs,
                family=F["body"], weight="semibold", ha="center", va="center", zorder=4)


def pill_key(ax, x, y, wide=True):
    """An example pill, each half labeled, with what median and P90 mean beside it."""
    w, h = 150, 48
    pill(ax, x, y, 12, 31, w=w, h=h, fs=22)
    for i, lab in enumerate(("mediana", "P90")):
        cx = x + i * w / 2 + w / 4
        ax.plot([cx, cx], [y + h / 2 + 3, y + h / 2 + 13], color=INK2, lw=1.4)
        ax.text(cx, y + h / 2 + 26, lab, fontsize=17, family=F["body"], weight="semibold", color=INK,
                ha="center", va="center")
    tx = x + w + 28
    ax.text(tx, y - 14, "Mediana: la mitad de los miembros del ensamble pronostica más lluvia que esto.",
            fontsize=17, family=F["body"], color=INK2, va="center")
    ax.text(tx, y + 16, "P90: solo 1 de cada 10 miembros llega a este valor (escenario húmedo).",
            fontsize=17, family=F["body"], color=INK2, va="center")


def legend(ax, y, lead):
    ax.text(48, y, lead, color=INK2, fontsize=18, family=F["body"], va="center")
    x = 48 + 12 * len(lead) * .78
    x = 330
    for i, s in enumerate(SCALE):
        ax.add_patch(FancyBboxPatch((x, y - 15), 104, 30, boxstyle="round,pad=0,rounding_size=6", color=FILL[i], lw=0))
        ax.text(x + 52, y, s, color=TEXT[i], fontsize=16, family=F["body"], weight="semibold", ha="center", va="center")
        x += 114


def slide_map(meta, geo, out):
    per = meta["periods"][0]
    rows = sorted(meta["cantons"], key=lambda c: -c["per"][0][1])
    val = {c["id"]: c["per"][0] for c in meta["cantons"]}
    fig, ax = canvas()
    header(ax, f"Illinois Forecast Ensemble · {ens_count(meta)}", "Lluvia en 24 horas",
           f"En mm · {local(per['start_local'])} → {local(per['end_local'])} (hora de Ecuador)")
    # map box: fit Guayas cantons into x 48..1032, y 240..860, lon/lat with cos(lat) aspect
    xs, ys = [], []
    for f in geo["cantons"]["features"]:
        for poly in f["geometry"]["coordinates"]:
            for x, y in poly[0]:
                xs.append(x); ys.append(y)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    import math
    cy = math.cos(math.radians((y0 + y1) / 2))
    bx, by, bw, bh = 48, 240, 620, 640
    s = min(bw / ((x1 - x0) * cy), bh / (y1 - y0))
    ox = bx + (bw - (x1 - x0) * cy * s) / 2
    oy = by + (bh - (y1 - y0) * s) / 2
    P = lambda x, y: (ox + (x - x0) * cy * s, oy + (y1 - y) * s)
    for f in geo["cantons"]["features"]:
        v = val.get(f["properties"]["id"])
        c = k(v[0]) if v else 0
        for poly in f["geometry"]["coordinates"]:
            ax.add_patch(Polygon([P(x, y) for x, y in poly[0]], closed=True, facecolor=FILL[c],
                                 edgecolor="#ffffff", linewidth=1.2, zorder=2))
    for f in geo["province"]["features"] if "features" in geo["province"] else []:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for poly in polys:
            ax.add_patch(Polygon([P(x, y) for x, y in poly[0]], closed=True, fill=False, edgecolor=INK, linewidth=1.6, zorder=3))
    for f in geo["seats"]["features"]:
        if f["properties"]["name"] in ("Guayaquil",):
            x, y = P(*f["geometry"]["coordinates"])
            ax.plot(x, y, "o", ms=7, mfc="#ffffff", mec=INK, mew=1.6, zorder=5)
            import matplotlib.patheffects as pe
            ax.text(x + 10, y, "Guayaquil", fontsize=17, family=F["body"], weight="semibold", color=INK, va="center", zorder=5,
                    path_effects=[pe.withStroke(linewidth=4, foreground="#ffffff")])
    ax.text(48 + bw / 2, by + bh + 12, "Color: lluvia mediana del cantón", fontsize=16, family=F["body"],
            color=MUTED, ha="center", va="top")
    # top cantons by P90
    tx = 700
    ax.text(tx, 262, "Cantones a vigilar", fontsize=22, family=F["head"], weight="bold", color=INK, va="center")
    for i2, lab in enumerate(("med.", "P90")):
        ax.text(W - 48 - 118 + i2 * 59 + 29.5, 304, lab, fontsize=15, family=F["body"], weight="semibold",
                color=INK2, ha="center", va="center")
    ax.text(tx, 304, "mm en 24 h", fontsize=15, family=F["body"], color=MUTED, va="center")
    for i, c in enumerate(rows[:8]):
        y = 350 + i * 64
        fit(ax, tx, y, c["name"], W - 48 - 118 - 12 - tx, fontsize=19, family=F["body"], color=INK, va="center")
        pill(ax, W - 48 - 118, y, c["per"][0][0], c["per"][0][1])
        ax.add_patch(plt.Rectangle((tx, y + 30), W - 48 - tx, 1, color=LINE))
    legend(ax, 1000, "Lluvia en 24 h (mm):")
    pill_key(ax, 48, 1066)
    ax.text(48, 1150, "Valores promediados sobre cada cantón; el máximo local puede ser mayor.",
            fontsize=16.5, family=F["body"], color=MUTED, va="center")
    footer(ax, ens_label(meta))
    fig.savefig(out, dpi=DPI, format="jpg", pil_kwargs={"quality": 92})
    plt.close(fig)
    return per, rows


def slide_10day(cities, wrf_label, out, n_places=6):
    m = cities["models"]["grand"]
    now = dt.datetime.now(dt.timezone.utc)
    keep = [i for i, d in enumerate(cities["days"])
            if dt.datetime.fromisoformat(d["end"].replace("Z", "+00:00")) > now][:10]
    fig, ax = canvas()
    cyc = cities["cycle"]
    header(ax, "Ensambles globales · " + f"{m['members']} miembros", "Próximos 10 días",
           f"Lluvia diaria en mm, de 07:00 a 07:00 hora de Ecuador · ciclo global {cyc[6:8]}/{cyc[4:6]} {cyc[8:10]}Z")
    # transposed for a phone: one row per day, one column per city
    places = cities["places"][:n_places]
    cx0, cw = 230, (W - 48 - 230) / n_places
    for j, p in enumerate(places):
        ax.text(cx0 + j * cw + cw / 2, 254, p["seat"], fontsize=18, family=F["body"], weight="semibold",
                color=INK, ha="center", va="center")
        for i2, lab in enumerate(("med.", "P90")):
            ax.text(cx0 + j * cw + (cw - 112) / 2 + i2 * 56 + 28, 282, lab, fontsize=13.5, family=F["body"],
                    color=MUTED, ha="center", va="center")
    for r, i in enumerate(keep):
        y = 330 + r * 57
        d = dt.datetime.fromisoformat(cities["days"][i]["start"].replace("Z", "+00:00")) + dt.timedelta(hours=7)
        ax.text(48, y, f"{DAYS[(d.weekday() + 1) % 7]} {d.day} {MON[d.month - 1]}", fontsize=20,
                family=F["body"], color=INK, va="center")
        for j, p in enumerate(places):
            pi = cities["places"].index(p)
            pill(ax, cx0 + j * cw + (cw - 112) / 2, y, m["p50"][pi][i], m["p90"][pi][i], w=112, h=36, fs=19)
        ax.add_patch(plt.Rectangle((48, y + 28), W - 96, 1, color=LINE))
    yb = 330 + len(keep) * 57 - 10
    if len(keep) > 5:
        ax.text(48, yb + 20, "Días 6 a 10: léalos como tendencia, no como cifra.", fontsize=17,
                family=F["body"], color=MUTED, va="center")
    pill_key(ax, 48, 958)
    legend(ax, 1046, "Lluvia diaria (mm):")
    ax.text(48, 1092, "Celdas de unos 25 km: el valor de la celda que contiene cada ciudad. Para los próximos",
            fontsize=16.5, family=F["body"], color=INK2, va="center")
    ax.text(48, 1118, "3 días, el Illinois Forecast Ensemble (3 km) es más detallado.",
            fontsize=16.5, family=F["body"], color=INK2, va="center")
    ax.text(48, 1150, "IFS ENS, AIFS ENS (ECMWF) · GEFS, AIGEFS (NOAA) · ICON-EPS © DWD",
            fontsize=15, family=F["body"], color=MUTED, va="center")
    footer(ax, wrf_label)
    fig.savefig(out, dpi=DPI, format="jpg", pil_kwargs={"quality": 92})
    plt.close(fig)
    return keep


# hourly classes for slide 3: the same six colors, hourly edges
HE = [0.5, 2, 5, 10, 20]
HSCALE = ["< 0,5", "0,5–2", "2–5", "5–10", "10–20", "≥ 20"]
hk = lambda v: sum(v >= e for e in HE)


def tod_band(ax, x0, cw, y, h=26):
    """mañana / tarde / noche / madrugada over a 07h-07h axis; night from ~18h15 (Guayaquil, all year)."""
    for lab, a, b in (("mañana", 7, 12), ("tarde", 12, 18.25), ("noche", 18.25, 24), ("madrugada", 0, 7)):
        ia, ib = (a - 7) % 24, ((b - 7) % 24) or 24
        dark = lab in ("noche", "madrugada")
        ax.add_patch(plt.Rectangle((x0 + ia * cw, y - h / 2), (ib - ia) * cw - 2, h, color="#1d3d66" if dark else "#fde9b0", lw=0))
        ax.text(x0 + (ia + ib) / 2 * cw, y, lab, fontsize=15, family=F["body"], weight="semibold",
                color="#ffffff" if dark else "#6b4a00", ha="center", va="center")


def slide_hourly(meta, ser, out):
    """Every canton, hour by hour over the first 07h-07h day (12-12 UTC): median per hour as color, a dot
    where the hourly P90 reaches 20 mm, the largest hourly P90, and the day's total (median | P90)."""
    init = dt.datetime.strptime(meta["cycle"], "%Y%m%d%H")
    h0 = (12 - init.hour) % 24
    day = init + dt.timedelta(hours=h0 + meta["tz_h"])
    nd = day + dt.timedelta(days=1)
    lab = lambda d: f"{DAYS[(d.weekday() + 1) % 7]} {d.day} {MON[d.month - 1]}"
    rows = {c["id"]: (c["name"], c["d77"], ser[c["id"]]["r50"][h0:h0 + 24], ser[c["id"]]["r90"][h0:h0 + 24])
            for c in meta["cantons"]}
    order = sorted(rows, key=lambda cn: -rows[cn][1][0])
    fig, ax = canvas()
    header(ax, f"Illinois Forecast Ensemble · {ens_count(meta)}", "Lluvia hora por hora",
           f"En mm · de las 07h00 del {lab(day)} a las 07h00 del {lab(nd)} (hora de Ecuador)")
    x0, cw, r0, rh = 262, 22, 316, 29
    xh = x0 + 24 * cw + 52                  # largest hourly P90
    xp = W - 48 - 112                       # day total pill
    tod_band(ax, x0, cw, 254)
    for i in range(0, 25, 3):
        ax.text(x0 + i * cw, 288, f"{(7 + i) % 24:02d}h", fontsize=14, family=F["body"], color=INK2, ha="center", va="center")
        ax.plot([x0 + i * cw] * 2, [298, 304], color=MUTED, lw=1)
    for y, t in ((262, "P90 máx."), (282, "horario")):
        ax.text(xh, y, t, fontsize=13, family=F["body"], weight="semibold", color=INK2, ha="center", va="center")
    ax.text(xp + 56, 254, "Total 24 h", fontsize=15, family=F["body"], weight="semibold", color=INK, ha="center", va="center")
    for i2, t in enumerate(("med.", "P90")):
        ax.text(xp + i2 * 56 + 28, 282, t, fontsize=13, family=F["body"], weight="semibold", color=INK2, ha="center", va="center")
    for r, cn in enumerate(order):
        nm, tot, m50, m90 = rows[cn]
        y = r0 + r * rh + rh / 2
        fit(ax, 48, y, nm, x0 - 58, fontsize=16.5, family=F["body"], color=INK, va="center")
        for i in range(24):
            ax.add_patch(plt.Rectangle((x0 + i * cw + 1, y - rh / 2 + 2), cw - 2, rh - 4, color=FILL[hk(m50[i])], lw=0))
            if m90[i] >= 20:
                ax.plot(x0 + i * cw + cw / 2, y, "o", ms=5, mfc="#ffffff" if hk(m50[i]) >= 3 else INK, mec="none")
        ax.text(xh, y, f"{max(m90):.0f}", fontsize=16, family=F["body"], weight="semibold", color=INK, ha="center", va="center")
        pill(ax, xp, y, *tot, w=112, h=25, fs=15.5)
    yb = r0 + len(order) * rh + 22
    ax.text(48, yb, "Mediana horaria (mm/h):", color=INK2, fontsize=18, family=F["body"], va="center")
    x = 330
    for i, s in enumerate(HSCALE):
        ax.add_patch(FancyBboxPatch((x, yb - 15), 104, 30, boxstyle="round,pad=0,rounding_size=6", color=FILL[i], lw=0))
        ax.text(x + 52, yb, s, color=TEXT[i], fontsize=16, family=F["body"], weight="semibold", ha="center", va="center")
        x += 114
    legend(ax, yb + 40, "Total 24 h (mm):")
    ax.plot(62, yb + 80, "o", ms=7, mfc=INK, mec="none")
    ax.text(80, yb + 80, "En el escenario húmedo (P90) esa hora supera los 20 mm: posible aguacero fuerte.",
            fontsize=16.5, family=F["body"], color=INK2, va="center")
    ax.text(48, yb + 110, "Promedio de cada cantón. Pastilla del total: mediana | P90.",
            fontsize=16, family=F["body"], color=MUTED, va="center")
    footer(ax, ens_label(meta))
    fig.savefig(out, dpi=DPI, format="jpg", pil_kwargs={"quality": 92})
    plt.close(fig)


def caption(meta, per, rows, cities, keep):
    m, pl = cities["models"]["grand"], cities["places"]
    gi = next((i for i, p in enumerate(pl) if p["seat"] == "Guayaquil"), 0)
    wet = [i for i in keep if (m["p90"][gi][i] or 0) >= 25]
    day = lambda i: (lambda d: f"{DAYS[(d.weekday() + 1) % 7]} {d.day}")(
        dt.datetime.fromisoformat(cities["days"][i]["start"].replace("Z", "+00:00")) + dt.timedelta(hours=7))
    lines = [f"Lluvia prevista en Guayas, {local(per['start_local'])} a {local(per['end_local'])}:"]
    for c in rows[:3]:
        lines.append(f"• {c['name']}: mediana {fmt(c['per'][0][0])} mm; en un escenario húmedo (P90), {fmt(c['per'][0][1])} mm")
    lines += ["", "Próximos 10 días en Guayaquil (gran ensamble global): " +
              (f"días con P90 de 25 mm o más: {', '.join(day(i) for i in wet)}." if wet
               else "ningún día con P90 de 25 mm o más."),
              "", f"Pronóstico experimental de la Universidad de Illinois, Illinois Forecast Ensemble ({ens_count(meta)}), {ens_label(meta)}"
              + (f" (ciclo {meta['cycle'][8:10]}Z, actualizado con la corrida de las {meta['lag'][8:10]}Z)." if meta.get("lag") else "."),
              "No es un aviso oficial: consulte al INAMHI (inamhi.gob.ec) y a la Secretaría de Gestión de Riesgos.",
              f"Más: {SITE}", "", "#Guayas #Guayaquil #lluvia #pronóstico #ElNiño"]
    return "\n".join(lines) + "\n"


def main():
    cycle = sys.argv[1] if len(sys.argv) > 1 else json.loads((DATA / "latest.json").read_text())["cycle"]
    out = DATA / cycle / "social"
    pj = out / "post.json"
    if pj.exists() and json.loads(pj.read_text()).get("status") in ("approved", "posted"):
        print(f"social {cycle}: already {json.loads(pj.read_text())['status']}, leaving it"); return
    meta = json.loads((DATA / cycle / "meta.json").read_text())
    geo = json.loads((DATA / "static" / "geo.json").read_text())
    man = json.loads((WEB / "ens-view" / "manifest.json").read_text())
    # newest 00/12Z cycle with a city summary, as the Tablero's 10-day table (ens10.js) uses
    gc = next(c["cycle"] for c in man["cycles"] if c.get("cities_summary") and c["cycle"][8:10] in ("00", "12"))
    cities = json.loads((WEB / "ens-view" / "data" / gc / "streams" / "guayas_cities.json").read_text())
    tmp = out.with_name("social.tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    per, rows = slide_map(meta, geo, tmp / "1_lluvia24h.jpg")
    images = ["1_lluvia24h.jpg"]
    if all("d77" in c for c in meta["cantons"]):          # cycles built before d77 existed have no 07-07 total
        import gzip
        slide_hourly(meta, json.loads(gzip.open(DATA / cycle / "cantons.json").read()), tmp / "2_horas.jpg")
        images.append("2_horas.jpg")
    keep = slide_10day(cities, ens_label(meta), tmp / "3_10dias.jpg")
    images.append("3_10dias.jpg")
    (tmp / "caption.txt").write_text(caption(meta, per, rows, cities, keep))
    (tmp / "post.json").write_text(json.dumps({
        "status": "pending", "cycle": cycle, "lag": meta.get("lag"), "ens": ens_label(meta), "global_cycle": gc,
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "images": images, "caption": "caption.txt"}, indent=1))
    for f in tmp.iterdir():
        f.chmod(0o644)
    tmp.chmod(0o755)
    if out.exists():
        import shutil; shutil.rmtree(out)
    tmp.rename(out)
    print(f"social {cycle}: {out}")


if __name__ == "__main__":
    main()
