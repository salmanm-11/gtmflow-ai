# Data pipeline

```mermaid
flowchart LR
  S[CSV, JSON, REST, webhook, synthetic feed] --> X[Extract]
  X --> N[Normalize and validate]
  N -->|invalid| R[(pipeline_errors)]
  N --> D[Match duplicates]
  D -->|duplicate| R
  D --> L[Upsert accounts, then leads]
  L --> P[(PostgreSQL)]
  P --> Q[Score, route, run automations]
```

HubSpot sync is also shown as a pipeline run, but uses its own engine, described below.

**Extract.** REST sources follow `next` links on the same host and ask only for records changed since the last successful run. Files are limited to 10 MB and 50,000 rows.

**Transform.** Column names such as "Company", "organisation" or "company_name" map to one schema. Emails, phone numbers, domains, countries, industries and company sizes are standardized. Each record gets a data quality score from 0 to 100. Rejected rows are kept with the reason and shown in the interface.

**Load.** Rows are written in batches with `INSERT ... ON CONFLICT`. An import never replaces a value with an empty one. One transaction covers the whole load, so a failure leaves nothing half-imported.

## Duplicate prevention

| Step | Rule |
|---|---|
| Same email | After normalization, enforced by a unique constraint |
| Same company | Website domain first, then the company name without endings such as "Inc." |
| Similar person | Full names at the same company with a similarity of at least 92 out of 100 |

Fuzzy matching compares people only within one company. This keeps the work close to linear instead of comparing every row with every other row. Similar names are reported as possible duplicates and are not merged automatically.

## Safe repeats

- Importing a file again changes nothing. In the [benchmark](benchmarks.md), a second import of 10,000 rows inserted 0 leads.
- An `Idempotency-Key` header makes a repeated upload return the first run.
- Two workers cannot run the same pipeline run, because claiming it is one atomic update.

## CRM synchronization

1. **Pull:** read companies, contacts and deals changed since the saved cursor. The cursor moves only after an object type was read completely.
2. **Match:** use the saved CRM ID first, then domain or email.
3. **Conflicts:** when both sides changed, the workspace setting decides: most recent, CRM or GTMFlow wins. The result is logged.
4. **Push:** send only records whose content changed, and only if automatic writes are on. Otherwise each write needs a person's approval.
5. **Errors:** a bad record is logged and skipped. An authentication failure or outage stops the run. Failed records can be retried on the CRM page.

## Try it

`data/sample_leads_messy.csv` has 20 rows with typical problems: 15 are loaded, 2 are duplicates and 3 are rejected. `sample_leads_1000.csv` and `sample_leads.json` are clean. All of it is fictional.
