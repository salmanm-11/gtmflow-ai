-- Business reporting queries for GTMFlow AI (PostgreSQL).
-- psql: \set ws 'northwind-demo'    then: \i docs/analytics.sql

-- 1. Conversion and average score by lead source
SELECT l.source,
       count(*)                                                                                 AS leads,
       count(*) FILTER (WHERE l.status IN ('qualified', 'converted'))                           AS qualified,
       round(100.0 * count(*) FILTER (WHERE l.status = 'converted') / count(*), 1)              AS conversion_pct,
       round(avg(l.score), 1)                                                                   AS avg_score
FROM leads l JOIN workspaces w ON w.id = l.workspace_id
WHERE w.slug = :'ws'
GROUP BY l.source ORDER BY leads DESC;

-- 2. Open and weighted pipeline by stage
SELECT o.stage, o.currency, count(*) AS deals, sum(o.amount) AS value,
       round(sum(o.amount * o.probability / 100.0), 2) AS weighted_value
FROM opportunities o JOIN workspaces w ON w.id = o.workspace_id
WHERE w.slug = :'ws' AND o.stage NOT IN ('closed_won', 'closed_lost')
GROUP BY o.stage, o.currency ORDER BY value DESC;

-- 3. Does the lead score predict conversion?
SELECT l.classification, count(*) AS leads,
       round(100.0 * count(*) FILTER (WHERE l.status = 'converted') / count(*), 1) AS conversion_pct
FROM leads l JOIN workspaces w ON w.id = l.workspace_id
WHERE w.slug = :'ws' AND l.score IS NOT NULL
GROUP BY l.classification ORDER BY min(l.score) DESC;

-- 4. Workload and results for each representative
SELECT u.full_name, m.capacity,
       count(l.id) FILTER (WHERE l.status NOT IN ('converted', 'disqualified')) AS open_leads,
       count(l.id) FILTER (WHERE l.status = 'converted')                        AS converted
FROM workspace_members m
JOIN workspaces w ON w.id = m.workspace_id
JOIN users u ON u.id = m.user_id
LEFT JOIN leads l ON l.assigned_to_id = u.id AND l.workspace_id = w.id
WHERE w.slug = :'ws' AND m.receives_leads
GROUP BY u.full_name, m.capacity ORDER BY open_leads DESC;

-- 5. High-priority signals from the last 30 days on accounts without an open deal
SELECT a.name, s.signal_type, s.description, s.occurred_at::date
FROM buying_signals s
JOIN accounts a ON a.id = s.account_id
JOIN workspaces w ON w.id = s.workspace_id
WHERE w.slug = :'ws' AND s.priority = 'high' AND s.occurred_at > now() - interval '30 days'
  AND NOT EXISTS (SELECT 1 FROM opportunities o
                  WHERE o.account_id = a.id AND o.stage NOT IN ('closed_won', 'closed_lost'))
ORDER BY s.occurred_at DESC;

-- 6. Data quality of each source
SELECT r.source_type, count(*) AS runs, sum(r.extracted) AS records, sum(r.duplicates) AS duplicates, sum(r.failed) AS rejected,
       round(100.0 * sum(r.failed) / nullif(sum(r.extracted), 0), 1) AS rejected_pct
FROM pipeline_runs r JOIN workspaces w ON w.id = r.workspace_id
WHERE w.slug = :'ws'
GROUP BY r.source_type ORDER BY records DESC;

-- 7. Weekly lead growth
SELECT week::date, leads, leads - lag(leads) OVER (ORDER BY week) AS change
FROM (SELECT date_trunc('week', l.created_at) AS week, count(*) AS leads
      FROM leads l JOIN workspaces w ON w.id = l.workspace_id
      WHERE w.slug = :'ws' GROUP BY 1) weekly
ORDER BY week;
