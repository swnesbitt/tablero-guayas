#!/bin/bash
# Build the newest cycle if anything changed, then publish.  Hourly from cron.
#SBATCH --job-name=tablero
#SBATCH --partition=node
#SBATCH --nodes=1
#SBATCH --ntasks=2
#SBATCH --mem=8G
#SBATCH --time=00:45:00
#SBATCH --output=/data/keeling/a/snesbitt/python/tablero-guayas/logs/cycle-%j.out
umask 022
export PATH=/usr/local/bin:/usr/bin:/bin:${PATH:-}
cd /data/keeling/a/snesbitt/python/tablero-guayas || exit 1
export PYTHONNOUSERSITE=1
P=/data/NASA/a/snesbitt/mambaforge/envs/py3/bin/python
exec 9>/data/elnino-ec/a/snesbitt/tablero_guayas/.build.lock
flock -w 1800 9 || { echo "lock busy"; exit 1; }
out=$($P scripts/build.py "$@" 2>&1); rc=$?
echo "$out"
[ $rc -eq 0 ] || exit $rc
if echo "$out" | grep -q ": done ("; then
  # Instagram images + caption for the new cycle, held for approval (social/post.json: pending)
  $P scripts/social.py || echo "social images FAILED (not fatal)"
  ./scripts/deploy.sh
fi
find logs -name 'cycle-*.out' -mtime +7 -delete
