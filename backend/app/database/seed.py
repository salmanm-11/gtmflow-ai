"""Synthetic demo workspace. Every row is flagged is_synthetic and uses reserved example domains."""

import hashlib
import random
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.core.constants import DRAFT_TYPES, SIGNAL_TYPES, STAGE_PROBABILITY, STAGES, TONES
from app.core.security import hash_password
from app.integrations.llm.demo import DemoProvider
from app.models import (
    Account,
    Activity,
    AutomationWorkflow,
    BuyingCommittee,
    BuyingCommitteeMember,
    BuyingSignal,
    Contact,
    CrmSyncLog,
    DataSource,
    Lead,
    MockCrmRecord,
    Notification,
    Opportunity,
    OpportunityStageHistory,
    OutreachDraft,
    PipelineRun,
    ResearchReport,
    User,
    WorkflowExecution,
)
from app.pipelines import synthetic as syn
from app.schemas.ai import OutreachData, ResearchData
from app.services.accounts import add_member, create_workspace
from app.services.ai import evidence_quality, separate_evidence
from app.services.crm import get_integration
from app.services.scoring import DEFAULT_ICP, score_leads
from app.services.signals import ACTIONS
from app.utils.normalize import company_key

DEMO_SLUG = "northwind-demo"
DEMO_PASSWORD = "GtmFlow-demo-2026"  # noqa: S105 - public credentials of the synthetic workspace
TEAM: tuple[Any, ...] = (
    ("Alex Morgan", "admin", "admin", "Revenue Operations Lead", [], [], False),
    ("Sam Rivera", "manager", "sales_manager", "Sales Manager", [], [], False),
    ("Jordan Lee", "jordan", "account_executive", "Account Executive", ["United States", "Canada"], ["SaaS", "Cybersecurity"], True),
    ("Taylor Brooks", "taylor", "account_executive", "Account Executive", ["United Kingdom", "Germany", "Netherlands"], ["Fintech"], True),
    ("Casey Patel", "casey", "account_executive", "Account Executive", ["India", "Singapore"], ["Healthcare", "E-commerce"], True),
    ("Riley Chen", "riley", "bdr", "Business Development Representative", ["Australia"], ["Manufacturing", "Logistics"], True),
    ("Morgan Diaz", "morgan", "bdr", "Business Development Representative", ["United States"], ["Professional Services", "Media"], True),
)
SIGNAL_TEXT = {
    "funding": "Announced a new funding round (synthetic example)", "expansion": "Opened an office in a new region",
    "hiring": "Posted several sales and operations roles", "leadership_change": "Appointed a new revenue leader",
    "product_launch": "Launched a new product line", "form_submission": "Submitted the pricing form on the website",
    "demo_request": "Requested a product demo", "content_download": "Downloaded the CRM data quality guide",
    "repeated_engagement": "Visited the pricing page several times", "crm_change": "Deal owner changed in the CRM",
}
ACTIVITY = (("email_sent", "Email sent"), ("email_reply", "Reply received"), ("call", "Call completed"), ("meeting", "Meeting held"),
            ("website_visit", "Website visit"), ("content_download", "Content downloaded"), ("note", "Note added"))


def _wf(name: str, description: str, trigger: str, conditions: list[tuple[str, str, Any]], *actions: Any, **extra: Any) -> dict[str, Any]:
    return {"name": name, "description": description, "trigger": trigger, "is_synthetic": True,
            "conditions": [{"field": f, "op": o, "value": v} for f, o, v in conditions],
            "actions": [{"type": a, "params": {}} if isinstance(a, str) else {"type": a[0], "params": a[1]} for a in actions], **extra}


WORKFLOWS = [
    _wf("Hot lead fast track", "Research, assign, alert and draft outreach for strong new leads.", "new_lead_created", [("score", "gt", 80)],
        "run_research", "assign_representative", ("create_notification", {"message": "New high-priority lead"}), "generate_outreach"),
    _wf("Demo request response", "Alert the owner and create a same-day task.", "buying_signal_received", [("signal_type", "eq", "demo_request")],
        "calculate_score", "create_notification", ("create_task", {"title": "Reply to the demo request", "due_days": 0})),
    _wf("Funding signal outreach", "Prepare research and outreach when an account raises money.", "buying_signal_received", [("signal_type", "eq", "funding")],
        "run_research", ("generate_outreach", {"tone": "consultative"})),
    _wf("Nurture mid-score leads", "Move mid-score leads to nurture.", "new_lead_created", [("score", "gte", 40), ("score", "lt", 60)], ("update_status", {"status": "nurture"})),
    _wf("High-priority alert", "Tell the owner when a lead becomes hot.", "high_priority_lead", [], "assign_representative", "create_notification"),
    _wf("Enterprise follow-up", "Create a task for large companies.", "new_lead_created", [("company_size", "gte", "1001-5000")], ("create_task", {"due_days": 1})),
    _wf("CRM change review", "Rescore a lead after a CRM change.", "crm_record_changed", [], "calculate_score"),
    _wf("Sync hot leads to CRM", "Push hot leads to the CRM. Needs CRM writes to be enabled.", "high_priority_lead", [("industry", "in", ["SaaS", "Fintech"])],
        "sync_crm", enabled=False),
    _wf("Pipeline completion notice", "Post a message when an import finishes.", "pipeline_completed", [], ("create_notification", {"title": "Data import finished"})),
    _wf("Weekly pipeline review", "Weekly reminder to review open deals.", "scheduled", [], ("create_notification", {"title": "Time for the weekly pipeline review"}),
        schedule_minutes=10080),
]


def seed_demo(db: Session, *, leads: int = 1000, accounts: int = 250, contacts: int = 500, now: datetime | None = None) -> dict[str, int]:
    rng = random.Random(42)  # noqa: S311
    now = now or datetime.now(UTC)
    counts: Counter[str] = Counter()

    def ago(days: float) -> datetime:
        return now - timedelta(days=days)

    def when(max_days: int = 88) -> datetime:
        return ago(max_days * rng.random() ** 1.15)  # slightly more recent activity

    def bulk(model: Any, rows: list[dict[str, Any]]) -> None:
        if rows:
            db.execute(insert(model), rows)
            counts[model.__tablename__] += len(rows)

    ws = create_workspace(db, "Northwind Demo", slug=DEMO_SLUG, is_demo=True)
    base: dict[str, Any] = {"workspace_id": ws.id, "is_synthetic": True}
    hashed = hash_password(DEMO_PASSWORD)
    users: dict[str, User] = {}
    for name, key, role, title, territories, industries, rep in TEAM:
        email = f"{key}@northwind.example.com"
        user = db.scalar(select(User).where(User.email == email))
        if not user:
            user = User(id=uuid.uuid4(), email=email, full_name=name, job_title=title, password_hash=hashed)
            db.add(user)
            db.flush()
        users[key] = user
        add_member(db, ws, user, role, territories=territories, industries=industries, receives_leads=rep, capacity=400)
    reps = [users[k].id for k in ("jordan", "taylor", "casey", "riley", "morgan")]

    orgs = [syn.company(i, rng) | {"id": uuid.uuid4(), "owner": rng.choice(reps)} for i in range(accounts)]
    bulk(Account, [{**base, "id": o["id"], "name": o["name"], "normalized_name": company_key(o["name"]), "domain": o["domain"], "industry": o["industry"],
                    "company_size": o["size"], "country": o["country"], "annual_revenue_range": o["revenue"], "owner_id": o["owner"], "created_at": ago(90)} for o in orgs])

    def people(count: int, used: set[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        while len(out) < count:
            org, first, last = orgs[len(out) % len(orgs)], rng.choice(syn.FIRST), rng.choice(syn.LAST)
            email = f"{first}.{last}@{org['domain']}".lower()
            if email not in used:
                used.add(email)
                out.append({"id": uuid.uuid4(), "org": org, "first_name": first, "last_name": last, "email": email, "job_title": rng.choice(syn.TITLES),
                            "phone": f"+1202555{rng.randint(100, 199):04d}" if rng.random() > 0.2 else None})
        return out

    used: set[str] = set()
    folk = people(contacts, used)
    bulk(Contact, [{**base, **{k: p[k] for k in ("id", "first_name", "last_name", "email", "job_title", "phone")}, "account_id": p["org"]["id"]} for p in folk])
    prospects = people(leads, used)
    lead_rows = []
    for p in prospects:
        o, created = p["org"], when()
        age = (now - created).days
        status = rng.choices(("new", "contacted", "qualified", "nurture", "converted", "disqualified"), weights=(20, 30, 22, 13, 8, 7) if age > 14 else (60, 25, 8, 5, 1, 1))[0]
        p |= {"created": created, "status": status}
        lead_rows.append({**base, **{k: p[k] for k in ("id", "first_name", "last_name", "email", "job_title", "phone")},
                          "account_id": o["id"], "company_name": o["name"],
                          "website": o["domain"], "industry": o["industry"] if rng.random() > 0.08 else None, "company_size": o["size"] if rng.random() > 0.06 else None,
                          "location": o["country"],
                          "annual_revenue_range": o["revenue"] if rng.random() > 0.3 else None, "status": status, "assigned_to_id": rng.choice(reps),
                          "source": rng.choices(("website", "linkedin", "referral", "event", "content", "partner", "csv_import"), weights=(28, 20, 14, 11, 12, 6, 9))[0],
                          "data_quality": 0, "created_at": created, "updated_at": created, "last_activity_at": None})
    for r in lead_rows:
        r["data_quality"] = sum(pts for f, pts in (("job_title", 12), ("phone", 8), ("website", 10), ("industry", 8), ("company_size", 7), ("location", 5)) if r[f]) + 50
    acts: list[dict[str, Any]] = []
    last_seen: dict[uuid.UUID, datetime] = {}
    for p in prospects:
        for _ in range(rng.choices((0, 1, 2, 4, 7), weights=(18, 27, 28, 18, 9))[0] if p["status"] != "new" else rng.randint(0, 1)):
            kind, title = rng.choice(ACTIVITY)
            at = p["created"] + (now - p["created"]) * rng.random()
            last_seen[p["id"]] = max(last_seen.get(p["id"], at), at)
            acts.append({**base, "id": uuid.uuid4(), "lead_id": p["id"], "account_id": p["org"]["id"], "user_id": rng.choice(reps), "type": kind,
                         "title": f"{title}: {p['first_name']} {p['last_name']}", "description": "Discussed current process and next steps." if kind == "note" else None,
                         "meta": {}, "occurred_at": at, "created_at": at})
    for r in lead_rows:
        r["last_activity_at"] = last_seen.get(r["id"])
    bulk(Lead, lead_rows)
    bulk(Activity, acts)

    signals = []
    for i in range(100):
        p, kind, at = rng.choice(prospects), SIGNAL_TYPES[i % len(SIGNAL_TYPES)], when()
        personal = kind in ("form_submission", "demo_request", "content_download", "repeated_engagement")
        confidence = rng.choices(("high", "medium", "low"), weights=(5, 4, 1))[0]
        signals.append({**base, "id": uuid.uuid4(), "account_id": p["org"]["id"], "lead_id": p["id"] if personal else None, "signal_type": kind,
                        "description": f"{SIGNAL_TEXT[kind]}.", "source": "Synthetic dataset", "occurred_at": at, "created_at": at, "confidence": confidence,
                        "priority": "high" if kind in ("demo_request", "funding", "form_submission") and confidence != "low" else "medium",
                        "recommended_action": ACTIONS[kind], "dedupe_key": hashlib.sha256(f"seed-{i}".encode()).hexdigest()})
    bulk(BuyingSignal, signals)
    db.flush()
    for start in range(0, leads, 500):
        score_leads(db, ws.id, [p["id"] for p in prospects[start : start + 500]], "seed", emit_events=False)

    # Opportunities with a consistent stage history.
    opps, history = [], []
    for i in range(50):
        p, stage = prospects[i * 7 % len(prospects)], rng.choices(STAGES, weights=(8, 8, 9, 8, 7, 5, 9, 5))[0]
        created = ago(rng.uniform(20, 88))
        path = list(STAGES[: STAGES.index(stage) + 1]) if not stage.startswith("closed") else [*STAGES[: 6 if stage == "closed_won" else rng.randint(2, 6)], stage]
        amount, moved = rng.randrange(6, 121) * 1000, created
        opp_id = uuid.uuid4()
        for j, step in enumerate(path):
            moved = created + (now - created) * (j / len(path)) * 0.95
            history.append({"id": uuid.uuid4(), "workspace_id": ws.id, "opportunity_id": opp_id, "from_stage": path[j - 1] if j else None, "to_stage": step,
                            "amount": amount, "changed_by_id": p["org"]["owner"], "created_at": moved})
        opps.append({**base, "id": opp_id, "name": f"{p['org']['name']} - {rng.choice(('Platform rollout', 'Team plan', 'Data quality project', 'Annual plan'))}",
                     "account_id": p["org"]["id"], "contact_id": next((c["id"] for c in folk if c["org"] is p["org"]), None), "lead_id": p["id"],
                     "owner_id": p["org"]["owner"], "amount": amount, "currency": "USD", "probability": STAGE_PROBABILITY[stage], "stage": stage,
                     "expected_close_date": (now + timedelta(days=rng.randint(5, 75))).date() if not stage.startswith("closed") else moved.date(),
                     "next_action": None if stage.startswith("closed") else rng.choice(("Book discovery call", "Send summary", "Review proposal", "Confirm stakeholders")),
                     "last_activity_at": moved, "closed_at": moved if stage.startswith("closed") else None, "created_at": created})
    bulk(Opportunity, opps)
    bulk(OpportunityStageHistory, history)
    for org in orgs[:40]:
        committee = BuyingCommittee(id=uuid.uuid4(), workspace_id=ws.id, account_id=org["id"])
        db.add(committee)
        db.flush()
        bulk(BuyingCommitteeMember, [{"id": uuid.uuid4(), "workspace_id": ws.id, "committee_id": committee.id, "contact_id": c["id"], "role": role}
                                     for c, role in zip([c for c in folk if c["org"] is org], ("economic_buyer", "champion"), strict=False)])

    # Research and outreach come from the same simulated provider the app uses in demo mode.
    provider, reports, drafts = DemoProvider(), [], []
    for i, p in enumerate(rng.sample(prospects, 100)):
        o, at = p["org"], max(p["created"], when())
        ctx = {"company_name": o["name"], "website": o["domain"], "industry": o["industry"], "contact_title": p["job_title"],
               "product": DEFAULT_ICP["product_description"], "target_industry": o["industry"] in DEFAULT_ICP["target_industries"],
               "account": {"company_size": o["size"], "country": o["country"]}}
        data = provider.generate("research", ctx, ResearchData).data
        report = separate_evidence(data, set()) | {"sources": [{"title": "Workspace CRM data", "url": "workspace"}], "generated_at": at.isoformat()}
        report_id = uuid.uuid4()
        reports.append({**base, "id": report_id, "account_id": o["id"], "lead_id": p["id"], "company_name": o["name"], "provider": "demo", "model": provider.model,
                        "input": {"company_name": o["name"], "website": o["domain"], "industry": o["industry"]}, "report": report,
                        "evidence_quality": evidence_quality(report), "created_at": at})
        if i < 40:
            kind, tone = DRAFT_TYPES[i % 4], TONES[i % 4]
            text = provider.generate("outreach", {"first_name": p["first_name"], "job_title": p["job_title"], "company_name": o["name"], "draft_type": kind, "tone": tone,
                                                  "product": DEFAULT_ICP["product_name"], "variations": 1}, OutreachData).data.variations[0]
            drafts.append({"id": uuid.uuid4(), "workspace_id": ws.id, "lead_id": p["id"], "research_id": report_id, "draft_type": kind, "tone": tone, "subject": text.subject,
                           "body": text.body, "status": ("draft", "approved", "draft", "rejected")[i % 4], "provider": "demo", "model": provider.model, "created_at": at})
    bulk(ResearchReport, reports)
    bulk(OutreachDraft, drafts)

    # Execution history so that charts have 90 days of clearly labelled sample data.
    flows = [AutomationWorkflow(id=uuid.uuid4(), workspace_id=ws.id, **w) for w in WORKFLOWS]
    flows[-1].next_run_at = now + timedelta(days=7)
    db.add_all(flows)
    db.flush()
    executions, runs = [], []
    for day in range(90):
        for _ in range(rng.randint(1, 5)):
            wf, at, failed, p = rng.choice(flows[:7]), ago(day + rng.random()), rng.random() < 0.07, rng.choice(prospects)
            steps, total = [], 0
            for n_step, a in enumerate(wf.actions):
                ms = rng.randint(20, 400)
                total += ms
                broken = failed and n_step == len(wf.actions) - 1
                steps.append({"name": f"{n_step}:{a['type']}", "label": a["type"].replace("_", " ").capitalize(), "type": a["type"], "params": a["params"], "runs": 1,
                              "status": "failed" if broken else "completed", "detail": "Sample failure" if broken else "Sample run", "duration_ms": ms,
                              "started_at": at.isoformat(), "finished_at": at.isoformat()})
            executions.append({**base, "id": uuid.uuid4(), "kind": "automation", "name": wf.name, "workflow_id": wf.id, "lead_id": p["id"], "trigger": wf.trigger,
                               "status": "failed" if failed else "completed", "steps": steps,
                               "error": "Sample failure" if failed else None, "attempts": 1,
                               "started_at": at, "finished_at": at + timedelta(milliseconds=total), "duration_ms": total, "created_at": at})
        if day % 3 == 0:
            at, size = ago(day + rng.random()), rng.randint(20, 90)
            dup, bad = rng.randint(0, 8), rng.randint(0, 4)
            runs.append({**base, "id": uuid.uuid4(), "pipeline_name": "Weekly CSV import (sample)", "source_type": "csv", "status": "partial" if bad else "success",
                         "trigger": "upload",
                         "extracted": size, "transformed": size - dup - bad, "inserted": size - dup - bad, "updated": 0, "duplicates": dup, "failed": bad, "attempts": 1,
                         "avg_quality": rng.randint(78, 96), "started_at": at, "finished_at": at + timedelta(seconds=1), "duration_ms": rng.randint(200, 1500), "created_at": at})
    bulk(WorkflowExecution, executions)
    bulk(PipelineRun, runs)

    # The demo CRM already holds some records, so the first sync has something to do.
    bulk(MockCrmRecord, [{"id": uuid.uuid4(), "workspace_id": ws.id, "object_type": "companies", "external_id": f"demo-c{i}",
                          "modified_at": ago(rng.uniform(1, 60)),
                          "properties": {"name": o["name"], "domain": o["domain"], "country": o["country"]}} for i, o in enumerate(orgs[:60])])
    bulk(MockCrmRecord, [{"id": uuid.uuid4(), "workspace_id": ws.id, "object_type": "contacts", "external_id": f"demo-p{i}",
                          "modified_at": ago(rng.uniform(1, 60)),
                          "properties": {"email": c["email"], "firstname": c["first_name"], "lastname": c["last_name"], "jobtitle": c["job_title"]}} for i, c in enumerate(folk[:80])])
    logs = []
    for day in range(1, 60, 2):
        run_id = uuid.uuid4()
        logs += [{"id": uuid.uuid4(), "workspace_id": ws.id, "run_id": run_id, "mode": "demo", "direction": "pull", "object_type": rng.choice(("companies", "contacts")),
                  "operation": "updated", "attempts": 1, "created_at": ago(day)} for _ in range(rng.randint(2, 12))]
    bulk(CrmSyncLog, logs)
    integration = get_integration(db, ws.id)
    integration.status = "connected"
    integration.last_sync_at = db.scalar(select(func.max(CrmSyncLog.created_at)).where(CrmSyncLog.workspace_id == ws.id))
    db.add(DataSource(workspace_id=ws.id, name="Synthetic lead feed", type="synthetic", config={"count": 50, "seed": 7}))
    db.add(Notification(workspace_id=ws.id, event="automation", title="Welcome to the demo workspace", link="/", dedupe_key="welcome",
                        body="All companies, people and numbers here are synthetic. AI answers and CRM syncs are simulated."))
    db.flush()
    return dict(counts)
