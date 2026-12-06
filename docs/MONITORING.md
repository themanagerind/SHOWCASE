# Monitoring and alerts (audit P12-02)

## What the app reports

| URL | Checks | Used by |
|---|---|---|
| `/health` | the API process answers | load balancer |
| `/health/ready` | Postgres + Redis | Docker healthcheck (`docker compose ps` shows healthy / unhealthy) |
| `/health/full` | Postgres + Redis + background jobs + daily backup | an outside uptime monitor (below) |

`/health/full` answers **200** with `"status":"ok"` when everything works, otherwise **503** and the part that
is wrong: `"jobs":"down"` / `"stale"` = the scheduler or worker stopped (bookings would not expire, plans would not
renew); `"backup":"stale"` = no good backup for 26 hours; `"db"` / `"redis":"down"`. No error text or secrets are
shown. Every container also restarts by itself after a crash or reboot (`restart: unless-stopped`).

## Set up alerts (once, about 10 minutes, free)

This needs the app on a server with a public address (it cannot watch a laptop).

1. Make a free account at an uptime service (for example UptimeRobot or Better Stack).
2. Add a monitor: type **HTTP(s) – keyword**, URL `https://<your API domain>/health/full`,
   keyword `"status":"ok"` (alert when the keyword is missing), check every **5 minutes**.
3. Add your phone (SMS/app push) and email as alert contacts.
4. Test it: `docker compose stop worker beat` on the server. In about 15 minutes the monitor should alert
   (`jobs: stale`). Start them again with `docker compose up -d`.

## Look at problems

```powershell
docker compose ps                     # which container is unhealthy or restarting
docker compose logs --tail 50 api     # API errors (logs never contain GPS or phone numbers)
docker compose logs --tail 50 worker  # background jobs
docker compose logs --tail 20 backup  # daily backup
```
