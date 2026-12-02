#!/usr/bin/env python
"""Test-site wrapper: python scripts/briefing_test.py [cycle] [--dump] -> tablero_guayas_test/briefing/<cycle>.json
(published by deploy_test.sh as briefing-test/).  The prompts live in briefing2.py, which production also uses;
edit a copy here to try new wording.  v1 (long form) is briefing_test.py.bak.v1."""
import json, os, sys
os.environ.setdefault("TABLERO_RIVERS", "rri")      # test site: river lines from WRF-RRI Hydro again (2026-11-29: WRF-Hydro only as a grey line on the hydrographs)
import briefing2 as B2
if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    c = args[0] if args else json.loads((B2.DATA / "latest.json").read_text())["cycle"]
    d = B2.run(c, dump="--dump" in sys.argv)
    if d:
        print("\n\n".join(d["en"])); print(); print("\n\n".join(d["es"]))
