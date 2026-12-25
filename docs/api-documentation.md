# API

Interactive documentation: <http://localhost:3080/docs> (Swagger UI). The endpoint list below is generated from the code.

## Sign in

```bash
TOKEN=$(curl -s http://localhost:3080/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@northwind.example.com","password":"GtmFlow-demo-2026"}' | jq -r .token)
```

Send `Authorization: Bearer $TOKEN` with each request. Browsers use the session cookie instead. Requests that change data with a cookie also need the header `X-Requested-With: gtmflow`.

## Examples

Create a lead:

```bash
curl -s http://localhost:3080/api/v1/leads -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"first_name":"Ada","last_name":"Reid","email":"ada.reid@harbor-labs.example.com","company_name":"Harbor Labs","industry":"SaaS"}'
```

Import a file, then follow the run:

```bash
curl -s http://localhost:3080/api/v1/leads/import -H "Authorization: Bearer $TOKEN" -F file=@data/sample_leads_messy.csv
curl -s http://localhost:3080/api/v1/pipelines/RUN_ID -H "Authorization: Bearer $TOKEN"
```

Send a signed lead webhook. An administrator finds the secret under Settings > Integrations.

```bash
BODY='{"first_name":"Ada","last_name":"Reid","email":"ada@harbor-labs.example.com","company_name":"Harbor Labs"}'
TS=$(date +%s)
SIG=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | sed 's/.* //')
curl -s http://localhost:3080/api/v1/webhooks/leads -H 'Content-Type: application/json' \
  -H "X-Workspace: northwind-demo" -H "X-Timestamp: $TS" -H "X-Signature: $SIG" -H "X-Event-Id: evt-1" -d "$BODY"
```

Sending the same `X-Event-Id` again returns `{"status":"duplicate"}`.

## Conventions

Lists accept `page` and `page_size` and return `items`, `total`, `page` and `page_size`.

Errors always have the same shape:

```json
{"error": {"code": "not_found", "message": "Lead not found", "details": null, "request_id": "..."}}
```

| Status | Meaning |
|---|---|
| 422 | The input is not valid |
| 401, 403 | Not signed in, or the role has no permission |
| 404 | Not found, or it belongs to another workspace |
| 409 | Conflict, such as a duplicate email |
| 402 | The monthly AI budget is used up |
| 424 | The integration has no credentials |
| 429 | Too many attempts |
| 502, 503 | An outside service or the database is unavailable |

`GET /metrics` returns Prometheus metrics. Set `METRICS_TOKEN` to protect it.

## Endpoints

<!-- endpoints:start -->
### Health

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | The process is up. |
| `GET` | `/health/ready` | The API can serve traffic. Redis is required only when Celery is used. |

### Authentication

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/auth/register` | Register |
| `POST` | `/api/v1/auth/login` | Login |
| `POST` | `/api/v1/auth/logout` | Logout |
| `GET` | `/api/v1/auth/me` | Me |
| `PATCH` | `/api/v1/auth/me` | Update Profile |
| `POST` | `/api/v1/auth/password` | Change Password |
| `POST` | `/api/v1/workspaces` | New Workspace |
| `POST` | `/api/v1/workspaces/{workspace_id}/switch` | Switch Workspace |
| `GET` | `/api/v1/members` | Members |
| `POST` | `/api/v1/members` | Create a user with a starting password. Existing users must be added by the operator. |
| `PATCH` | `/api/v1/members/{member_id}` | Update Member |
| `DELETE` | `/api/v1/members/{member_id}` | Remove Member |

### Leads

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/leads` | List Leads |
| `POST` | `/api/v1/leads` | Create |
| `GET` | `/api/v1/leads/export` | Stream the filtered leads as CSV. |
| `POST` | `/api/v1/leads/import` | Upload a CSV or JSON file. Processing runs in the background; poll the returned run. |
| `POST` | `/api/v1/leads/bulk` | Bulk |
| `GET` | `/api/v1/leads/{lead_id}` | Read |
| `PATCH` | `/api/v1/leads/{lead_id}` | Patch |
| `DELETE` | `/api/v1/leads/{lead_id}` | Delete |
| `POST` | `/api/v1/leads/{lead_id}/assign` | Assign |
| `POST` | `/api/v1/leads/{lead_id}/enrich` | Fill gaps from verified account data. For new facts, run the research agent. |
| `POST` | `/api/v1/leads/{lead_id}/crm-sync` | Sync |
| `GET` | `/api/v1/leads/{lead_id}/activities` | Activities |
| `POST` | `/api/v1/leads/{lead_id}/notes` | Add Note |
| `GET` | `/api/v1/leads/{lead_id}/assignments` | Who had this lead, and the routing reason for each change. |
| `GET` | `/api/v1/leads/{lead_id}/crm-history` | Crm History |

### Accounts

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/accounts` | List Accounts |
| `POST` | `/api/v1/accounts` | Create Account |
| `GET` | `/api/v1/accounts/{account_id}` | The account with everything linked to it. |
| `PATCH` | `/api/v1/accounts/{account_id}` | Update Account |
| `DELETE` | `/api/v1/accounts/{account_id}` | Delete Account |
| `POST` | `/api/v1/accounts/{account_id}/committee` | Add To Committee |
| `DELETE` | `/api/v1/committee-members/{member_id}` | Remove From Committee |

### Contacts

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/contacts` | List Contacts |
| `POST` | `/api/v1/contacts` | Create Contact |
| `PATCH` | `/api/v1/contacts/{contact_id}` | Update Contact |
| `DELETE` | `/api/v1/contacts/{contact_id}` | Delete Contact |

### Sales pipeline

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/opportunities` | List Opportunities |
| `POST` | `/api/v1/opportunities` | Create Opportunity |
| `PATCH` | `/api/v1/opportunities/{opportunity_id}` | Update Opportunity |
| `DELETE` | `/api/v1/opportunities/{opportunity_id}` | Delete Opportunity |
| `GET` | `/api/v1/opportunities/{opportunity_id}/history` | Opportunity History |
| `POST` | `/api/v1/opportunities/{opportunity_id}/next-step` | AI recommendation. It is returned for review and saved only when the user applies it. |

### Buying signals

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/signals` | List Signals |
| `POST` | `/api/v1/signals` | Create Signal |

### Activities

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/activities` | List Activities |

### Search

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/search` | Search |

### AI research

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/research/generate` | Generate Research |
| `GET` | `/api/v1/research` | List Research |
| `GET` | `/api/v1/research/usage` | Usage |
| `GET` | `/api/v1/research/{report_id}` | Read Research |
| `POST` | `/api/v1/research/{report_id}/save-to-crm` | An explicit user action is the approval for this CRM write. |

### Research agent

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/agent/nodes` | Nodes |
| `POST` | `/api/v1/agent/run` | Run Agent |
| `POST` | `/api/v1/agent/{execution_id}/decision` | Decide |

### Outreach

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/outreach/generate` | Generate Outreach |
| `GET` | `/api/v1/outreach` | List Outreach |
| `PATCH` | `/api/v1/outreach/{draft_id}` | Update Draft |
| `DELETE` | `/api/v1/outreach/{draft_id}` | Delete Draft |

### Lead scoring

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/scoring/config` | Read Scoring |
| `PUT` | `/api/v1/scoring/config` | Save Scoring |
| `POST` | `/api/v1/scoring/calculate` | Calculate |
| `GET` | `/api/v1/scoring/{lead_id}` | Read Score |
| `POST` | `/api/v1/scoring/{lead_id}/explain` | AI wording for a score that was already calculated by fixed rules. |

### Lead routing

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/routing/rules` | List Rules |
| `POST` | `/api/v1/routing/rules` | Create Rule |
| `PUT` | `/api/v1/routing/rules/{rule_id}` | Update Rule |
| `DELETE` | `/api/v1/routing/rules/{rule_id}` | Delete Rule |

### Automations

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/automations` | List Workflows |
| `POST` | `/api/v1/automations` | Create |
| `GET` | `/api/v1/automations/schema` | The allowlist the workflow builder is limited to. |
| `PUT` | `/api/v1/automations/{workflow_id}` | Update |
| `PATCH` | `/api/v1/automations/{workflow_id}` | Toggle |
| `DELETE` | `/api/v1/automations/{workflow_id}` | Delete |
| `POST` | `/api/v1/automations/{workflow_id}/test` | Dry run: evaluates the conditions and lists the actions without running them. |
| `POST` | `/api/v1/automations/{workflow_id}/run` | Run now, without checking conditions. |
| `GET` | `/api/v1/executions` | Executions |
| `GET` | `/api/v1/executions/{execution_id}` | Read Execution |
| `POST` | `/api/v1/executions/{execution_id}/retry` | Resume from the step that failed. Completed steps are not repeated. |
| `POST` | `/api/v1/executions/{execution_id}/cancel` | Cancel |

### Data pipelines

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/pipelines/sources` | Sources |
| `POST` | `/api/v1/pipelines/sources` | Create Source |
| `PUT` | `/api/v1/pipelines/sources/{source_id}` | Update Source |
| `DELETE` | `/api/v1/pipelines/sources/{source_id}` | Delete Source |
| `POST` | `/api/v1/pipelines/run` | Run Pipeline |
| `GET` | `/api/v1/pipelines/history` | History |
| `GET` | `/api/v1/pipelines/{run_id}` | Read Run |
| `GET` | `/api/v1/pipelines/{run_id}/errors` | Run Errors |
| `POST` | `/api/v1/pipelines/{run_id}/retry` | Retry Pipeline |

### CRM integration

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/integrations/hubspot` | Hubspot |
| `PUT` | `/api/v1/integrations/hubspot` | Save Hubspot |
| `POST` | `/api/v1/integrations/hubspot/test` | Test Hubspot |
| `POST` | `/api/v1/integrations/hubspot/sync` | Queue an incremental synchronization and return the run to follow. |
| `GET` | `/api/v1/integrations/hubspot/logs` | Sync Logs |
| `POST` | `/api/v1/integrations/hubspot/retry-failed` | Retry Sync |

### Webhooks

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/webhooks/hubspot` | Signed with HubSpot's v3 scheme. Only the live workspace receives these events. |
| `POST` | `/api/v1/webhooks/leads` | Signature: hex HMAC-SHA256 of `{timestamp}.{body}` with the workspace webhook secret. |

### Notifications

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/notifications` | Notifications |
| `POST` | `/api/v1/notifications/read` | Mark Read |

### Workspace

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/settings` | Read Settings |
| `PUT` | `/api/v1/settings/notifications` | Save Notifications |
| `POST` | `/api/v1/settings/notifications/test` | Test Notification |
| `GET` | `/api/v1/settings/webhook` | Webhook Details |
| `GET` | `/api/v1/audit-logs` | Audit Logs |

### Dashboard

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/dashboard` | Dashboard |

### Analytics

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/analytics` | Analytics |

### Monitoring

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/monitoring` | Monitoring |
| `POST` | `/api/v1/monitoring/dead-letters/{letter_id}/retry` | Retry Dead Letter |
<!-- endpoints:end -->
