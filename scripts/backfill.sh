#!/bin/bash
# One-off: build every 00/12Z cycle from 2026101500 to the newest, then publish once.
#SBATCH --job-name=tablero-bf
#SBATCH --partition=node
#SBATCH --nodes=1
#SBATCH --ntasks=2
#SBATCH --mem=12G
#SBATCH --time=04:00:00
#SBATCH --output=/data/keeling/a/snesbitt/python/tablero-guayas/logs/backfill-%j.out
umask 022
export PATH=/usr/local/bin:/usr/bin:/bin:${PATH:-}
cd /data/keeling/a/snesbitt/python/tablero-guayas || exit 1
export PYTHONNOUSERSITE=1
P=/data/NASA/a/snesbitt/mambaforge/envs/py3/bin/python
exec 9>/data/elnino-ec/a/snesbitt/tablero_guayas/.build.lock
flock -w 3600 9 || { echo "lock busy"; exit 1; }
c=2026101500
while [ "$c" -le 2026102800 ]; do
  $P scripts/build.py "$c" --force "$@" 2>&1 | grep -E "done|FAILED|Error|Traceback|summary failed" | sed "s/^/$c /"
  c=$(date -u -d "${c:0:4}-${c:4:2}-${c:6:2}T${c:8:2}:00:00Z + 12 hours" +%Y%m%d%H)
done
./scripts/deploy.sh
