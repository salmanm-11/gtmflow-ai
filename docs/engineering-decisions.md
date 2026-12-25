# Engineering decisions

| Decision | Why | Cost |
|---|---|---|
| Synchronous SQLAlchemy | The API and Celery share one set of services. Most time is spent in short queries, which FastAPI runs in threads. Asyncio is used for webhooks and parallel health checks | Fewer simultaneous connections per process than a fully async app |
| PostgreSQL for almost everything | Constraints, locks, JSON and agent checkpoints in one place, with one backup | Heavy analytics will need summary tables |
| Tasks sent only after commit | A worker never sees data that was rolled back | A small crash window, covered by a recovery job |
| At-least-once tasks with idempotent code | Exactly-once delivery does not exist in practice, so running twice must be harmless | Every task needs a claim or a unique key |
| Fixed rules for the score, AI for the explanation | The same input always gives the same score, and it can be tested | Weights need human judgment |
| LangGraph only for the research agent | It needs pauses, branches and checkpoints. Normal automations run in a simpler engine | Two execution paths, one shared history table |
| Allowlisted automations | Users can combine actions, but can never run code | New actions need a release |
| Server-side sessions instead of JWT | Sign-out and role changes take effect immediately | One database lookup per request |
| Live keys for one named workspace | Visitors to a public demo cannot use the owner's keys | A true multi-customer product would need encrypted keys per workspace |
| Pandas only for reading files | It handles messy CSV files well. Row rules are plain, testable Python | Slower than vectorized code |
| Hand-written components in the shadcn/ui style | Full control and few dependencies | More code to maintain |

## Problems found by measuring and testing

- **Slow imports.** Profiling showed that most time went into building huge SQL statements. Passing rows as parameters let SQLAlchemy reuse one statement. The first import of 10,000 rows went from 11.5 s to 7.4 s on the same machine.
- **A failed AI call hid an alert.** Research and the high-priority alert shared one transaction. The AI part now runs in a savepoint, so the alert is always sent.
- **Slow failure without Redis.** Default retries made pages wait. Redis calls now fail quickly, and the app continues without the cache.
- **Login limits depended on the address.** An attacker could change addresses, so there is also a limit for each account.
- **The site failed after a backend redeploy.** Nginx kept the old container address. It now looks the address up every few seconds.
