# Benchmarks

Written by `scripts/benchmark.py` from one measured run on 2026-12-25. These are results from a single development machine, not capacity promises.

## Environment

| Item | Value |
|---|---|
| Processor | AMD Ryzen 7 7435HS |
| Cores | 8 cores, 16 threads |
| Memory | 12.4 GB |
| System | Linux 6.18.58.1-microsoft-standard-WSL2 |
| Python | 3.12.16 |
| PostgreSQL | 17.12 |
| Redis | 8.12.2 |

## Imports

Each file has 93% unique rows, 5% repeated rows with different formatting and 2% invalid rows. The time covers cleaning, matching and loading. Lead scoring and routing run afterwards as background tasks and are not included.

| Records | Run | Seconds | Records per second | Inserted | Updated | Duplicates | Failed | Peak memory (MB) |
|---|---|---|---|---|---|---|---|---|
| 1,000 | First import | 0.93 | 1,075 | 930 | 0 | 50 | 20 | 214 |
| 10,000 | First import | 7.38 | 1,355 | 9,300 | 0 | 500 | 200 | 264 |
| 10,000 | Same file again | 4.63 | 2,159 | 0 | 0 | 9,800 | 200 | 314 |

"Same file again" shows that a repeated import recognises every known lead and inserts none.

## Duplicate detection

In memory, without the database: 10,000 records in 0.97 s (10,259 per second, median of 3). It found 500 of the 500 planted repeats. A count above 500 would mean that some different people were flagged as possible duplicates.

## Lead scoring

9,300 leads scored and saved in 5.18 s (1,795 per second, batches of 500).

## Database queries

In a workspace with 9,300 leads, 50 samples each.

| Query | Average (ms) | P95 (ms) |
|---|---|---|
| Lead list, sorted by score | 12.4 | 15.7 |
| Lead search by text | 3.6 | 4.9 |
| Lead lookup by email | 0.6 | 1.1 |
| Complete dashboard (all queries) | 72.7 | 83.4 |

## API over HTTP

One Uvicorn process, 10 concurrent clients, same workspace.

| Endpoint | Requests | Average (ms) | P95 (ms) | Requests per second | Errors |
|---|---|---|---|---|---|
| GET /api/v1/leads?page_size=25 | 400 | 108.3 | 132.7 | 92 | 0 |
| GET /api/v1/leads/{id} | 400 | 75.8 | 95.3 | 131 | 0 |
| GET /api/v1/dashboard?days=30 | 150 | 299.0 | 442.5 | 33 | 0 |

## Background processing

A real Celery worker with 8 threads and Redis as the broker. Each item is its own task and its own set of transactions.

| Work | Items | Seconds | Per second | Result |
|---|---|---|---|---|
| Scoring tasks (1 lead each) | 300 | 2.88 | 104 | 0 dead letters |
| Concurrent workflows (3 actions each) | 100 | 4.33 | 23.1 | 100% succeeded |

Workflows use simulated AI. With live Gemini calls, the response time of the API would dominate.

## Run it again

```bash
make benchmark
```

