# GTMFlow AI

**Sales automation and data engineering platform.** GTMFlow AI imports and cleans leads, researches companies with Google Gemini, scores and routes prospects, keeps a CRM in sync and prepares outreach for a person to approve.

**[Open the live demo](https://gtmflow-ai.vercel.app)** and choose **Explore the demo workspace**. No account is needed.

![Dashboard](docs/images/dashboard.png)

> All companies and people in the screenshots are fictional. Without API keys the app runs in demo mode: AI answers, CRM and Slack are simulated and labelled as such.

## The problem

Sales teams lose time copying leads between tools, fixing duplicates, researching companies and deciding who to call first. GTMFlow AI puts that work in one place:

| Problem | Solution |
|---|---|
| Messy, duplicate lead data | Pipelines that validate, standardize and match records |
| Slow account research | A research agent that separates sourced facts from guesses |
| Unclear priorities | A 0 to 100 score with a reason for every point |
| Slow lead handover | Routing by owner, territory, industry and workload |
| Disconnected CRM | Two-way sync with conflict rules and retry |
| Repetitive steps | An automation builder with triggers, conditions and actions |
| Hidden failures | Run history, failed-task recovery and alerts |

## Screenshots

| Agent waiting for approval | Lead score with reasons |
|---|---|
| ![Agent](docs/images/agent.png) | ![Score](docs/images/lead-score.png) |
| **Sales pipeline** | **Automation builder** |
| ![Pipeline](docs/images/pipeline.png) | ![Automations](docs/images/automation-builder.png) |
| **Data pipelines** | **Dark mode** |
| ![Data pipelines](docs/images/data-pipelines.png) | ![Dark mode](docs/images/dashboard-dark.png) |

## Quick start

You need Docker with Compose.

```bash
docker compose up --build
```

Open <http://localhost:3080> and sign in with `admin@northwind.example.com` and the password `GtmFlow-demo-2026`. The first start creates 1,000 leads, 250 accounts and 90 days of history.

Other demo users have the same password: `manager@`, `jordan@`, `taylor@`, `casey@`, `riley@` and `morgan@northwind.example.com`. They show how roles limit access.

Try this:

1. Import `data/sample_leads_messy.csv` on the Leads page and look at the rejected rows.
2. Run the AI Research Agent on a lead with a high score, then approve the result.
3. Move a deal on the Sales Pipeline page.
4. Open Monitoring to see the runs you just created.

## Technology

| Area | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Data | PostgreSQL, Redis, Pandas, RapidFuzz |
| AI | Google Gemini (`google-genai`), LangGraph |
| Background work | Celery, Celery Beat |
| Frontend | React, TypeScript, Vite, Tailwind CSS, shadcn/ui style components, TanStack Query, Recharts |
| Quality | Pytest, Playwright, Ruff, mypy, ESLint, GitHub Actions |

## How it works

```mermaid
flowchart LR
  Browser[React app] --> API[FastAPI]
  Hooks[Signed webhooks] --> API
  API --> PG[(PostgreSQL)]
  API --> Redis[(Redis)]
  Redis --> Worker[Celery workers]
  Beat[Celery Beat] --> Redis
  Worker --> PG
  Worker --> Ext[Gemini, HubSpot, Slack]
```

```mermaid
flowchart LR
  A[Extract] --> B[Normalize and validate] --> C[Match duplicates] --> D[Upsert] --> E[Score] --> F[Route] --> G[Automations]
  B -->|with reason| R[Rejected rows]
```

```mermaid
flowchart LR
  A[Validate] --> B[Enrich] --> C[Research] --> D[Signals] --> E[Fit] --> F[Score] --> G[Outreach] --> H[Quality check] --> I{Approval} --> J[CRM] --> K[Notify]
```

```mermaid
erDiagram
  WORKSPACES ||--o{ ACCOUNTS : has
  ACCOUNTS ||--o{ CONTACTS : employs
  ACCOUNTS ||--o{ LEADS : has
  ACCOUNTS ||--o{ OPPORTUNITIES : has
  ACCOUNTS ||--o{ BUYING_SIGNALS : shows
  LEADS ||--o{ LEAD_SCORES : history
  LEADS ||--o{ AI_RESEARCH_REPORTS : has
  LEADS ||--o{ OUTREACH_DRAFTS : has
  LEADS ||--o{ WORKFLOW_EXECUTIONS : runs
  DATA_SOURCES ||--o{ PIPELINE_RUNS : runs
```

The documentation has the [complete database diagram](docs/database-schema.md).

## Reliability

- **Duplicates:** normalized emails and domains with unique constraints, plus fuzzy name matching within a company.
- **Rate limits:** retries with exponential backoff and jitter that respect `Retry-After`.
- **Failures:** finished steps are saved, so a retry continues where the run stopped. Tasks that keep failing are stored and can be run again.
- **AI output:** checked against a schema, sources and fixed claim rules. A person approves before anything reaches the CRM. The app never sends email.

## Configuration

Demo mode needs no configuration. For real integrations, copy `.env.example` to `.env` and set `APP_MODE=live`, `LIVE_WORKSPACE_SLUG` and the keys for Gemini, HubSpot or Slack. Only that one workspace can use them.

## API

Swagger UI is at <http://localhost:3080/docs>. See the [API guide](docs/api-documentation.md) for examples.

```bash
curl -s http://localhost:3080/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@northwind.example.com","password":"GtmFlow-demo-2026"}'
```

## Tests and benchmarks

230 backend tests with 96.7% coverage and 10 browser tests passed on 25 December 2026. The browser tests were also run against the live demo.

| Measured on a Ryzen 7 7435HS laptop with Docker | Result |
|---|---|
| Import 10,000 rows | 7.4 s |
| Import the same file again | 4.6 s, 0 new leads |
| Score 9,300 leads | 5.2 s |
| Lead list API, 10 concurrent clients | 108 ms average, 133 ms P95 |
| 100 workflows at the same time, simulated AI | 4.3 s, 100% succeeded |

See the [complete results](docs/benchmarks.md) and [testing guide](docs/testing.md).

```bash
make test        # backend and frontend checks
make e2e         # browser tests
make benchmark   # measure your machine
make logs        # follow the logs
make down        # stop
```

## Limitations

- The real Gemini, HubSpot and Slack connections have been tested only with simulated responses.
- One deployment supports one live workspace.
- There is no email verification or password reset by email.
- Totals are shown per currency, without conversion.

## Next steps

Encrypted credentials for each workspace, summary tables for large dashboards, separate queues for AI and data tasks, and scoring weights learned from closed deals.

## Documentation

[Architecture](docs/architecture.md) · [Database](docs/database-schema.md) · [API](docs/api-documentation.md) · [AI agent](docs/ai-agent-workflow.md) · [Data pipeline](docs/data-pipeline.md) · [Deployment](docs/deployment.md) · [Testing](docs/testing.md) · [Benchmarks](docs/benchmarks.md) · [Engineering decisions](docs/engineering-decisions.md) · [Troubleshooting](docs/troubleshooting.md)

## License

[MIT](LICENSE)
