export type Id = string
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface UserRef { id: Id; full_name: string }
export interface User { id: Id; email: string; full_name: string; job_title: string | null; timezone: string }
export interface Workspace { id: Id; name: string; slug: string; is_demo: boolean }
export interface Me { user: User; workspace: Workspace; workspaces: Workspace[]; role: string; permissions: string[]; mode: 'demo' | 'live'; ai_provider: string }
export interface Message { message: string; details?: Record<string, unknown> | null }
export interface Member { id: Id; user: User; role: string; territories: string[]; industries: string[]; capacity: number; is_available: boolean; receives_leads: boolean }

export interface Lead {
  id: Id; created_at: string; updated_at: string; first_name: string; last_name: string; job_title: string | null; company_name: string; email: string
  phone: string | null; website: string | null; industry: string | null; company_size: string | null; location: string | null; source: string
  annual_revenue_range: string | null; score: number | null; classification: string | null; status: string; data_quality: number | null; notes: string | null
  last_activity_at: string | null; external_crm_id: string | null; crm_synced_at: string | null; is_synthetic: boolean; account_id: Id | null; assigned_to: UserRef | null
}
export interface Account {
  id: Id; created_at: string; name: string; domain: string | null; industry: string | null; company_size: string | null; annual_revenue_range: string | null
  country: string | null; owner: UserRef | null; notes: string | null; external_crm_id: string | null; is_synthetic: boolean
}
export interface Contact {
  id: Id; created_at: string; first_name: string; last_name: string; job_title: string | null; email: string; phone: string | null
  account: { id: Id; name: string } | null; external_crm_id: string | null; is_synthetic: boolean
}
export interface Opportunity {
  id: Id; created_at: string; name: string; account: { id: Id; name: string }; contact: { id: Id; first_name: string; last_name: string } | null; lead_id: Id | null
  owner: UserRef | null; amount: number; currency: string; probability: number; expected_close_date: string | null; stage: string; next_action: string | null
  last_activity_at: string | null; weighted_amount: number; is_synthetic: boolean
}
export interface Activity { id: Id; type: string; title: string; description: string | null; occurred_at: string; lead_id: Id | null; account_id: Id | null; user: UserRef | null; is_synthetic: boolean }
export interface Signal {
  id: Id; account: { id: Id; name: string }; lead: { id: Id; first_name: string; last_name: string } | null; signal_type: string; description: string; source: string
  occurred_at: string; confidence: string; priority: string; recommended_action: string | null; is_synthetic: boolean
}
export interface Factor { key: string; label: string; points: number; max_points: number; reason: string }
export interface ScoreDetail {
  current: { score: number; classification: string; breakdown: Factor[]; missing: string[]; recommendation: string | null; created_at: string }
  history: { id: Id; score: number; classification: string; trigger: string; created_at: string }[]
}
export interface ReportSummary { id: Id; created_at: string; company_name: string; lead_id: Id | null; provider: string; evidence_quality: string; is_synthetic: boolean }
export interface ReportBody {
  company_overview: string; industry_analysis: string; products_and_services: string[]; target_customers: string[]; employee_count: string; annual_revenue: string
  recent_funding: string; verified_facts: { statement: string; source: string; evidence: string }[]; unverified_claims: string[]; business_challenges: string[]
  pain_points: string[]; buying_signals: { signal_type: string; description: string; source: string; confidence: string }[]; decision_maker_roles: string[]
  product_fit_rating: string; product_fit_analysis: string; recommended_approach: string; outreach_suggestions: string[]; discovery_questions: string[]
  sources: { title: string; url: string }[]; generated_at: string
}
export interface Report extends ReportSummary { account_id: Id | null; model: string; input: Record<string, unknown>; report: ReportBody; input_tokens: number; output_tokens: number; crm_saved_at: string | null }
export interface Draft {
  id: Id; created_at: string; lead: { id: Id; first_name: string; last_name: string; company_name: string } | null; draft_type: string; tone: string; variant: number
  subject: string; body: string; status: string; provider: string; model: string; warnings: string[]
}
export interface Step { name: string; label: string; status: string; detail?: string; runs: number; duration_ms?: number | null; started_at?: string }
export interface Execution {
  id: Id; created_at: string; kind: string; name: string; workflow_id: Id | null; lead_id: Id | null; status: string; trigger: string; steps: Step[]
  result: { outcome?: string; research_id?: Id; draft_ids?: Id[]; score?: number; warnings?: string[]; possible_duplicates?: Id[] }
  error: string | null; attempts: number; duration_ms: number | null; is_synthetic: boolean
}
export interface Condition { field: string; op: string; value: string | number | string[] }
export interface Action { type: string; params: Record<string, string | number | undefined> }
export interface Workflow {
  id: Id; name: string; description: string | null; trigger: string; conditions: Condition[]; actions: Action[]; enabled: boolean
  schedule_minutes: number | null; last_run_at: string | null; next_run_at: string | null; is_synthetic: boolean
}
export interface Rule { id: Id; name: string; priority: number; conditions: Condition[]; strategy: string; assignee_ids: Id[]; enabled: boolean }
export interface PipelineRun {
  id: Id; created_at: string; pipeline_name: string; source_type: string; status: string; trigger: string; extracted: number; transformed: number; inserted: number
  updated: number; duplicates: number; failed: number; avg_quality: number | null; attempts: number; started_at: string | null; duration_ms: number | null
  error: string | null; is_synthetic: boolean
}
export interface Source { id: Id; name: string; type: string; config: Record<string, string | number>; schedule_minutes: number | null; next_run_at: string | null; enabled: boolean; last_run: PipelineRun | null }
export interface PipelineIssue { id: Id; row_number: number; kind: string; reasons: string[]; raw: Record<string, string | null> }
export interface CrmConfig { direction: string; conflict_strategy: string; write_enabled: boolean; mappings: Record<string, Record<string, string>> }
export interface CrmStatus {
  mode: 'demo' | 'live'; configured: boolean; status: string; last_sync_at: string | null; last_error: string | null; open_failures: number; synced: number
  webhooks_configured: boolean; config: CrmConfig
}
export interface SyncLog { id: Id; created_at: string; mode: string; direction: string; object_type: string; external_id: string | null; operation: string; error: string | null; attempts: number; resolved_at: string | null }
export interface Notice { id: Id; created_at: string; event: string; severity: string; title: string; body: string; link: string | null; read_at: string | null; slack_status: string }
export interface Settings {
  mode: string; notifications: { slack_enabled: boolean; slack_events: string[] }; notification_events: Record<string, string>
  integrations: { gemini: { configured: boolean; model: string; live: boolean }; hubspot: { configured: boolean; live: boolean }; slack: { configured: boolean; live: boolean } }
}
export interface Service { status: string; detail?: string; latency_ms?: number }
export interface Monitoring {
  services: Record<string, Service>; api: { requests: number; avg_ms: number | null; p95_ms: number | null; error_rate: number | null }; queue_size: number | null
  workflows: { completed: number; failed: number; active: number; avg_duration_ms: number | null; success_rate: number | null }
  pipelines: { runs: number; failed: number }; webhooks: { received: number; failed: number }
  errors: { id: Id; source: string; message: string; request_id: string | null; created_at: string }[]
  dead_letters: { id: Id; task: string; error: string; attempts: number; created_at: string }[]
  jobs: { id: Id; name: string; interval_seconds: number; next_run_at: string; last_run_at: string | null; run_count: number }[]
}
export interface Dashboard {
  totals: Record<string, number>; pipeline: { currency: string; value: number; weighted: number; deals: number }[]; currency: string
  lead_trend: { date: string; leads: number; qualified: number }[]; sources: { name: string; value: number }[]; funnel: { name: string; value: number }[]
  score_distribution: { bucket: number; value: number }[]; pipeline_trend: { date: string; value: number; weighted: number }[]
  automation_trend: { date: string; completed: number; failed: number }[]; crm_trend: { date: string; synced: number; failed: number }[]
  top_accounts: { id: Id; name: string; industry: string | null; leads: number; best_score: number | null; pipeline_value: number; currency: string; signals: number }[]
  recommendations: { id: Id; name: string; lead_id: Id; lead_name: string; score: number; recommendation: string; signal_type: string | null }[]
  crm: { mode: string; status: string; last_sync_at: string | null }; contains_synthetic_data: boolean
}
export interface Analytics {
  representatives: { id: Id; name: string; capacity: number; is_available: boolean; open_leads: number; converted: number; activities: number; won: number }[]
  sources: { name: string; leads: number; avg_score: number | null; avg_quality: number | null; conversion_rate: number }[]
  industries: { name: string; leads: number; avg_score: number | null }[]; stages: { stage: string; entered: number; won: number }[]
  win_loss: { won: number; lost: number; avg_days_to_close: number | null; win_rate: number | null }; signals: { name: string; value: number }[]
}
