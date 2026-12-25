# Troubleshooting

| Problem | What to do |
|---|---|
| `port is already allocated` | Set `WEB_PORT` or `API_PORT` in `.env` |
| `setup` failed | `docker compose logs setup` shows the migration error |
| Password error for PostgreSQL after changing `.env` | The database keeps its first password. Change it back, or delete the volume with `docker compose down -v`, which deletes all local data |
| Runs stay "Queued" | `docker compose ps` should list a healthy `worker` |
| Demo data looks old | `make reset-demo` recreates only the demo workspace |
| Gemini still says "Simulated" | Live mode needs `APP_MODE=live`, a key and your workspace slug in `LIVE_WORKSPACE_SLUG` |
| Gemini fails on the free tier | Set `GEMINI_GROUNDING=false` |
| "Monthly AI budget" message | Raise `GEMINI_MONTHLY_BUDGET_USD` or wait for the next month |
| Too many sign-in attempts | Wait one minute |
| `make` is missing on Windows | Run the commands from the `Makefile` directly |

Every error response and log line has a request ID. Search for it with `docker compose logs backend | grep REQUEST_ID`. Failed background tasks appear under Monitoring, where an administrator or manager can run them again.
