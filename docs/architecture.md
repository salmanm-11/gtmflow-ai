# Architecture

```mermaid
flowchart LR
  Browser[React app] -->|HTTPS, session cookie| Web[Nginx or Vercel]
  Web --> API[FastAPI]
  Hooks[HubSpot and lead webhooks] -->|signed| API
  API --> PG[(PostgreSQL)]
  API -->|after commit| Redis[(Redis)]
  Beat[Celery Beat] -->|every minute| Redis
  Redis --> Worker[Celery workers]
  Worker --> PG
  Worker --> Gemini[Google Gemini]
  Worker --> HubSpot[HubSpot CRM]
  Worker --> Slack[Slack webhook]
```

PostgreSQL is the source of truth. Redis carries tasks, AI response caches and login limits. If Redis is lost, no business data is lost.

## Layers

| Folder | Responsibility |
|---|---|
| `app/api` | HTTP: input, permissions, status codes |
| `app/services` | Business rules: scoring, routing, signals, CRM sync, AI use cases |
| `app/pipelines` | Extract, transform, load |
| `app/agents` | LangGraph research agent |
| `app/workflows` | Automation engine, with a fixed list of triggers, conditions and actions |
| `app/workers` | Task registry, retries, dead letters, scheduler |
| `app/integrations` | Gemini, HubSpot and Slack clients, plus their simulated versions |
| `app/repositories` | SQL for dashboards and analytics |

## How a request becomes background work

1. The API changes data and calls `enqueue(db, task, ...)`.
2. The task waits in the database session. A rollback discards it.
3. After the commit, the task goes to Celery. If Redis is down, it is stored as a dead letter instead of being lost.
4. The worker claims the row by changing `queued` to `running` in one statement. A second delivery finds nothing to claim.

There is one gap: a crash between the commit and step 3. The "Recover stale work" job covers it for pipelines and workflow runs by requeueing anything that has been queued for more than 10 minutes.

## Run modes

| `TASK_MODE` | Use |
|---|---|
| `celery` | Separate workers and scheduler (Docker Compose, normal production) |
| `inline` | Threads inside the API process, for one small service |
| `eager` | Immediate, for tests |

## Demo and live mode

Live keys are used only when `APP_MODE=live` and the workspace slug equals `LIVE_WORKSPACE_SLUG`. Every other workspace gets simulated Gemini, a mock CRM and local Slack history, all labelled in the interface. This stops a visitor who registers on a public deployment from spending the owner's API budget.

## Security

- Passwords use Argon2. Session tokens are random, and only their hash is stored.
- Browser sessions use an HttpOnly cookie, and write requests need an extra header, which blocks cross-site requests.
- Every query is limited to the current workspace. Tests check that other workspaces get 404.
- Four roles map to named permissions that the API checks.
- REST sources must use https and resolve to public addresses. This blocks requests to internal systems. The check happens before the connection, so a hostile DNS server could still change its answer in between; restrict outgoing traffic on the network for full protection.
- Webhooks need a valid signature and a timestamp no more than 5 minutes old.
- Logs and stored errors go through a redaction step.

## Growing to 10x

At 10 times the demo data (10,000 leads) the measured dashboard takes about 73 ms. See [benchmarks](benchmarks.md). Beyond that, these limits would appear roughly in this order:

| Bottleneck | Change |
|---|---|
| Dashboard queries read raw rows | Daily summary tables or materialized views |
| One API process is limited by Python CPU time | More API processes or instances; sessions are in PostgreSQL, so any instance can serve any user |
| Large imports hold one transaction | Staging table with `COPY`, then load in partitions |
| Imports store their rows in the run record | Object storage, with only a reference in the run |
| Slow AI calls block scoring tasks | Separate Celery queues for AI and data work |
| `ILIKE '%text%'` searches scan the workspace | `pg_trgm` index or a search service |
| Many workers use many connections | PgBouncer |
| Activity and score history grow without limit | Partition by month and archive |
