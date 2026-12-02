#!/bin/bash
# TEST copy (web-test/ -> /tablero-guayas-test/, noindex). Publish the Tablero de Guayas: app shell from web/, data hardlinked from $DATA.
set -euo pipefail
umask 022
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="${TABLERO_DATA:-/data/elnino-ec/a/snesbitt/tablero_guayas}"
WEB=/data/elnino-ec/a/web
DEST="$WEB/tablero-guayas-test"
[ -f "$WEB/MOUNT-CHECK.txt" ] || { echo "web mount missing"; exit 1; }
case "$DEST" in "$WEB"/?*) ;; *) echo "refusing DEST=$DEST"; exit 1 ;; esac
[ -f "$ROOT/web-test/index.html" ] && [ -f "$DATA/data/latest.json" ] || { echo "source incomplete"; exit 1; }
mkdir -p "$DEST"
exec 9>"$DEST/.deploy.lock"; flock -w 600 9
EX=(--exclude '.htaccess' --exclude '*.bak*' --exclude '*.pre-*' --exclude '*~' --exclude '.tmp*' --exclude '.complete' --exclude '.deploy.lock')
rsync -a --delete --link-dest="$DATA/data" --chmod=D755,F644 "${EX[@]}" "$DATA/data/" "$DEST/data/" || [ $? -eq 23 ]
rsync -a --chmod=D755,F644 "${EX[@]}" --exclude 'data/' "$ROOT/web-test/" "$DEST/"
# cache-bust the app shell: browsers otherwise keep yesterday's app.js
V=$(date -u +%Y%m%d%H%M)
for f in "$DEST"/*.html; do
  sed -i -E "s#(src|href)=\"(app|obs|png|i18n|help|copyright|partners|ens10)\.js(\?v=[0-9]+)?\"#\1=\"\2.js?v=$V\"#g; s#href=\"illinois\.css(\?v=[0-9]+)?\"#href=\"illinois.css?v=$V\"#g" "$f"
done
# TEST: WRF-Hydrologic Model (RRI) rivers (scripts/rri_rivers.py, read-only on the /rri/ store), published under rri/
RT=/data/elnino-ec/a/snesbitt/tablero_guayas_test/rri
PYTHONNOUSERSITE=1 /data/NASA/a/snesbitt/mambaforge/envs/py3/bin/python "$ROOT/scripts/rri_rivers.py" \
  || echo "rri_rivers.py failed: the test site keeps GEOGLOWS everywhere"
[ -f "$RT/index.json" ] && rsync -a --delete --link-dest="$RT" --chmod=D755,F644 --exclude '.*' "$RT/" "$DEST/rri/"
# TEST: WRF soil moisture (scripts/soil_fields.py: SMOIS / MAXSMC of the WRF members), published under soil/; ensemble MEAN as center (2026-11-28)
ST=/data/elnino-ec/a/snesbitt/tablero_guayas_test/soil
TABLERO_SOIL_CENTER=mean PYTHONNOUSERSITE=1 timeout 900 /data/NASA/a/snesbitt/mambaforge/envs/py3/bin/python "$ROOT/scripts/soil_fields.py" \
  || echo "soil_fields.py failed: the soil product shows 'not available'"
[ -f "$ST/index.json" ] && rsync -a --delete --chmod=D755,F644 --exclude '.*' "$ST/" "$DEST/soil/"
# TEST: WRF-Hydro (experimental, wrfhydro/ops/products.py), published under wrfh/; built by the WRF-Hydro chain, only copied here
WT=/data/elnino-ec/a/snesbitt/tablero_guayas_test/wrfh
[ -f "$WT/index.json" ] && rsync -a --delete --link-dest="$WT" --chmod=D755,F644 --exclude '.*' --exclude '*.tmp*' "$WT/" "$DEST/wrfh/"   # no WRF-Hydro inundation on the tablero (Steve, 2026-11-28)
# TEST briefings (scripts/briefing_test.py): new prompts, shown beside the production briefing
BT=/data/elnino-ec/a/snesbitt/tablero_guayas_test/briefing
[ -d "$BT" ] && rsync -a --delete --chmod=D755,F644 --exclude '.*' "$BT/" "$DEST/briefing-test/"
cp -p "$DATA/data/summary.txt" "$DEST/summary.txt" 2>/dev/null; chmod 644 "$DEST/summary.txt"
echo "published $(cat "$DATA/data/latest.json") -> $DEST"
