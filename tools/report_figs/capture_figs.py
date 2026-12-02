#!/usr/bin/env python3
"""Screenshots for Informe FSG-INF-003-2026, section 5.5 (Figures 10-13), taken in a real browser with WebGL.

Figure 10: WRF-RRI Hydro viewer (/hidro/rri/, password protected), La Capilla selected.
Figure 11: Tablero, Caudal (streamflow), day 1, La Capilla hydrograph.
Figure 12: Tablero, Inundacion (flood probability), La Capilla hydrograph.
Figure 13: Tablero, Humedad del suelo (soil moisture), canton Guayaquil.

Usage: python3 capture_figs.py [--cycle 2026112900] [--test] [--out DIR] [--show]
  --cycle  forecast cycle (YYYYMMDDHH); default: the newest cycle the tablero offers
  --test   use the test tablero (/tablero-guayas-test/) instead of the public one
  --show   open a visible browser window (for checking what the script does)
Writes fig10_hidro_rri.png ... fig13_tablero_suelo.png (2x resolution) and captions.txt into --out.
"""
import argparse, getpass, os, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

SITE = "https://elnino-ec.climas.illinois.edu"
VIEW = {"width": 1500, "height": 950}
GL_ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]


def wait_idle(page, extra=2.5, m="S.map"):
    """Wait until the MapLibre map (JS expression m) has drawn everything, then a little more for the side panel charts."""
    page.wait_for_function(f"(() => {{ try {{ const M = {m}; return !!(M && M.loaded() && M.areTilesLoaded()); }} catch (e) {{ return false; }} }})()", timeout=120000)
    page.evaluate(f"new Promise((r) => {{ {m}.once('idle', r); {m}.triggerRepaint(); setTimeout(r, 8000); }})")
    time.sleep(extra)


def tablero(page, base, cycle, out):
    page.goto(f"{base}/?lang=es", wait_until="networkidle")
    page.wait_for_function("typeof S !== 'undefined' && S.meta && S.map", timeout=120000)
    if page.evaluate("document.querySelector('canvas.maplibregl-canvas') === null"):
        sys.exit("The map did not start (no WebGL in this browser). Try again with --show.")
    cyc = cycle or page.evaluate("document.getElementById('cycle').value")
    if page.evaluate("document.getElementById('cycle').value") != cyc:
        page.select_option("#cycle", cyc)
        page.wait_for_function(f"S.cycle === '{cyc}' && S.meta", timeout=120000)
    wait_idle(page)
    has_rri = page.evaluate("!!(S.rri && S.rri.points && S.rri.points.some((p) => p.id === 'LaCapilla'))")
    if not has_rri:
        print(f"  warning: no WRF-RRI Hydro data for {cyc} on this site; figures 11-12 will lack the hydrograph")
    shots = [
        ("fig11_tablero_caudal.png", "flow", "{kind: 'rrip', id: 'LaCapilla'}"),
        ("fig12_tablero_inundacion.png", "fprob", "{kind: 'rrip', id: 'LaCapilla'}"),
        ("fig13_tablero_suelo.png", "wsoil", "{kind: 'canton', id: 'Guayaquil', name: 'Guayaquil'}"),
    ]
    for name, prod, sel in shots:
        page.evaluate(f"""() => {{
            S.prod = '{prod}'; S.period = 0;
            if ('{prod}' === 'wsoil') {{ S.canton = 'Guayaquil'; if (typeof highlightCanton === 'function') highlightCanton(); }}
            renderAll(); drawField();
            S.sel = {sel};
            const p = S.sel.kind === 'rrip' && S.rri ? S.rri.points.find((x) => x.id === S.sel.id) : null;
            if (p && typeof setMarker === 'function') setMarker([p.lon, p.lat]);
            refreshDetail();
        }}""")
        page.locator("main").scroll_into_view_if_needed()
        page.evaluate("S.map.resize()")
        wait_idle(page, 3.5)
        page.locator("main").screenshot(path=str(out / name))      # periods, map and detail panel (not the summary above)
        print(f"  {name}")
    return cyc


def hidro_rri(page, cycle, out):
    page.goto(f"{SITE}/hidro/rri/", wait_until="networkidle")
    page.wait_for_function("typeof S !== 'undefined' && S.cycle && typeof map !== 'undefined' && map", timeout=120000)
    have = page.evaluate("[...document.getElementById('cyclesel').options].map((o) => o.value)")
    if cycle and cycle in have and page.evaluate("document.getElementById('cyclesel').value") != cycle:
        page.select_option("#cyclesel", cycle)
        time.sleep(4)
    elif cycle and cycle not in have:
        print(f"  warning: /hidro/rri/ has no cycle {cycle}; using its default")
    page.evaluate("""() => { const s = document.getElementById('ptsel');
        const o = [...s.options].find((x) => /capilla/i.test(x.textContent + x.value));
        if (o) { s.value = o.value; s.dispatchEvent(new Event('change')); } }""")
    wait_idle(page, 4, m="map")
    page.screenshot(path=str(out / "fig10_hidro_rri.png"))
    print("  fig10_hidro_rri.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycle"); ap.add_argument("--test", action="store_true"); ap.add_argument("--show", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    base = f"{SITE}/tablero-guayas-test" if a.test else f"{SITE}/tablero-guayas"
    user = os.environ.get("HIDRO_USER", "guayas")
    pw = os.environ.get("HIDRO_PASS") or getpass.getpass(f"Contraseña del sitio interno /hidro/ (usuario {user}): ")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=not a.show, args=GL_ARGS)
        ctx = b.new_context(viewport=VIEW, device_scale_factor=2, locale="es-EC", timezone_id="America/Guayaquil",
                            http_credentials={"username": user, "password": pw})
        page = ctx.new_page()
        cyc = a.cycle
        if not cyc:
            page.goto(f"{base}/?lang=es", wait_until="networkidle")
            page.wait_for_function("document.getElementById('cycle') && document.getElementById('cycle').value", timeout=120000)
            cyc = page.evaluate("document.getElementById('cycle').value")
        out = Path(a.out) if a.out else Path.home() / "Desktop" / f"figuras_informe_{cyc}"
        out.mkdir(parents=True, exist_ok=True)
        print(f"Cycle {cyc} -> {out}")
        tablero(page, base, cyc, out)
        try:
            hidro_rri(page, cyc, out)
        except Exception as e:
            print(f"  fig10 failed ({e.__class__.__name__}): check the /hidro/ password")
        b.close()
    d = f"{cyc[6:8]}/{cyc[4:6]}/{cyc[:4]}"
    (out / "captions.txt").write_text(
        f"Figura 10. Visor web de WRF-RRI Hydro (elnino-ec.climas.illinois.edu/hidro/rri/), ciclo del {d} {cyc[8:]}Z (10 miembros).\n"
        f"Figura 11. Tablero de Guayas, vista de caudal para el día 1 e hidrograma del río Daule en La Capilla. Ciclo del {d} {cyc[8:]}Z.\n"
        f"Figura 12. Tablero de Guayas, probabilidad de inundación durante todo el pronóstico e hidrograma en La Capilla. Ciclo del {d} {cyc[8:]}Z.\n"
        f"Figura 13. Tablero de Guayas, humedad del suelo (modelo WRF) al final del día 1 y serie en el cantón Guayaquil. Ciclo del {d} {cyc[8:]}Z.\n",
        encoding="utf-8")
    print(f"Done. Open {out}")
    if sys.platform == "darwin":
        os.system(f"open '{out}'")


if __name__ == "__main__":
    main()
