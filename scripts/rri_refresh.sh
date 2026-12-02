#!/bin/bash
# Republish only the Tablero de Guayas RRI views (rri/ subtree) after an RRI member finishes.
# Launched in the background by rri_ops.py step_products (after the /rri/ viewer export + deploy), exit code ignored.
# Never touches other tablero files; never fails or waits on RRI (own lock, timeouts, always exit 0).
umask 022
export PATH=/usr/local/bin:/usr/bin:/bin PYTHONNOUSERSITE=1
ROOT=/data/keeling/a/snesbitt/python/tablero-guayas
DATA=/data/elnino-ec/a/snesbitt/tablero_guayas
export TABLERO_RRI_OUT="$DATA/rri"
WEB=/data/elnino-ec/a/web
DEST="$WEB/tablero-guayas"
P=/data/NASA/a/snesbitt/mambaforge/envs/py3/bin/python
LOG="$ROOT/logs/rri_refresh.log"
mkdir -p "$ROOT/logs"
{
  echo "$(date -u +%FT%TZ) start${1:+ ($*)}"
  [ -f "$WEB/MOUNT-CHECK.txt" ] && [ -d "$DEST" ] || { echo "web mount or $DEST missing"; exit 0; }
  # 1. build (builder lock, shared with deploy.sh; released before the publish lock so the two never deadlock)
  (
    flock -w 300 8 || { echo "builder lock busy"; exit 1; }
    timeout 600 "$P" "$ROOT/scripts/rri_rivers.py"
  ) 8>"$DATA/.rri_refresh.lock" || echo "rri_rivers.py failed or timed out (rc $?)"
  [ -f "$TABLERO_RRI_OUT/index.json" ] || { echo "no rri store"; exit 0; }
  # 2. publish rri/ only, under deploy.sh's own lock
  (
    flock -w 600 9 || { echo "deploy lock busy"; exit 1; }
    timeout 600 rsync -a --delete --link-dest="$TABLERO_RRI_OUT" --chmod=D755,F644 --exclude '.*' \
      "$TABLERO_RRI_OUT/" "$DEST/rri/"
  ) 9>"$DEST/.deploy.lock" || echo "rsync failed (rc $?)"
  echo "$(date -u +%FT%TZ) done"
} >>"$LOG" 2>&1
exit 0
