# Deployment

## Option A: Vercel, with Neon

`vercel.json` deploys the frontend and API as one Vercel project. Serverless functions stop after each response, so background work finishes inside the request that starts it (`TASK_MODE=eager`), and Vercel calls `/api/v1/cron` once a day for scheduled jobs. The app applies its other production settings by itself when it runs on Vercel.

1. On [Vercel](https://vercel.com), import this repository. Keep the root directory at the repository root and choose the **Services** framework preset.
2. Provide `DATABASE_URL`: connect a Neon database under Storage, or add the connection string yourself. The region in `vercel.json` is Washington, D.C. (`iad1`); change it if your database is not in the eastern US.
3. Optional: add `CRON_SECRET`, a random value. Without it the daily jobs are refused.
4. Deploy. The build applies migrations and creates the demo data.

Redis is not needed: the cache is off, and rate limits are counted separately in each running function.

Limits: schedules run once a day on the free plan, uploads are limited to 4 MB, and Vercel Services is a beta feature. `SECRET_KEY` is derived from `DATABASE_URL` unless you set it, so changing the database password then also changes the lead webhook secrets. Preview deployments use the same database if they get the same `DATABASE_URL`.

## Option B: one container on Render, database on Neon

The root `Dockerfile` serves the API and frontend, and runs background tasks in the same process. In a local test with a 512 MB limit it used about 160 MB after startup.

1. Create a project on [Neon](https://neon.com) and copy the connection string. The app switches a pooled Neon address to the direct one, because the pooler does not accept its timeout settings.
2. On [Render](https://render.com), choose New > Blueprint and select this repository. `render.yaml` creates the web service and Redis.
3. Paste the connection string as `DATABASE_URL`. If your database is not in Singapore, first change `region` in `render.yaml` to the closest one.
4. Open the service address after the health check passes. Migrations and demo data are applied at startup.

Limits of the free plans, checked in December 2026 (they can change):

- Render stops a free service after 15 minutes without visitors. The next visit takes about a minute, and scheduled jobs do not run in between.
- Render's free PostgreSQL expires after 30 days, which is why this guide uses Neon.
- Neon's free plan includes 1 GB of storage and 100 compute hours a month for each project. The scheduler queries the database every minute, so a service that never sleeps would use that up. Move to a paid database if you keep the service awake.
- Free Redis on Render keeps nothing after a restart. Queued tasks do not depend on it in this mode.

## Option C: workers and managed services

| Part | Host | Start command |
|---|---|---|
| Frontend | from `frontend/Dockerfile`, or any static host | build `npm run build`, output `dist` |
| API | Railway or Render, from `backend/Dockerfile` | the image default |
| Worker | same image | `celery -A app.workers.celery_app worker --concurrency 4` |
| Scheduler | same image, exactly one | `celery -A app.workers.celery_app beat --schedule /tmp/beat` |
| Database | Neon or another managed PostgreSQL | |
| Redis | a managed Redis that allows blocking commands and `noeviction` | |

1. Run `python -m app.cli migrate` as the release or pre-deploy command. Add `seed` once if you want demo data.
2. Forward `/api` from the frontend host to the API, as `frontend/nginx.conf.template` does. Then the browser sees one site, cookies work and CORS is not needed.
3. Set the variables below on the API, worker and scheduler.

Background workers and always-on services usually need a paid plan. Plan about 512 MB for the API and 1 GB for a worker with 4 processes. In local tests they used about 200 MB and 450 MB.

## Variables

| Variable | Production value |
|---|---|
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | random, at least 32 characters; changing it also changes the lead webhook secrets |
| `DATABASE_URL`, `REDIS_URL` | from the providers |
| `TASK_MODE` | `celery`, `inline` for one container, or `eager` for serverless functions |
| `COOKIE_SECURE` | `true` |
| `FRONTEND_URL`, `PUBLIC_API_URL` | the public https addresses |
| `CORS_ORIGINS` | only when the browser calls the API on another domain |
| `ALLOW_REGISTRATION` | `false` to stop new sign-ups |
| `FORWARDED_ALLOW_IPS` | address of the proxy, or `*` if only the proxy can reach the app |
| `CRON_SECRET` | random, protects `/api/v1/cron` on hosts without a scheduler |
| `METRICS_TOKEN` | random, protects `/metrics` |

Real integrations also need `APP_MODE=live`, `LIVE_WORKSPACE_SLUG` and the provider keys. See `.env.example`.

The demo passwords are public. Do not keep real data in the demo workspace, and never set it as the live workspace.

## Health checks

Use `/health/ready` for traffic and `/health` for restarts.

## Problems

| Symptom | Cause |
|---|---|
| The app stops with a `SECRET_KEY` message | The key is missing or too short for production |
| Sign-in works, but the next request returns 401 | `COOKIE_SECURE=true` on http, or the API is on another domain without the rewrite |
| Runs stay "Queued" | No worker, or it uses a different `REDIS_URL` |
| Scheduled jobs do not run | The scheduler is missing, or the free service is asleep |
| HubSpot webhooks return 401 | `PUBLIC_API_URL` is not exactly the address configured in HubSpot |
| `unsupported startup parameter` | A pooled database address was used; use the direct one |
