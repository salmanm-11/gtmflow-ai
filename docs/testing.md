# Testing

| Check | Result on 25 December 2026 |
|---|---|
| Backend tests | 229 passed |
| Backend coverage | 96.7% (the build fails below 80%) |
| End-to-end tests in a browser | 10 passed against the Docker Compose stack |
| Ruff, mypy, ESLint, TypeScript | no errors |
| `pip-audit`, `npm audit` | no known vulnerabilities |

```bash
make test-backend    # lint, types, tests, coverage
make test-frontend   # types, lint, build
make e2e             # needs "make up" first
```

Backend tests use real PostgreSQL and Redis, with one database for each test process. Outside services are replaced at the HTTP level, so the Gemini, HubSpot and Slack clients themselves are tested.

## Failure cases with tests

Gemini unavailable, invalid or over budget; HubSpot rate limits and authentication errors; invalid CSV files; repeated imports; wrong or old webhook signatures; repeated webhook events; database failure during a load; failed and unavailable workers; missing credentials; access to another workspace.

## Not tested

No test calls the real Gemini, HubSpot or Slack services, because that needs private keys. Check a live connection with "Test connection" in the app first.
