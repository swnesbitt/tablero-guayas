#!/usr/bin/env python
"""Briefing v2 for the Tablero de Guayas (production from 2026-11-22; tried on the test site first): same four
sections, one sentence for the public and one bullet for emergency managers in each.
build.py calls run(c, meta, cser); if it fails, build.py falls back to build.briefing().

    python scripts/briefing_test.py [cycle]        (default: latest.json)   [--dump] prints the prompts, no model call

Reads the PUBLISHED cycle (meta.json, cantons.json) -- no WRF files -- and writes
$TEST/briefing/<cycle>.json = {"en": [4 sections], "es": [...], "prompts": {...}}, which deploy_test.sh publishes
as briefing-test/<cycle>.json and the test page shows beside the production briefing.  Production is untouched.

What changed against build.briefing() (2026-11-22, for emergency managers AND the public):
  * every section opens with one plain sentence for the public, then the numbers for emergency managers;
  * periods are named by weekday and clock time, never "day 1";
  * numbers are whole mm, worded as "most likely" (median) and "wet scenario, 1 in 10" (p90);
  * chances and member agreement arrive already worded (likely / possible / low; high / moderate / low confidence);
  * section 1 adds how many of the 25 cantons reach each alert color and the river outlook (RRI; GEOGLOWS only when RRI is missing);
  * section 2 gives start, peak and end of the heavy rain in clock time, and the dry windows;
  * section 3 groups cantons by alert tier, adds each hot spot's wettest 6 hours and the 3-day totals;
  * section 4 says how many of the five global models agree on the wettest day, and warns that those coarser
    models read lower than the 3 km numbers.
The model still may use only numbers present in its data (build.check).
"""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_argv, sys.argv = sys.argv, sys.argv[:1]
from build import ask, check, env, log, NUM, REGIONS, wrfh_table          # noqa: E402
sys.argv = _argv

DATA = Path("/data/elnino-ec/a/snesbitt/tablero_guayas/data")
OUT = Path("/data/elnino-ec/a/snesbitt/tablero_guayas_test/briefing")
HEADS = {1: "1) Overall rain, next 3 days", 2: "2) Coverage and timing", 3: "3) Where rain is heaviest", 4: "4) 7-day trend"}

SYS = (
    "You write the forecast briefing shown on a public flood-preparedness dashboard for the province of Guayas, Ecuador. "
    "Two kinds of reader: the public, who need to know in plain words what to expect and when; and emergency managers "
    "of the Prefectura del Guayas, who decide where to stage crews and pumps and need the numbers.\n"
    "Each section is a heading and 2 or 3 bullet lines. The FIRST bullet is for the public: one plain sentence, no "
    "jargon, no percentiles, at most one number. The remaining bullets are for emergency managers: specific places, "
    "amounts, clock times and how sure the forecast is.\n"
    "Rules:\n"
    "- Use ONLY numbers that appear verbatim in the data. Never compute, round or combine numbers.\n"
    "- Name periods by weekday and time of day ('Saturday night into Sunday morning'); never write 'day 1', 'D1' or "
    "'period'. Clock times are Ecuador local time, 24-hour.\n"
    "- 'most likely' is the middle of the ensemble; 'wet scenario' is what 1 run in 10 exceeds. Use those words, "
    "never 'median', 'p90' or 'percentile' (river percentiles excepted).\n"
    "- Likelihood and confidence words are given in the data; repeat them as given, do not upgrade them.\n"
    "- State what the forecast shows. Do not give safety advice, do not issue or name alerts or warnings (INAMHI and "
    "the SNGRE do that), do not mention past forecasts or how the models performed.\n"
    "- Spell canton names exactly as given. Write amounts as '34 mm'.\n"
    "Format: the heading asked for on its own line, then bullet lines starting with '- '. No other markdown.")

TASK = {
    1: "How wet the next three days are over the province and over the Guayas River basin, and which period is wettest. "
       "Public bullet: which days bring the most rain and whether it eases. Manager bullets: the most likely and "
       "wet-scenario amounts for the province and the basin for each period, how many cantons reach each level, and one "
       "short clause on the rivers taken from the RIVERS lines (say plainly if no reach is above its 2-year flood level).",
    2: "WHEN the rain falls and how much of the province it covers. Public bullet: the hours to expect the heaviest "
       "rain and the hours that are mostly dry. Manager bullets: for each period the start, peak and end of the heavy "
       "rain in clock time, how widespread it is, the regions it covers most, and the confidence. Mention a dry window "
       "only where the data lists one.",
    3: "WHERE the largest amounts fall. Public bullet: the area with the most rain and when. Manager bullets: the "
       "cantons in the highest tier of each period with their most likely and wet-scenario amounts and their wettest "
       "6 hours; then the largest 3-day totals, because soils and rivers respond to the total. Every region marked MUST "
       "MENTION must be named. Name a region as mostly dry only where the data marks it DRY.",
    4: "The week ahead from the global ensembles. Public bullet: whether the rain continues, eases or returns, and "
       "which day to watch. Manager bullets: the wettest day and its wet scenario, how many of the five models agree "
       "on it, and the trend late in the week. Beyond day 5 give a trend, not an amount. These global models are much "
       "coarser than the 3 km forecast and read lower: never compare their amounts with the other sections.",
}

LIKELY = lambda p: "likely" if p >= 70 else "possible" if p >= 30 else "low chance" if p >= 10 else "very unlikely"
CONF = lambda a: "high" if a >= 80 else "moderate" if a >= 55 else "low"
r0 = lambda v: int(round(float(v)))


def load(p):
    b = Path(p).read_bytes()
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return json.loads(b)


def digest(c, meta=None, cser=None):
    """The four data blocks, from the build's meta and canton series (or the published cycle)."""
    meta = meta or load(DATA / c / "meta.json")
    cser = cser or load(DATA / c / "cantons.json")
    table = meta["table"]
    table = wrfh_table(c, table) or table        # TABLERO_RIVERS=wrfh (test site): WRF-Hydro river lines; unset: unchanged
    P = meta["periods"][:3]
    nm = len(meta["members"])
    init = dt.datetime.strptime(meta["init"][:13], "%Y-%m-%dT%H")
    tz = meta["tz_h"]
    lt = lambda s: dt.datetime.strptime(s, "%Y-%m-%dT%H:%M")
    span = lambda p: f"{lt(p['start_local']):%A %d %b %H:%M} to {lt(p['end_local']):%A %d %b %H:%M}"
    name = [f"PERIOD {chr(65 + k)} ({span(p)}, {p['hours']} h)" for k, p in enumerate(P)]
    lab = lambda k: f"Period {chr(65 + k)}"
    models = "WRF 3 km and MPAS 3.5 km" if any("mpas" in m for m in meta["members"]) else "WRF 3 km"
    head = (f"Forecast from {nm} model runs ({models}) started {init + dt.timedelta(hours=tz):%A %d %b %H:%M} "
            f"Ecuador time. The three forecast periods, each named by its weekday and clock time:\n  "
            + "\n  ".join(name)
            + ("\n  (the last period is shorter than 24 h because the forecast ends; say so if you give its totals)"
               if P[2]["hours"] < 24 else "")
            + "\nThe letters A, B, C only label the data: in your text use the weekdays and times.")
    cant = meta["cantons"]

    # ---- 1) overall: province / basin, canton counts by alert color, rivers
    b1 = []
    for ln in table.splitlines():
        m = re.match(r"(PROVINCE of Guayas|GUAYAS RIVER BASIN) area-mean rain: (.*)", ln)
        if not m:
            continue
        vals = re.findall(r"median ([\d.]+)mm p90 ([\d.]+)mm", m[2])
        who = "PROVINCE of Guayas (average over the whole province)" if m[1].startswith("PROV") else \
              "GUAYAS RIVER BASIN (average over the basin that drains to Guayaquil, including the Andean slopes)"
        b1.append(f"{who}: " + "; ".join(f"{lab(k)} most likely {r0(a)} mm, wet scenario {r0(b)} mm" for k, (a, b) in enumerate(vals[:3]))
                  + f"; all three periods together most likely {r0(vals[3][0])} mm, wet scenario {r0(vals[3][1])} mm")
        wet = max(range(3), key=lambda k: float(vals[k][0]))
        close = [k for k in range(3) if k != wet and float(vals[k][0]) >= 0.85 * float(vals[wet][0])]
        b1.append(f"  wettest for the {'province' if m[1].startswith('PROV') else 'basin'}: {lab(wet)}"
                  + (f", with {' and '.join(lab(k) for k in close)} nearly as wet" if close else "")
                  + "; " + ", ".join(f"{lab(k)} is much lighter" for k in range(3)
                                     if float(vals[k][0]) < 0.4 * float(vals[wet][0])))
    b1.append("CANTONS BY LEVEL (of 25 cantons; canton-average rain; the dashboard colors a canton yellow from 25 mm, "
              "orange from 50 mm, red from 100 mm):")
    for k in range(3):
        med = [r["per"][k][0] for r in cant]; p90 = [r["per"][k][1] for r in cant]
        n = lambda a, t: sum(1 for x in a if x >= t)
        b1.append(f"  {lab(k)}: most likely amount reaches 25 mm in {n(med, 25)} cantons, 50 mm in {n(med, 50)}, "
                  f"100 mm in {n(med, 100)}; in the wet scenario 50 mm in {n(p90, 50)} cantons and 100 mm in {n(p90, 100)}")
    riv = [ln for ln in table.splitlines() if ln.startswith(("Rivers day", "Guayas River at Guayaquil", "Daule River at La Capilla"))]
    if riv:
        if any("WRF-Hydro" in ln for ln in riv):   # WRF-Hydro rivers (test site, TABLERO_RIVERS=wrfh, 2026-11-28)
            b1.append("RIVERS (the WRF-Hydro model, driven by this same rain forecast; always name it 'WRF-Hydro' (Spanish: 'el modelo WRF-Hydro'); each reach's forecast peak is compared "
                      "with its own flows of the past 30 days, so say 'above its highest flow of the past month' or 'above its "
                      "usual high'; never give flow in cubic meters per second; tidal estuary reaches are not compared because WRF-Hydro has no tide):")
        elif any("RRI" in ln for ln in riv):   # RRI hydrological model driven by this ensemble (primary since 2026-11-26)
            b1.append("RIVERS (the WRF-RRI Hydro model, driven by this same rain forecast; always name it 'WRF-RRI Hydro' (Spanish: 'el modelo WRF-RRI Hydro'), never just 'RRI'; each reach's forecast peak is compared "
                      "with its own flows of the past 30 days, so say 'above its highest flow of the past month' or 'above its "
                      "usual high'; never give flow in cubic meters per second; tidal estuary reaches are not compared):")
        else:                                  # GEOGLOWS, only when no RRI run is available
            b1.append("RIVERS (GEOGLOWS model; it runs high in this basin, so only flood-return levels and the share of "
                      "days in the record are meaningful, never flow in cubic meters per second):")
        for ln in riv:
            for k in range(3):
                ln = ln.replace(f"day{k + 1}", lab(k))
            b1.append("  " + ln.replace("83th", "83rd").replace("82th", "82nd").replace("81th", "81st")
                      .replace("reaches in province", "river reaches modeled"))
    else:
        b1.append("RIVERS: no river forecast available for this cycle; do not mention rivers.")

    # ---- 2) timing and coverage
    b2 = []
    for ln in table.splitlines():
        m = re.match(r"Heavy rain extent day(\d): (\w+)\. In the typical member, (\d+)% of the province gets 25mm or more and (\d+)% gets "
                     r"50mm or more;.*?Regions with the most area at 25mm or more \(typical member\): (.*?)\.(?: Heaviest hours \(rain of "
                     r"5mm per hour or more\) from (.*?) to (.*?) local, peaking around (\S+) local\.)?", ln)
        if m:
            k = int(m[1]) - 1
            regs = m[5].split(", ")[:3]
            b2.append(f"{lab(k)} heavy-rain footprint: {m[2].lower()}. About {m[3]}% of the province gets 25 mm or more and "
                      f"{m[4]}% gets 50 mm or more. Regions most covered: {', '.join(regs)}."
                      + (f" Heavy rain (5 mm per hour or more) runs from {m[6]} to {m[7]}, peaking around {m[8]}."
                         if m[6] else " No hour reaches 5 mm per hour over a meaningful area."))
    b2.append("HOUR-BY-HOUR SEQUENCE over the province (confidence = how many of the runs give that type; "
              "'at a time' = share of the province raining in a typical hour):")
    for ln in table.splitlines():
        m = re.match(r"\s+day(\d): (.*)", ln)
        if not m or "agreement" not in ln:
            continue
        k = int(m[1]) - 1
        segs = []
        for s in m[2].split("; typical wet area"):
            pass
        for seg in re.finditer(r"(\w{3} \d\d:\d\d-\d\d:\d\d) ([a-z ]+?) \(agreement (\d+)%; members: (.*?); typical wet area (\d+)%, "
                               r"heavy area ([\d.]+)%\)", m[2]):
            when, typ, ag, mem, wet, _hv = seg.groups()
            top = max(int(x.split()[0]) for x in mem.split(", "))
            dry = typ.strip() == "little or no rain" and int(ag) >= 80
            segs.append(f"{when} {typ.strip()} (confidence {CONF(int(ag))}: {top} of {nm} runs; rain over about {wet}% of "
                        f"the province at a time)" + (" [DRY WINDOW]" if dry else ""))
        b2.append(f"  {lab(k)}: " + "; ".join(segs))

    # ---- 3) where: tiers, hot-spot timing, 3-day totals, regions
    b3 = []
    t0 = init + dt.timedelta(hours=tz)
    for k, p in enumerate(P):
        tiers = [("100 mm or more LIKELY (half or more of the runs)", lambda r: r["per"][k][4] >= 50),
                 ("100 mm or more POSSIBLE (2 to 5 runs in 10)", lambda r: 20 <= r["per"][k][4] < 50),
                 ("50 mm or more LIKELY (half or more of the runs)", lambda r: r["per"][k][3] >= 50 and r["per"][k][4] < 20),
                 ("50 mm or more POSSIBLE (2 to 5 runs in 10)", lambda r: 20 <= r["per"][k][3] < 50 and r["per"][k][4] < 20)]
        b3.append(f"{lab(k)} canton tiers (canton-average rain; highest tier first):")
        used = 0
        for title, f in tiers:
            rows = sorted([r for r in cant if f(r)], key=lambda r: -r["per"][k][0])
            if not rows or used >= 2:
                continue
            used += 1
            items = []
            for r in rows[:3]:
                s = f"{r['name']} [{r['region']}] most likely {r0(r['per'][k][0])} mm, wet scenario {r0(r['per'][k][1])} mm"
                ser = (cser.get(r["id"]) or {}).get("r50")
                if ser and title.startswith("100") or (ser and rows.index(r) < 2):
                    w = [sum(ser[i:i + 6]) for i in range(p["h0"], p["h1"] - 5)]
                    if w and max(w) >= 5:
                        i = p["h0"] + w.index(max(w))
                        a, e = t0 + dt.timedelta(hours=i), t0 + dt.timedelta(hours=i + 6)
                        s += f", wettest 6 hours {a:%a %H:%M} to {e:%a %H:%M}"
                items.append(s)
            more = f" (and {len(rows) - 3} more)" if len(rows) > 3 else ""
            b3.append(f"  {title}: " + "; ".join(items) + more)
        if not used:
            top = max(cant, key=lambda r: r["per"][k][1])
            b3.append(f"  no canton reaches these tiers; largest wet scenario {top['name']} [{top['region']}] {r0(top['per'][k][1])} mm")
    tot = sorted(cant, key=lambda r: -r["per"][3][0])[:3]
    b3.append("LARGEST 3-PERIOD TOTALS (all three periods added): " + "; ".join(
        f"{r['name']} [{r['region']}] most likely {r0(r['per'][3][0])} mm, wet scenario {r0(r['per'][3][1])} mm" for r in tot))
    must = []
    b3.append("REGIONS:")
    for rg in REGIONS:
        rows = [r for r in cant if r["region"] == rg]
        if not rows:
            continue
        bits = []
        for k in range(3):
            dry = all(r["per"][k][0] < 10 for r in rows)
            hot = max(r["per"][k][3] for r in rows) >= 50
            if hot:
                must.append((rg, k, [r["name"] for r in rows]))
            top = max(rows, key=lambda r: r["per"][k][0])
            bits.append(f"{lab(k)} " + ("DRY (every canton most likely under 10 mm)" if dry else
                                       f"{'MUST MENTION, ' if hot else ''}wettest canton {top['name']} most likely {r0(top['per'][k][0])} mm"))
        b3.append(f"  {rg}: " + "; ".join(bits))

    # ---- 4) week ahead
    b4, per_model, days = [], {}, []
    on = False
    for ln in table.splitlines():
        if ln.startswith("GLOBAL ENSEMBLES"):
            on = True
            b4.append("GLOBAL ENSEMBLES, 7 days (five global models, about 200 runs; rain averaged over the 25 canton seats; "
                      "days run 07:00 to 07:00 Ecuador time):")
            continue
        if on and not ln.startswith(" "):
            on = False
        if not on:
            continue
        m = re.match(r"\s+(\w{3} \d+ \w{3}): grand ensemble median (\d+)mm p90 (\d+)mm; wettest seat (.*?) median (\d+)mm", ln)
        if m:
            days.append((m[1], int(m[2]), int(m[3])))
            n = len(days)
            b4.append(f"  {m[1]}: most likely {m[2]} mm, wet scenario {m[3]} mm; wettest city {m[4]} {m[5]} mm"
                      + (" [beyond day 5: trend only]" if n > 5 else ""))
        m = re.match(r"\s+(.*?) median by day: (.*)mm", ln)
        if m:
            per_model[m[1]] = [int(x) for x in m[2].split(" / ")]
    if days:
        wet = max(range(len(days)), key=lambda i: days[i][1])
        agree = [mn for mn, v in per_model.items() if len(v) == len(days) and max(range(len(v)), key=lambda i: v[i]) == wet]
        b4.append(f"WETTEST DAY of the week: {days[wet][0]}. {len(agree)} of {len(per_model)} models have it as their wettest day"
                  + (f" ({', '.join(agree)})" if agree else "") + ".")
        dry = min(range(len(days)), key=lambda i: days[i][1])
        b4.append(f"DRIEST DAY of the week: {days[dry][0]}.")
        first, last = sum(d[1] for d in days[:2]) / 2, sum(d[1] for d in days[-2:]) / 2
        b4.append("LATE-WEEK TREND (last two days against the first two): "
                  + ("wetter" if last > 1.25 * first else "drier" if last < 0.8 * first else "about the same") + ".")
        hi = max(per_model, key=lambda k: sum(per_model[k])); lo = min(per_model, key=lambda k: sum(per_model[k]))
        b4.append(f"Wettest model over the week: {hi}. Driest model: {lo}.")
    return head, {1: b1, 2: b2, 3: b3, 4: b4}, must, meta


def run(c, meta=None, cser=None, dump=False, write=True):
    head, blocks, must, meta = digest(c, meta, cser)
    # Small, narrow calls: Lumen cuts a request off at ~6 min, and a call asked to fit many facts into few words
    # reasons past that (2026-11-22: one call per section, then one per audience, both failed on sections 1-3).
    # Each call: (section, id, lines of the section's block it sees, bullets, words, instruction).
    B1, B2, B3 = blocks[1], blocks[2], blocks[3]
    riv = [i for i, x in enumerate(B1) if x.startswith("RIVERS")]
    cl = [i for i, x in enumerate(B1) if x.startswith("CANTONS BY LEVEL")][0]
    seq = [i for i, x in enumerate(B2) if x.startswith("HOUR-BY-HOUR")][0]
    tot = [i for i, x in enumerate(B3) if x.startswith("LARGEST 3-PERIOD")][0]
    pidx = [i for i, x in enumerate(B3) if "canton tiers" in x] + [tot]
    per3 = lambda k: B3[pidx[k]:pidx[k] + 2]
    # v2 (2026-11-22, "shorter by 50%"): one public bullet and ONE manager bullet per section.
    PUBTXT = "the bullet for the PUBLIC: one plain sentence, no jargon, at most one number"
    B1s = [re.sub(r"; \d+ above the 90th percentile of all days in their record", "", x) for x in B1
           if not x.strip().startswith("Guayas River at Guayaquil")]
    SUBS = [
        (1, "p", B1[:cl], 1, 25, PUBTXT + ". Say which days bring the most rain and whether it eases."),
        (1, "a", B1s, 1, 45, "for EMERGENCY MANAGERS, about the WETTEST period only: the province and basin most likely and "
                             "wet-scenario amounts, in how many of the 25 cantons the most likely amount reaches 50 mm and 100 mm, "
                             + ("and how many river reaches go above their highest flow of the past month (or that none does)."
                                if any("RRI" in x or "WRF-Hydro" in x for x in B1) else
                                "and how many river reaches are above the 2-year flood level (or that none is).")),
        (2, "p", B2, 1, 25, PUBTXT + ". Give the hours of the heaviest rain and the hours that are mostly dry."),
        (2, "a", B2, 1, 45, "for EMERGENCY MANAGERS: the heavy-rain hours of each of the first two periods (start to end and peak) "
                            "with the confidence word for that block, then the dry windows marked [DRY WINDOW]."),
        (3, "p", B3[:tot + 1], 1, 25, PUBTXT + ". Say which area gets the most rain and when."),
        (3, "a", per3(0) + [B3[tot]], 1, 45, "for EMERGENCY MANAGERS: the cantons of the FIRST tier listed (name the tier in plain "
                                             "words) with their most likely amounts and the wettest 6 hours of the first canton, "
                                             "then the single largest 3-day total with its wet scenario."),
        (4, "p", blocks[4], 1, 25, PUBTXT + ". Say whether the rain continues, eases or returns, and which day to watch."),
        (4, "a", blocks[4], 1, 35, "for EMERGENCY MANAGERS: the wettest day with its wet scenario, how many of the five models "
                                   "agree, and the late-week trend in a few words."),
    ]
    CALLS = [(k, w) for k, w, *_ in SUBS]
    SUB = {(k, w): rest for k, w, *rest in SUBS}
    data = {kw: head + "\n\n" + "\n".join(SUB[kw][0]) for kw in CALLS}
    prompt = lambda kw: (f"{data[kw]}\n\nYou are writing part of the section '{HEADS[kw[0]]}' of a four-section briefing. "
                         f"Write exactly {SUB[kw][1]} bullet line{'s' if SUB[kw][1] > 1 else ''} starting with '- ', at most "
                         f"{SUB[kw][2]} words in all, {SUB[kw][3]} Do not write the heading. Leave out anything that does not fit; "
                         "do not try to cover everything.\n")
    if dump:
        print(SYS + "".join(f"\n\n===== section {k}\n\n" + prompt(k) for k in CALLS)); return None
    cfg = env()
    words = {"north": "north", "center": "cent", "west": "west", "east (Andean foothills)": "east", "southwest": "southwest", "south": "south"}

    def missing(text):
        low = text.lower(); out = []
        for rg, k, cs in must:
            w = words[rg]
            hit = (re.search(rf"\b{w}", low) and not (rg == "south" and not re.search(r"\bsouth(?!west)", low))
                   and not (rg == "west" and not re.search(r"(?<!south)west", low))) or any(x.lower() in low for x in cs)
            if not hit:
                out.append(rg)
        return sorted(set(out))

    OUT.mkdir(parents=True, exist_ok=True)
    cfile = OUT / f".parts-{c}.json"
    cache = json.loads(cfile.read_text()) if cfile.exists() else {}

    def section(kw):
        k, w = kw
        usr = prompt(kw)
        need = SUB[kw][1]
        key = hashlib.sha1((SYS + usr).encode()).hexdigest()
        if key in cache:
            return cache[key]
        for _ in range(2):
            t0 = time.time()
            out = ask(cfg, SYS, usr, timeout=240)        # fail fast: Lumen 500s at ~6 min anyway; build.py falls back to v1
            bul = [ln for ln in out.splitlines() if ln.startswith("- ")][:need + 1]
            txt = "\n".join(bul)
            probs = ([] if len(bul) >= need else [f"need {need} bullet line(s)"]) + [x for x in check(txt, data[kw]) if not x.startswith("too short")]
            bad = r"\b(day ?[123]|period [abc]|median|p90)\b" if k == 1 else r"\b(day ?[123]|period [abc]|median|p90|percentile)\b"
            if re.search(bad, txt, re.I):
                probs.append("used a forbidden label (day 1 / Period A / median / p90 / percentile)")
            if len(txt.split()) > SUB[kw][2] + 8:
                probs.append(f"too long: at most {SUB[kw][2]} words")
            log(f"  section {k}{w}: {time.time() - t0:.0f} s, {len(txt.split())} words" + (f", problems: {'; '.join(probs)}" if probs else ""))
            if not probs:
                cache[key] = txt; cfile.write_text(json.dumps(cache))
                return txt
            usr = prompt(kw) + f"\nYour previous draft had these problems: {'; '.join(probs)}. Fix them.\n"
        raise RuntimeError(f"section {k}{w} failed validation: " + "; ".join(probs))

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(len(CALLS)) as ex:
        parts = dict(zip(CALLS, ex.map(section, CALLS)))
    order = lambda kw: "pacb".index(kw[1])
    got = {k: HEADS[k] + "\n" + "\n".join(parts[kw] for kw in sorted(CALLS, key=order) if kw[0] == k) for k in HEADS}
    en = "\n".join(got[k] for k in HEADS)
    en = re.sub(r"\s*\[[A-Z ]+\]", "", en)        # data markers such as [DRY WINDOW] must not reach the page
    es = ask(cfg, "", "TAREA: traducir. No respondas nada mas que la traduccion.\n"
               "Escribe en espanol claro y natural de Ecuador, para el publico y para gestores de riesgo: frases cortas, sin jerga. "
               "'most likely' = 'lo mas probable'; 'wet scenario' = 'escenario lluvioso'; 'likely' = 'probable'; "
               "'possible' = 'posible'; 'confidence high / moderate / low' = 'confianza alta / media / baja'; "
               "'Andean foothills' = 'estribaciones andinas'; 'late in the week' / 'late-week' = 'hacia el final de la semana' (nunca 'fin de semana'); 'runs' (del modelo) = 'corridas'. Horas en formato de 24 horas.\n"
               "Conserva el formato exacto: cada titulo numerado en su propia linea y cada vineta en su propia linea empezando con "
               "'- '. Sin otro markdown.\nConserva cada numero, unidad y nombre de canton exactamente igual.\n\nTEXTO A TRADUCIR:\n" + en)
    alltab = "\n".join(data.values())
    # WRF-Hydro river counts run into the thousands (2841 reaches); Spanish writes them "2.841". Only in the opt-in
    # WRF-Hydro mode, compare numbers with the thousands separator removed (production RRI mode: unchanged).
    es_n = re.sub(r"(?<=\d)[.\u00a0\u202f ](?=\d{3}(?!\d))", "", es) if wrfh_table(c, "") is not None else es
    bad = check(es_n, alltab, spanish=True)
    if sorted(NUM.findall(en)) != sorted(NUM.findall(es_n)):
        bad.append("Spanish and English carry different numbers")
    if bad:
        raise RuntimeError("Spanish briefing failed validation: " + "; ".join(bad)
                           + (f" (en {sorted(set(NUM.findall(en)) ^ set(NUM.findall(es_n)))})" if "different numbers" in "".join(bad) else ""))

    def split(t):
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
    if meta.get("preliminary") and len(en_s) == 4:      # staged publishing: said in code, never left to the model
        eta = dt.datetime.strptime(meta["final_eta"], "%Y-%m-%dT%H:%MZ") + dt.timedelta(hours=meta["tz_h"])
        n = len(meta["members"])
        en_s[0] += f"\n- Preliminary forecast from {n} model runs; the final version with every run is due about {eta:%H:%M} Ecuador time."
        es_s[0] += f"\n- Pronóstico preliminar con {n} corridas; la versión final con todas las corridas sale hacia las {eta:%H:%M}, hora de Ecuador."
    if len(en_s) != 4 or len(es_s) != 4:
        raise RuntimeError(f"layout: {len(en_s)} / {len(es_s)} sections")
    doc = {"cycle": c, "generated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), "members": len(meta["members"]),
           "en": en_s, "es": es_s, "format": "sections", "system": SYS, "prompts": {f"{k}{w}": prompt((k, w)) for k, w in CALLS}}
    if not write:
        return doc
    tmp = OUT / f".{c}.json.tmp"
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1)); os.chmod(tmp, 0o644); os.replace(tmp, OUT / f"{c}.json")
    return doc


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    c = args[0] if args else json.loads((DATA / "latest.json").read_text())["cycle"]
    d = run(c, dump="--dump" in sys.argv)
    if d:
        print("\n\n".join(d["en"])); print(); print("\n\n".join(d["es"]))
