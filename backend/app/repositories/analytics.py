"""Reporting SQL. Every number on the dashboard comes from these queries."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

TOTALS = """
SELECT
  (SELECT count(*) FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b) AS total_leads,
  (SELECT count(*) FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b AND status IN ('qualified','converted')) AS qualified_leads,
  (SELECT count(*) FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b AND status='converted') AS converted_leads,
  (SELECT count(DISTINCT account_id) FROM leads WHERE workspace_id=:ws AND score >= 80) AS high_priority_accounts,
  (SELECT count(*) FROM accounts WHERE workspace_id=:ws) AS total_accounts,
  (SELECT count(*) FROM ai_research_reports WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b) AS research_reports,
  (SELECT count(*) FROM automation_workflows WHERE workspace_id=:ws AND enabled) AS active_automations,
  (SELECT count(*) FROM workflow_executions WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b AND status='completed') AS workflows_succeeded,
  (SELECT count(*) FROM workflow_executions WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b AND status='failed') AS workflows_failed,
  (SELECT coalesce(sum(duplicates),0) FROM pipeline_runs WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b AND source_type<>'hubspot') AS duplicates_prevented
"""
PIPELINE_TOTALS = """
SELECT currency, sum(amount) AS value, sum(amount*probability/100) AS weighted, count(*) AS deals
FROM opportunities WHERE workspace_id=:ws AND stage NOT IN ('closed_won','closed_lost') GROUP BY currency ORDER BY value DESC
"""
LEAD_TREND = """
SELECT d::date AS date, count(l.id) AS leads, count(l.id) FILTER (WHERE l.status IN ('qualified','converted')) AS qualified
FROM generate_series(date_trunc('day', CAST(:a AS timestamptz)), CAST(:b AS timestamptz), '1 day') d
LEFT JOIN leads l ON l.workspace_id=:ws AND l.created_at >= d AND l.created_at < d + interval '1 day' AND l.created_at <= :b
GROUP BY d ORDER BY d
"""
SOURCES = "SELECT source AS name, count(*) AS value FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b GROUP BY source ORDER BY value DESC"
FUNNEL = """
WITH l AS (SELECT status FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b)
SELECT * FROM (
  SELECT 1 AS n, 'Leads' AS name, count(*) AS value FROM l
  UNION ALL SELECT 2, 'Contacted', count(*) FROM l WHERE status IN ('contacted','qualified','converted')
  UNION ALL SELECT 3, 'Qualified', count(*) FROM l WHERE status IN ('qualified','converted')
  UNION ALL SELECT 4, 'Converted', count(*) FROM l WHERE status='converted') f ORDER BY n
"""
SCORE_BUCKETS = """
SELECT b*10 AS bucket, count(l.id) AS value FROM generate_series(0,9) b
LEFT JOIN leads l ON l.workspace_id=:ws AND least(l.score/10,9)=b AND l.created_at BETWEEN :a AND :b GROUP BY b ORDER BY b
"""
PIPELINE_TREND = """
SELECT d::date AS date, coalesce(sum(o.amount),0) AS value, coalesce(sum(o.amount*o.probability/100),0) AS weighted
FROM generate_series(date_trunc('day', CAST(:a AS timestamptz)), CAST(:b AS timestamptz), '1 day') d
LEFT JOIN opportunities o ON o.workspace_id=:ws AND o.currency=:currency AND o.created_at < d + interval '1 day'
  AND (o.closed_at IS NULL OR o.closed_at >= d + interval '1 day')
GROUP BY d ORDER BY d
"""
AUTOMATION_TREND = """
SELECT d::date AS date, count(e.id) FILTER (WHERE e.status='completed') AS completed, count(e.id) FILTER (WHERE e.status='failed') AS failed
FROM generate_series(date_trunc('day', CAST(:a AS timestamptz)), CAST(:b AS timestamptz), '1 day') d
LEFT JOIN workflow_executions e ON e.workspace_id=:ws AND e.created_at >= d AND e.created_at < d + interval '1 day'
GROUP BY d ORDER BY d
"""
CRM_TREND = """
SELECT created_at::date AS date, count(*) FILTER (WHERE operation IN ('created','updated','conflict')) AS synced,
       count(*) FILTER (WHERE operation='failed') AS failed
FROM crm_sync_logs WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b GROUP BY 1 ORDER BY 1
"""
TOP_ACCOUNTS = """
SELECT a.id, a.name, a.industry, l.leads, l.best_score, coalesce(o.value,0) AS pipeline_value, coalesce(o.currency,'USD') AS currency, coalesce(s.signals,0) AS signals
FROM accounts a
JOIN (SELECT account_id, count(*) AS leads, max(score) AS best_score FROM leads WHERE workspace_id=:ws GROUP BY 1) l ON l.account_id=a.id
LEFT JOIN LATERAL (SELECT currency, sum(amount) AS value FROM opportunities WHERE account_id=a.id AND stage<>'closed_lost'
                   GROUP BY currency ORDER BY value DESC LIMIT 1) o ON true
LEFT JOIN (SELECT account_id, count(*) AS signals FROM buying_signals WHERE workspace_id=:ws AND occurred_at > now()-interval '90 days' GROUP BY 1) s ON s.account_id=a.id
WHERE a.workspace_id=:ws ORDER BY pipeline_value DESC, best_score DESC NULLS LAST, a.name LIMIT :limit
"""
RECOMMENDED = """
SELECT DISTINCT ON (a.id) a.id, a.name, l.id AS lead_id, l.first_name||' '||l.last_name AS lead_name, l.score, l.classification,
  s.recommendation, sig.signal_type
FROM leads l JOIN accounts a ON a.id=l.account_id
JOIN LATERAL (SELECT recommendation FROM lead_scores WHERE lead_id=l.id ORDER BY created_at DESC LIMIT 1) s ON true
LEFT JOIN LATERAL (SELECT signal_type FROM buying_signals WHERE account_id=a.id AND occurred_at > now()-interval '30 days' ORDER BY occurred_at DESC LIMIT 1) sig ON true
WHERE l.workspace_id=:ws AND l.score >= 60 AND l.status NOT IN ('converted','disqualified')
ORDER BY a.id, l.score DESC
"""
REPS = """
SELECT u.id, u.full_name AS name, m.capacity, m.is_available,
  (SELECT count(*) FROM leads l WHERE l.workspace_id=:ws AND l.assigned_to_id=u.id AND l.status NOT IN ('converted','disqualified')) AS open_leads,
  (SELECT count(*) FROM leads l WHERE l.workspace_id=:ws AND l.assigned_to_id=u.id AND l.status='converted' AND l.created_at BETWEEN :a AND :b) AS converted,
  (SELECT count(*) FROM activities x WHERE x.workspace_id=:ws AND x.user_id=u.id AND x.occurred_at BETWEEN :a AND :b) AS activities,
  (SELECT count(*) FROM opportunities o WHERE o.workspace_id=:ws AND o.owner_id=u.id AND o.stage='closed_won' AND o.closed_at BETWEEN :a AND :b) AS won
FROM workspace_members m JOIN users u ON u.id=m.user_id WHERE m.workspace_id=:ws AND m.receives_leads ORDER BY won DESC, converted DESC, name
"""
SOURCE_QUALITY = """
SELECT source AS name, count(*) AS leads, round(avg(score)) AS avg_score, round(avg(data_quality)) AS avg_quality,
  round(100.0*count(*) FILTER (WHERE status='converted')/count(*),1) AS conversion_rate
FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b GROUP BY source ORDER BY leads DESC
"""
INDUSTRY = """
SELECT coalesce(industry,'Unknown') AS name, count(*) AS leads, round(avg(score)) AS avg_score
FROM leads WHERE workspace_id=:ws AND created_at BETWEEN :a AND :b GROUP BY 1 ORDER BY leads DESC LIMIT 12
"""
STAGE_CONVERSION = """
SELECT h.to_stage AS stage, count(DISTINCT h.opportunity_id) AS entered,
  count(DISTINCT h.opportunity_id) FILTER (WHERE o.stage='closed_won') AS won
FROM opportunity_stage_history h JOIN opportunities o ON o.id=h.opportunity_id
WHERE h.workspace_id=:ws AND o.created_at BETWEEN :a AND :b GROUP BY 1
"""
WIN_LOSS = """
SELECT count(*) FILTER (WHERE stage='closed_won') AS won, count(*) FILTER (WHERE stage='closed_lost') AS lost,
  round(avg(extract(epoch FROM closed_at-created_at)/86400)::numeric,1) AS avg_days_to_close
FROM opportunities WHERE workspace_id=:ws AND closed_at BETWEEN :a AND :b
"""
SIGNAL_MIX = "SELECT signal_type AS name, count(*) AS value FROM buying_signals WHERE workspace_id=:ws AND occurred_at BETWEEN :a AND :b GROUP BY 1 ORDER BY value DESC"


def rows(db: Session, sql: str, **params: Any) -> list[dict[str, Any]]:
    from decimal import Decimal

    return [{k: float(v) if isinstance(v, Decimal) else v for k, v in r.items()} for r in db.execute(text(sql), params).mappings()]


def dashboard(db: Session, ws: uuid.UUID, a: datetime, b: datetime) -> dict[str, Any]:
    p: dict[str, Any] = {"ws": ws, "a": a, "b": b}
    totals = rows(db, TOTALS, **p)[0]
    pipeline = rows(db, PIPELINE_TOTALS, ws=ws)
    currency = pipeline[0]["currency"] if pipeline else "USD"
    totals["conversion_rate"] = round(100 * totals["converted_leads"] / totals["total_leads"], 1) if totals["total_leads"] else 0
    recommended = sorted(rows(db, RECOMMENDED, ws=ws), key=lambda r: (-(r["score"] or 0), r["name"]))[:6]
    return {"totals": totals, "pipeline": pipeline, "currency": currency, "lead_trend": rows(db, LEAD_TREND, **p),
            "sources": rows(db, SOURCES, **p), "funnel": rows(db, FUNNEL, **p), "score_distribution": rows(db, SCORE_BUCKETS, **p),
            "pipeline_trend": rows(db, PIPELINE_TREND, **p, currency=currency), "automation_trend": rows(db, AUTOMATION_TREND, **p),
            "crm_trend": rows(db, CRM_TREND, **p), "top_accounts": rows(db, TOP_ACCOUNTS, ws=ws, limit=6), "recommendations": recommended}


def analytics(db: Session, ws: uuid.UUID, a: datetime, b: datetime) -> dict[str, Any]:
    p: dict[str, Any] = {"ws": ws, "a": a, "b": b}
    win = rows(db, WIN_LOSS, **p)[0]
    decided = win["won"] + win["lost"]
    win["win_rate"] = round(100 * win["won"] / decided, 1) if decided else None
    return {"representatives": rows(db, REPS, **p), "sources": rows(db, SOURCE_QUALITY, **p), "industries": rows(db, INDUSTRY, **p),
            "stages": rows(db, STAGE_CONVERSION, **p), "win_loss": win, "signals": rows(db, SIGNAL_MIX, **p)}
