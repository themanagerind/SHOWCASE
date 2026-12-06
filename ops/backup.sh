#!/bin/sh
# Daily Postgres backup (audit P12-01). Runs in the `backup` container of docker-compose.yml.
# - pg_dump custom format (compressed), written to a temp file and renamed only when complete
# - every dump is checked with pg_restore --list before it counts
# - keeps BACKUP_KEEP_DAYS days (default 14); /backups/LAST_OK holds the time of the last good backup
# - BACKUP_ONCE=1 makes one backup and exits (manual run / tests)
# Connection comes from PGHOST, PGUSER, PGPASSWORD, PGDATABASE. Restore steps: docs/BACKUP_RESTORE.md
set -u
DIR=${BACKUP_DIR:-/backups}
KEEP=${BACKUP_KEEP_DAYS:-14}
EVERY=${BACKUP_EVERY_SECONDS:-86400}
mkdir -p "$DIR"

backup_once() {
  name="showcase-$(date -u +%Y%m%d-%H%M%S).dump"
  tmp="$DIR/.$name.part"
  if pg_dump --format=custom --no-owner --file="$tmp" && pg_restore --list "$tmp" >/dev/null; then
    mv "$tmp" "$DIR/$name"
    date -u +%Y-%m-%dT%H:%M:%SZ > "$DIR/LAST_OK"
    echo "backup ok: $name ($(wc -c < "$DIR/$name") bytes)"
    find "$DIR" -maxdepth 1 -name 'showcase-*.dump' -mtime +"$KEEP" -print -delete
    return 0
  fi
  rm -f "$tmp"
  echo "BACKUP FAILED at $(date -u +%Y-%m-%dT%H:%M:%SZ)" >&2
  return 1
}

if [ "${BACKUP_ONCE:-0}" = "1" ]; then
  backup_once
  exit $?
fi
while true; do
  backup_once || true
  sleep "$EVERY"
done
