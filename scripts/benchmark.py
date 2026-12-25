# ruff: noqa: E402, E501, S311, S603
"""Reproducible benchmarks. Results are measured, never estimated.

Usage (PostgreSQL and Redis must be running):
    make benchmark
    # or without Docker: cd backend && python ../scripts/benchmark.py --markdown > ../docs/benchmarks.md

A separate database is created and removed, so application data is not touched.
"""

import argparse
import contextlib
import json
import os
import platform
import random
import socket
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
BACKEND = BACKEND if BACKEND.is_dir() else Path.cwd()  # inside the tools container
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

import httpx
import psutil
import psycopg
from sqlalchemy.engine import make_url

BENCH_DB = "gtmflow_benchmark"
base = make_url(os.environ.get("DATABASE_URL", "postgresql://gtmflow:gtmflow@localhost:5432/gtmflow")).set(drivername="postgresql")
os.environ["DATABASE_URL"] = base.set(database=BENCH_DB).render_as_string(hide_password=False)
os.environ["REDIS_URL"] = os.environ.get("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/9"
os.environ |= {"TASK_MODE": "celery", "APP_MODE": "demo", "LOG_LEVEL": "WARNING", "LOGIN_RATE_LIMIT_PER_MINUTE": "1000"}
ADMIN = base.set(database="postgres").render_as_string(hide_password=False)


def recreate(create: bool) -> None:
    with psycopg.connect(ADMIN, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {BENCH_DB} WITH (FORCE)")
        if create:
            conn.execute(f"CREATE DATABASE {BENCH_DB}")


class PeakMemory:
    """Highest resident memory of this process while the block runs."""

    def __enter__(self) -> "PeakMemory":
        self._stop, self.process = threading.Event(), psutil.Process()
        self.start = self.peak = self.process.memory_info().rss
        self._thread = threading.Thread(target=self._watch)
        self._thread.start()
        return self

    def _watch(self) -> None:
        while not self._stop.wait(0.02):
            self.peak = max(self.peak, self.process.memory_info().rss)

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()

    @property
    def mb(self) -> int:
        return round(self.peak / 1_048_576)


def percentile(values: list[float], p: float) -> float:
    return sorted(values)[min(len(values) - 1, int(len(values) * p))]


def wait_for(check, timeout: float = 90) -> None:
    end = time.perf_counter() + timeout
    while not check():
        if time.perf_counter() > end:
            raise TimeoutError("The benchmark did not finish in time")
        time.sleep(0.02)


def dirty_rows(count: int, seed: int) -> list[dict]:
    """`count` rows: 93% unique, 5% repeated with different formatting, 2% invalid."""
    from app.pipelines.synthetic import synthetic_rows

    rng = random.Random(seed)
    repeated, invalid = count * 5 // 100, count * 2 // 100
    rows = synthetic_rows(count - repeated - invalid, seed=seed)
    for row in rng.sample(rows, repeated):
        rows.append(row | {"Email": f"  {row['Email'].upper()} ", "Company": f"{row['Company']}, Inc."})
    rows += [{"First Name": "Bad", "Email": "not-an-email", "Company": "Nowhere"} for _ in range(invalid)]
    rng.shuffle(rows)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markdown", action="store_true", help="print the report instead of JSON")
    args = parser.parse_args()
    recreate(True)
    children: list[subprocess.Popen] = []
    try:
        with contextlib.redirect_stdout(sys.stderr):
            results = run(children)
    finally:
        for child in children:
            child.terminate()
        for child in children:
            child.wait(timeout=20)
        from app.database.session import engine

        engine.dispose()
        recreate(False)
    print(report(results) if args.markdown else json.dumps(results, indent=2))


def run(children: list[subprocess.Popen]) -> dict:
    from sqlalchemy import func, select, text

    from app import cli
    from app.database.session import SessionLocal, engine, session_scope
    from app.models import AutomationWorkflow, DeadLetter, Lead, LeadScore, PipelineRun, WorkflowExecution
    from app.pipelines import runner
    from app.pipelines.transform import transform
    from app.repositories import analytics
    from app.services.accounts import create_workspace
    from app.services.scoring import score_leads
    from app.utils.cache import client as redis_client
    from app.workers import dispatch as tasks
    from app.workflows.engine import start_workflow

    real_dispatch, r = tasks.dispatch, {}
    cli.migrate()
    tasks.dispatch = lambda *_, **__: None  # time each stage alone; background work is measured separately

    # 1. Imports: transform, match, load. The 10,000-row file is then imported again.
    r["imports"] = []
    spaces = {}
    for count in (1_000, 10_000):
        rows = dirty_rows(count, seed=count)
        with session_scope() as db:
            spaces[count] = ws = create_workspace(db, f"Bench {count}").id
        for label in ("First import", "Same file again") if count == 10_000 else ("First import",):
            with session_scope() as db:
                run_id = runner.create_run(db, ws, name="bench", source_type="csv", payload={"rows": rows})[0].id
            with PeakMemory() as memory, SessionLocal() as db:
                started = time.perf_counter()
                run: PipelineRun = runner.run_pipeline(db, run_id)
                seconds = time.perf_counter() - started
            assert run.status != "failed", run.error
            r["imports"].append({"records": count, "run": label, "seconds": round(seconds, 2), "per_second": round(count / seconds), "inserted": run.inserted,
                                 "updated": run.updated, "duplicates": run.duplicates, "failed": run.failed, "peak_memory_mb": memory.mb})
    ws = spaces[10_000]

    # 2. Duplicate detection alone, in memory
    rows = dirty_rows(10_000, seed=3)
    times = []
    for _ in range(3):
        started = time.perf_counter()
        result = transform(rows, "csv_import")
        times.append(time.perf_counter() - started)
    r["dedupe"] = {"records": 10_000, "seconds": round(statistics.median(times), 2), "per_second": round(10_000 / statistics.median(times)),
                   "planted": 500, "detected": sum(i.kind != "rejected" for i in result.issues)}

    # 3. Scoring, including the score history rows
    with SessionLocal() as db:
        ids = list(db.scalars(select(Lead.id).where(Lead.workspace_id == ws)))
    started = time.perf_counter()
    for i in range(0, len(ids), 500):
        with session_scope() as db:
            score_leads(db, ws, ids[i : i + 500], "bench")
    seconds = time.perf_counter() - started
    r["scoring"] = {"records": len(ids), "seconds": round(seconds, 2), "per_second": round(len(ids) / seconds)}

    # 4. Queries on the full data set
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM ANALYZE"))
    now = datetime.now(UTC)
    queries = {
        "Lead list, sorted by score": lambda db: db.scalars(select(Lead).where(Lead.workspace_id == ws).order_by(Lead.score.desc().nulls_last(), Lead.id).limit(25)).unique().all(),
        "Lead search by text": lambda db: db.scalars(select(Lead).where(Lead.workspace_id == ws, Lead.company_name.ilike("%harbor%")).limit(25)).unique().all(),
        "Lead lookup by email": lambda db: db.scalar(select(Lead.id).where(Lead.workspace_id == ws, Lead.email == "nobody@example.com")),
        "Complete dashboard (all queries)": lambda db: analytics.dashboard(db, ws, now.replace(hour=0, minute=0), now),
    }
    r["queries"] = []
    with SessionLocal() as db:
        for label, query in queries.items():
            samples = []
            for _ in range(50):
                started = time.perf_counter()
                query(db)
                samples.append((time.perf_counter() - started) * 1000)
                db.expunge_all()
            r["queries"].append({"query": label, "avg_ms": round(statistics.mean(samples), 1), "p95_ms": round(percentile(samples, 0.95), 1)})

    # 5. API over HTTP: one Uvicorn process, 10 clients
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    children.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "error"]))
    url = f"http://127.0.0.1:{port}"
    wait_for(lambda: _up(url))
    owner = {"full_name": "Bench", "email": "bench@example.com", "password": "bench-password-1", "workspace_name": "Bench API"}
    token = httpx.post(f"{url}/api/v1/auth/register", json=owner, timeout=30).json()["token"]
    with session_scope() as db:  # let this user read the large workspace
        db.execute(text("UPDATE workspace_members SET workspace_id=:ws"), {"ws": ws})
        db.execute(text("UPDATE user_sessions SET workspace_id=:ws"), {"ws": ws})
    r["api"] = []
    for path in ("/api/v1/leads?page_size=25", f"/api/v1/leads/{ids[0]}", "/api/v1/dashboard?days=30"):
        total = 400 if "dashboard" not in path else 150
        with httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=30, limits=httpx.Limits(max_connections=10)) as client, \
                ThreadPoolExecutor(10) as pool:
            client.get(path).raise_for_status()

            def call(_: int, path: str = path, client: httpx.Client = client) -> tuple[float, bool]:
                begin = time.perf_counter()
                ok = client.get(path).status_code == 200
                return (time.perf_counter() - begin) * 1000, ok

            started = time.perf_counter()
            samples = list(pool.map(call, range(total)))
            seconds = time.perf_counter() - started
        ms = [m for m, _ in samples]
        r["api"].append({"endpoint": "GET " + path.replace(str(ids[0]), "{id}"), "requests": total, "avg_ms": round(statistics.mean(ms), 1),
                         "p95_ms": round(percentile(ms, 0.95), 1), "per_second": round(total / seconds), "errors": sum(not ok for _, ok in samples)})

    # 6. Background work with a real Celery worker and Redis
    tasks.dispatch = real_dispatch
    children.append(subprocess.Popen([sys.executable, "-m", "celery", "-A", "app.workers.celery_app", "worker", "--pool", "threads", "--concurrency", "8", "--loglevel", "error"],
                                     stdout=subprocess.DEVNULL))
    with session_scope() as db:
        before = db.scalar(select(func.count()).select_from(LeadScore))
    real_dispatch("score_leads", workspace_id=str(ws), lead_ids=[str(ids[0])], trigger="warmup")
    wait_for(lambda: _count(SessionLocal, LeadScore) > before)
    started, before = time.perf_counter(), _count(SessionLocal, LeadScore)
    for lead_id in ids[:300]:
        real_dispatch("score_leads", workspace_id=str(ws), lead_ids=[str(lead_id)], trigger="bench")
    wait_for(lambda: _count(SessionLocal, LeadScore) >= before + 300)
    seconds = time.perf_counter() - started
    r["tasks"] = {"tasks": 300, "worker_threads": 8, "seconds": round(seconds, 2), "per_second": round(300 / seconds), "dead_letters": _count(SessionLocal, DeadLetter)}

    with session_scope() as db:
        workflow = AutomationWorkflow(workspace_id=ws, name="Bench", trigger="new_lead_created", conditions=[], enabled=True,
                                      actions=[{"type": "calculate_score", "params": {}}, {"type": "generate_outreach", "params": {}}, {"type": "create_task", "params": {}}])
        db.add(workflow)
        db.flush()
        started = time.perf_counter()
        for lead in db.scalars(select(Lead).where(Lead.id.in_(ids[:100]))).unique():
            start_workflow(db, workflow, lead, user_id=None)

    def finished(*statuses: str) -> int:
        with SessionLocal() as db:
            return db.scalar(select(func.count()).select_from(WorkflowExecution).where(WorkflowExecution.workflow_id == workflow.id, WorkflowExecution.status.in_(statuses))) or 0

    wait_for(lambda: finished("completed", "failed") >= 100)
    seconds = time.perf_counter() - started
    r["workflows"] = {"executions": 100, "actions_each": 3, "worker_threads": 8, "seconds": round(seconds, 2), "per_second": round(100 / seconds, 1), "success_rate": finished("completed")}

    with engine.connect() as conn:
        postgres = conn.scalar(text("SHOW server_version"))
    r["environment"] = {"date": datetime.now(UTC).date().isoformat(), "system": f"{platform.system()} {platform.release()}", "cpu": _cpu(),
                        "cores": f"{psutil.cpu_count(logical=False)} cores, {psutil.cpu_count()} threads", "memory_gb": round(psutil.virtual_memory().total / 1e9, 1),
                        "python": platform.python_version(), "postgres": postgres, "redis": redis_client().info("server")["redis_version"]}
    return r


def _up(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=1).status_code == 200
    except httpx.HTTPError:
        return False


def _count(session, model) -> int:
    from sqlalchemy import func, select

    with session() as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def _cpu() -> str:
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    if Path("/proc/cpuinfo").exists():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or "Unknown"


def report(r: dict) -> str:
    def table(headers: list[str], rows: list[list]) -> str:
        def fmt(v: object) -> str:
            return f"{v:,}" if isinstance(v, int) else str(v)

        return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers), *("| " + " | ".join(map(fmt, row)) + " |" for row in rows)])

    e, d, s, t, w = r["environment"], r["dedupe"], r["scoring"], r["tasks"], r["workflows"]
    return f"""# Benchmarks

Written by `scripts/benchmark.py` from one measured run on {e['date']}. These are results from a single development machine, not capacity promises.

## Environment

{table(["Item", "Value"], [["Processor", e['cpu']], ["Cores", e['cores']], ["Memory", f"{e['memory_gb']} GB"], ["System", e['system']], ["Python", e['python']], ["PostgreSQL", e['postgres']], ["Redis", e['redis']]])}

## Imports

Each file has 93% unique rows, 5% repeated rows with different formatting and 2% invalid rows. The time covers cleaning, matching and loading. Lead scoring and routing run afterwards as background tasks and are not included.

{table(["Records", "Run", "Seconds", "Records per second", "Inserted", "Updated", "Duplicates", "Failed", "Peak memory (MB)"], [list(x.values()) for x in r['imports']])}

"Same file again" shows that a repeated import recognises every known lead and inserts none.

## Duplicate detection

In memory, without the database: {d['records']:,} records in {d['seconds']} s ({d['per_second']:,} per second, median of 3). It found {d['detected']:,} of the {d['planted']:,} planted repeats. A count above {d['planted']:,} would mean that some different people were flagged as possible duplicates.

## Lead scoring

{s['records']:,} leads scored and saved in {s['seconds']} s ({s['per_second']:,} per second, batches of 500).

## Database queries

In a workspace with {s['records']:,} leads, 50 samples each.

{table(["Query", "Average (ms)", "P95 (ms)"], [list(x.values()) for x in r['queries']])}

## API over HTTP

One Uvicorn process, 10 concurrent clients, same workspace.

{table(["Endpoint", "Requests", "Average (ms)", "P95 (ms)", "Requests per second", "Errors"], [list(x.values()) for x in r['api']])}

## Background processing

A real Celery worker with {t['worker_threads']} threads and Redis as the broker. Each item is its own task and its own set of transactions.

{table(["Work", "Items", "Seconds", "Per second", "Result"], [["Scoring tasks (1 lead each)", t['tasks'], t['seconds'], t['per_second'], f"{t['dead_letters']} dead letters"], [f"Concurrent workflows ({w['actions_each']} actions each)", w['executions'], w['seconds'], w['per_second'], f"{w['success_rate']}% succeeded"]])}

Workflows use simulated AI. With live Gemini calls, the response time of the API would dominate.

## Run it again

```bash
make benchmark
```
"""


if __name__ == "__main__":
    main()
