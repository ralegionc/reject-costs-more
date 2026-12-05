#!/usr/bin/env bash
# Dump the database to ~/backups and keep the newest 14 dumps.
set -euo pipefail
cd "$(dirname "$0")/.."
out="$HOME/backups/rcm-$(date +%Y%m%d-%H%M).sql.gz"
docker compose exec -T db pg_dump -U rcm -d rcm | gzip > "$out"
ls -1t "$HOME"/backups/rcm-*.sql.gz | tail -n +15 | xargs -r rm --
echo "$(date -Is) wrote $out"
