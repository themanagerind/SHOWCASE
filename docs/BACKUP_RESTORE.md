# Database backups and restore (audit P12-01)

The `backup` service in `docker-compose.yml` backs up the whole database **once a day** (and once right after it
starts). Each backup is checked (`pg_restore --list`) before it counts. Backups older than 14 days
(`BACKUP_KEEP_DAYS`) are deleted automatically.

Backups contain personal data (names, phone numbers, wallets). Keep the folder private and never commit it
(`.gitignore` already blocks `backups/` and `*.dump`).

## Where the backups are

By default they go to the `backups` folder next to `docker-compose.yml`. To keep a copy **off this computer**, set
this in `.env` to a folder that OneDrive or Google Drive syncs, then run `docker compose up -d`:

```
BACKUP_HOST_DIR=C:/Users/<you>/OneDrive/showcase-backups
```

On a Linux server, copy the folder to another place every day (for example with `rclone` to cloud storage).

## Check that backups are running (Windows PowerShell)

```powershell
docker compose logs --tail 20 backup      # should say "backup ok: showcase-YYYYMMDD-HHMMSS.dump"
dir backups                               # the .dump files, and LAST_OK with the time of the last good backup
```

`BACKUP FAILED` in the log means no new backup that day. The monitoring check can watch `LAST_OK`.

## Make a backup right now

```powershell
docker compose run --rm -e BACKUP_ONCE=1 backup
```

## Restore a backup (replaces ALL current data)

Only do this when the data is lost or broken. Make a fresh backup first if the database still works.

```powershell
# 1. Stop everything that writes to the database
docker compose stop web api worker beat

# 2. Empty the database
docker compose exec db sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'

# 3. Load the backup you choose (use the real file name from `dir backups`)
docker compose cp backups/showcase-20261206-030000.dump db:/tmp/restore.dump
docker compose exec db sh -c 'pg_restore --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB" /tmp/restore.dump'

# 4. Start again (the api re-applies migrations and the limited app login automatically)
docker compose up -d
```

Then open the app, log in, and check a shop page and a wallet.

## Restore drill (once a month)

Restore the newest backup into a **separate** database and compare a few counts, without touching live data:

```powershell
docker compose cp backups/<newest>.dump db:/tmp/drill.dump
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" drill && pg_restore --no-owner -U "$POSTGRES_USER" -d drill /tmp/drill.dump && psql -U "$POSTGRES_USER" -d drill -c "select count(*) from users" && dropdb -U "$POSTGRES_USER" drill'
```

Last drill: 2026-12-06 on the QA copy: users 31/31, wallet_ledger 42/42, bookings 34/34, products 12/12,
shop_photos 5/5 (identical).
