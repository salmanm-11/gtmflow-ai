# Database schema

33 tables in PostgreSQL. All business tables have a UUID primary key, `workspace_id`, `created_at` and `updated_at`. The lists below are generated from the models by `scripts/generate_reference.py`.

## Relationships

Every business table also belongs to `workspaces`. Those lines are left out to keep the diagram readable.

<!-- diagram:start -->
```mermaid
erDiagram
  users |o--o{ accounts : owner_id
  users |o--o{ audit_logs : user_id
  users |o--o{ notifications : user_id
  users ||--o{ user_sessions : user_id
  users ||--o{ workspace_members : user_id
  accounts ||--o{ buying_committees : account_id
  accounts |o--o{ contacts : account_id
  accounts |o--o{ leads : account_id
  users |o--o{ leads : assigned_to_id
  data_sources |o--o{ pipeline_runs : data_source_id
  accounts |o--o{ ai_research_reports : account_id
  leads |o--o{ ai_research_reports : lead_id
  users |o--o{ ai_research_reports : created_by_id
  leads ||--o{ assignment_history : lead_id
  users |o--o{ assignment_history : from_user_id
  users |o--o{ assignment_history : to_user_id
  buying_committees ||--o{ buying_committee_members : committee_id
  contacts ||--o{ buying_committee_members : contact_id
  accounts ||--o{ buying_signals : account_id
  leads |o--o{ buying_signals : lead_id
  leads ||--o{ lead_scores : lead_id
  accounts ||--o{ opportunities : account_id
  contacts |o--o{ opportunities : contact_id
  leads |o--o{ opportunities : lead_id
  users |o--o{ opportunities : owner_id
  pipeline_runs ||--o{ pipeline_errors : run_id
  automation_workflows |o--o{ workflow_executions : workflow_id
  leads |o--o{ workflow_executions : lead_id
  users |o--o{ workflow_executions : created_by_id
  leads |o--o{ activities : lead_id
  accounts |o--o{ activities : account_id
  opportunities |o--o{ activities : opportunity_id
  users |o--o{ activities : user_id
  opportunities ||--o{ opportunity_stage_history : opportunity_id
  users |o--o{ opportunity_stage_history : changed_by_id
  leads |o--o{ outreach_drafts : lead_id
  ai_research_reports |o--o{ outreach_drafts : research_id
  users |o--o{ outreach_drafts : created_by_id
```
<!-- diagram:end -->

## Tables

<!-- tables:start -->
| Table | Columns | Unique rules |
|---|---|---|
| `accounts` | name, normalized_name, domain, industry, company_size, annual_revenue_range, country, owner_id, notes, external_crm_id, crm_synced_at, crm_hash, is_synthetic, workspace_id, id, created_at, updated_at | (workspace_id, domain) |
| `activities` | lead_id, account_id, opportunity_id, user_id, type, title, description, meta, occurred_at, is_synthetic, workspace_id, id, created_at, updated_at | - |
| `ai_research_reports` | account_id, lead_id, created_by_id, company_name, provider, model, input, report, evidence_quality, input_tokens, output_tokens, crm_saved_at, is_synthetic, workspace_id, id, created_at, updated_at | - |
| `assignment_history` | lead_id, from_user_id, to_user_id, rule_name, reason, workspace_id, id, created_at, updated_at | - |
| `audit_logs` | user_id, action, entity_type, entity_id, meta, request_id, workspace_id, id, created_at, updated_at | - |
| `automation_workflows` | name, description, trigger, conditions, actions, enabled, schedule_minutes, next_run_at, last_run_at, is_synthetic, workspace_id, id, created_at, updated_at | - |
| `buying_committee_members` | committee_id, contact_id, role, workspace_id, id, created_at, updated_at | (committee_id, contact_id) |
| `buying_committees` | account_id, name, workspace_id, id, created_at, updated_at | (account_id) |
| `buying_signals` | account_id, lead_id, signal_type, description, source, occurred_at, confidence, priority, recommended_action, dedupe_key, is_synthetic, workspace_id, id, created_at, updated_at | (workspace_id, dedupe_key) |
| `contacts` | account_id, first_name, last_name, job_title, email, phone, external_crm_id, crm_synced_at, crm_hash, is_synthetic, workspace_id, id, created_at, updated_at | (workspace_id, email) |
| `crm_sync_logs` | run_id, mode, direction, object_type, local_id, external_id, operation, error, attempts, resolved_at, workspace_id, id, created_at, updated_at | - |
| `data_sources` | name, type, config, schedule_minutes, next_run_at, watermark, enabled, workspace_id, id, created_at, updated_at | (workspace_id, name) |
| `dead_letters` | workspace_id, task, payload, error, attempts, status, id, created_at, updated_at | - |
| `error_logs` | workspace_id, source, message, request_id, id, created_at, updated_at | - |
| `integrations` | provider, status, config, cursors, last_sync_at, last_error, workspace_id, id, created_at, updated_at | (workspace_id, provider) |
| `lead_scores` | lead_id, score, classification, breakdown, missing, recommendation, trigger, workspace_id, id, created_at, updated_at | - |
| `leads` | first_name, last_name, job_title, company_name, email, phone, website, industry, company_size, location, source, source_ref, ingested_at, annual_revenue_range, score, classification, status, data_quality, notes, last_activity_at, external_crm_id, crm_synced_at, crm_hash, is_synthetic, account_id, assigned_to_id, workspace_id, id, created_at, updated_at | (workspace_id, email) |
| `llm_usage` | provider, model, operation, input_tokens, output_tokens, cost_usd, workspace_id, id, created_at, updated_at | - |
| `mock_crm_records` | object_type, external_id, properties, modified_at, workspace_id, id, created_at, updated_at | (workspace_id, object_type, external_id) |
| `notifications` | user_id, event, severity, title, body, link, fields, read_at, dedupe_key, slack_status, workspace_id, id, created_at, updated_at | (workspace_id, dedupe_key) |
| `opportunities` | name, account_id, contact_id, lead_id, owner_id, amount, currency, probability, expected_close_date, stage, next_action, last_activity_at, closed_at, external_crm_id, crm_synced_at, crm_hash, is_synthetic, workspace_id, id, created_at, updated_at | - |
| `opportunity_stage_history` | opportunity_id, from_stage, to_stage, amount, changed_by_id, workspace_id, id, created_at, updated_at | - |
| `outreach_drafts` | lead_id, research_id, created_by_id, draft_type, tone, variant, subject, body, status, provider, model, warnings, params, workspace_id, id, created_at, updated_at | - |
| `pipeline_errors` | run_id, row_number, kind, reasons, raw, workspace_id, id, created_at, updated_at | - |
| `pipeline_runs` | data_source_id, pipeline_name, source_type, status, idempotency_key, trigger, payload, extracted, transformed, inserted, updated, duplicates, failed, avg_quality, attempts, started_at, finished_at, duration_ms, error, is_synthetic, workspace_id, id, created_at, updated_at | (workspace_id, idempotency_key) |
| `routing_rules` | name, priority, conditions, strategy, assignee_ids, enabled, workspace_id, id, created_at, updated_at | - |
| `scheduled_jobs` | name, task, interval_seconds, next_run_at, last_run_at, run_count, enabled, id, created_at, updated_at | (name) |
| `user_sessions` | user_id, workspace_id, token_hash, expires_at, id, created_at, updated_at | (token_hash) |
| `users` | email, full_name, password_hash, job_title, timezone, is_active, id, created_at, updated_at | (email) |
| `webhook_events` | provider, external_event_id, event_type, payload, status, error, processed_at, workspace_id, id, created_at, updated_at | (workspace_id, provider, external_event_id) |
| `workflow_executions` | kind, name, workflow_id, lead_id, created_by_id, status, trigger, context, steps, result, error, attempts, idempotency_key, is_test, started_at, finished_at, duration_ms, is_synthetic, workspace_id, id, created_at, updated_at | (workspace_id, idempotency_key) |
| `workspace_members` | user_id, role, territories, industries, capacity, is_available, receives_leads, last_assigned_at, workspace_id, id, created_at, updated_at | (workspace_id, user_id) |
| `workspaces` | name, slug, is_demo, settings, id, created_at, updated_at | (slug) |
<!-- tables:end -->

## Rules the database enforces

- One lead per email address and workspace.
- One account per website domain and workspace.
- One buying signal, webhook event, notification and CRM mapping per dedupe key.
- One workflow execution and pipeline run per idempotency key.

Because these are database constraints, two workers that run at the same moment cannot create duplicates.

## Migrations

```bash
make migrate                                           # apply
cd backend && alembic revision --autogenerate -m "..." # create after a model change
```

`scheduled_jobs` holds system-wide jobs. LangGraph creates its own `checkpoint*` tables during `migrate`.

## Reporting

[analytics.sql](analytics.sql) has ready-to-run business queries.
