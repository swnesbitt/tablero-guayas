#!/bin/bash
# Publish the Tablero de Guayas: app shell from web/, data hardlinked from $DATA.
set -euo pipefail
umask 022
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="${TABLERO_DATA:-/data/elnino-ec/a/snesbitt/tablero_guayas}"
WEB=/data/elnino-ec/a/web
DEST="$WEB/tablero-guayas"
[ -f "$WEB/MOUNT-CHECK.txt" ] || { echo "web mount missing"; exit 1; }
case "$DEST" in "$WEB"/?*) ;; *) echo "refusing DEST=$DEST"; exit 1 ;; esac
[ -f "$ROOT/web/index.html" ] && [ -f "$DATA/data/latest.json" ] || { echo "source incomplete"; exit 1; }
mkdir -p "$DEST"
exec 9>"$DEST/.deploy.lock"; flock -w 600 9
EX=(--exclude '.htaccess' --exclude '*.bak*' --exclude '*.pre-*' --exclude '*~' --exclude '.tmp*' --exclude '.complete' --exclude '.deploy.lock')
rsync -a --delete --link-dest="$DATA/data" --chmod=D755,F644 "${EX[@]}" "$DATA/data/" "$DEST/data/" || [ $? -eq 23 ]
rsync -a --chmod=D755,F644 "${EX[@]}" --exclude 'data/' "$ROOT/web/" "$DEST/"
# cache-bust the app shell: browsers otherwise keep yesterday's app.js
V=$(date -u +%Y%m%d%H%M)
for f in "$DEST"/*.html; do
  sed -i -E "s#(src|href)=\"(app|obs|png|i18n|help|copyright|partners|ens10)\.js(\?v=[0-9]+)?\"#\1=\"\2.js?v=$V\"#g; s#href=\"illinois\.css(\?v=[0-9]+)?\"#href=\"illinois.css?v=$V\"#g" "$f"
done
cp -p "$DATA/data/summary.txt" "$DEST/summary.txt" 2>/dev/null; chmod 644 "$DEST/summary.txt"
echo "published $(cat "$DATA/data/latest.json") -> $DEST"
