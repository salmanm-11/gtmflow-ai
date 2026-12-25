/** Views used by more than one page: activity feed, drafts, research report, execution steps and conditions. */
import { Ban, Check, CircleAlert, CircleCheck, CircleDashed, CircleMinus, Clock, Copy, LoaderCircle, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { useAction, useCan } from '@/hooks'
import { api } from '@/services/api'
import type { Activity, Condition, Draft, Execution, Report, Step } from '@/types'
import { ago, cn, copyText, dateTime, duration, label } from '@/utils'
import { CLASSES, INDUSTRIES, SIGNALS, SIZES, SOURCES, STATUSES } from '@/utils/options'
import { Empty, Provider, Sample, Status } from './common'
import { Badge, Button, Card, Confirm, Field, Input, Modal, Select, Textarea } from './ui'

export async function copy(text: string) {
  try { await copyText(text); toast.success('Copied') } catch { toast.error('Copying is blocked by the browser') }
}

export function ActivityList({ items }: { items: Activity[] }) {
  if (!items.length) return <Empty title="No activity yet" text="Calls, emails, score changes and syncs will appear here." />
  return (
    <ol className="divide-y px-4">
      {items.map((a) => (
        <li key={a.id} className="flex gap-3 py-2.5">
          <span className="mt-1.5 size-2 shrink-0 rounded-full bg-brand" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="break-words">{a.lead_id ? <Link className="hover:underline" to={`/leads/${a.lead_id}`}>{a.title}</Link> : a.title}</p>
            {a.description && <p className="mt-0.5 text-xs break-words whitespace-pre-wrap text-ink-2">{a.description}</p>}
            <p className="mt-0.5 text-xs text-ink-2">{label(a.type)}{a.user && ` by ${a.user.full_name}`}, <time dateTime={a.occurred_at} title={dateTime(a.occurred_at)}>{ago(a.occurred_at)}</time></p>
          </div>
        </li>
      ))}
    </ol>
  )
}

export function DraftCard({ draft, showLead }: { draft: Draft; showLead?: boolean }) {
  const can = useCan()
  const [editing, setEditing] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [subject, setSubject] = useState(draft.subject)
  const [body, setBody] = useState(draft.body)
  const refresh = ['/outreach', '/leads']
  const save = useAction((patch: Partial<Draft>) => api.patch<Draft>(`/outreach/${draft.id}`, patch), {
    success: (d) => (d.status === 'approved' ? 'Draft approved. Nothing was sent.' : d.status === 'rejected' ? 'Draft rejected' : 'Draft saved'), refresh, onDone: () => setEditing(false),
  })
  const remove = useAction(() => api.delete(`/outreach/${draft.id}`), { success: 'Draft deleted', refresh, onDone: () => setRemoving(false) })
  return (
    <Card className="flex flex-col p-4">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge>{label(draft.draft_type)}</Badge><Badge>{label(draft.tone)}</Badge><Status value={draft.status} /><Provider provider={draft.provider} model={draft.model} />
        <span className="ml-auto text-xs text-ink-2">Version {draft.variant}, {ago(draft.created_at)}</span>
      </div>
      {showLead && draft.lead && <Link className="mt-2 text-xs text-brand-ink hover:underline" to={`/leads/${draft.lead.id}?tab=outreach`}>{draft.lead.first_name} {draft.lead.last_name}, {draft.lead.company_name}</Link>}
      {draft.subject && <p className="mt-3 font-medium break-words">{draft.subject}</p>}
      <p className="mt-2 flex-1 leading-relaxed break-words whitespace-pre-wrap">{draft.body}</p>
      {draft.warnings.length > 0 && <ul className="mt-3 space-y-1 rounded-lg bg-warn-soft p-2.5 text-xs text-warn">{draft.warnings.map((w) => <li key={w}>Check before use: {w}</li>)}</ul>}
      <div className="mt-4 flex flex-wrap gap-1.5 border-t pt-3">
        {can('ai:approve') && draft.status !== 'approved' && <Button size="sm" variant="soft" busy={save.isPending} onClick={() => save.mutate({ status: 'approved' })}><Check />Approve</Button>}
        {can('ai:approve') && draft.status !== 'rejected' && <Button size="sm" variant="outline" disabled={save.isPending} onClick={() => save.mutate({ status: 'rejected' })}><X />Reject</Button>}
        <Button size="sm" variant="ghost" onClick={() => { setSubject(draft.subject); setBody(draft.body); setEditing(true) }}><Pencil />Edit</Button>
        <Button size="sm" variant="ghost" onClick={() => copy(draft.subject ? `${draft.subject}\n\n${draft.body}` : draft.body)}><Copy />Copy</Button>
        <Button size="iconSm" variant="ghost" className="ml-auto" aria-label="Delete draft" onClick={() => setRemoving(true)}><Trash2 /></Button>
      </div>
      <Modal open={editing} onClose={() => setEditing(false)} title="Edit draft" description="Edited text needs a new approval." wide
        footer={<><Button variant="outline" onClick={() => setEditing(false)}>Cancel</Button><Button busy={save.isPending} disabled={!body.trim()} onClick={() => save.mutate({ subject, body })}>Save draft</Button></>}>
        <div className="grid gap-4">
          <Field label="Subject">{(id) => <Input id={id} value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} />}</Field>
          <Field label="Message">{(id) => <Textarea id={id} className="min-h-64" value={body} maxLength={5000} onChange={(e) => setBody(e.target.value)} />}</Field>
        </div>
      </Modal>
      <Confirm open={removing} onClose={() => setRemoving(false)} onConfirm={() => remove.mutate(undefined)} busy={remove.isPending} title="Delete this draft?" text="The draft cannot be restored." />
    </Card>
  )
}

const Bullets = ({ items, none = 'None found' }: { items: string[]; none?: string }) =>
  items.length ? <ul className="list-disc space-y-1 pl-4 marker:text-ink-2">{items.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="text-ink-2">{none}</p>
const Block = ({ title, children }: { title: string; children: ReactNode }) => <div className="min-w-0 break-words"><h3 className="mb-1.5 text-xs font-semibold text-ink-2">{title}</h3><div className="leading-relaxed">{children}</div></div>

const SourceLink = ({ url, title }: { url: string; title?: string }) =>
  /^https?:\/\//.test(url) ? <a className="break-all text-brand-ink underline-offset-2 hover:underline" href={url} target="_blank" rel="noopener noreferrer nofollow">{title ?? url}</a> : <span>{title ?? label(url)}</span>

export function reportToMarkdown(r: Report) {
  const b = r.report, list = (items: string[]) => (items.length ? items.map((i) => `- ${i}`).join('\n') : 'None found')
  return [`# ${r.company_name}`, `Generated ${dateTime(r.created_at)} by ${r.provider === 'demo' ? 'simulated AI (demo mode)' : r.model}. Evidence quality: ${r.evidence_quality}.`,
    `## Company overview\n${b.company_overview}`, `## Industry analysis\n${b.industry_analysis}`, `## Products and services\n${list(b.products_and_services)}`, `## Target customers\n${list(b.target_customers)}`,
    `## Company data\n- Employees: ${b.employee_count}\n- Revenue: ${b.annual_revenue}\n- Recent funding: ${b.recent_funding}`,
    `## Verified facts\n${list(b.verified_facts.map((f) => `${f.statement} (${f.source})`))}`, `## Hypotheses: business challenges\n${list(b.business_challenges)}`, `## Hypotheses: pain points\n${list(b.pain_points)}`,
    `## Buying signals\n${list(b.buying_signals.map((s) => `${label(s.signal_type)}: ${s.description} (${s.source})`))}`, `## Likely decision makers\n${list(b.decision_maker_roles)}`,
    `## Product fit: ${b.product_fit_rating}\n${b.product_fit_analysis}`, `## Recommended approach\n${b.recommended_approach}`, `## Outreach suggestions\n${list(b.outreach_suggestions)}`,
    `## Discovery questions\n${list(b.discovery_questions)}`, `## Sources\n${list(b.sources.map((s) => `${s.title}: ${s.url}`))}`].join('\n\n')
}

export function ReportView({ report: r }: { report: Report }) {
  const b = r.report
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-1.5">
        <Provider provider={r.provider} model={r.model} />{r.is_synthetic && <Sample />}
        <Badge tone={r.evidence_quality === 'high' ? 'good' : r.evidence_quality === 'medium' ? 'warn' : 'neutral'}>{label(r.evidence_quality)} evidence</Badge>
        {r.crm_saved_at && <Badge tone="good">Saved to CRM</Badge>}
        <span className="text-xs text-ink-2">{dateTime(r.created_at)}{r.input_tokens + r.output_tokens > 0 && `, ${(r.input_tokens + r.output_tokens).toLocaleString()} tokens`}</span>
      </div>
      <div className="grid gap-5 md:grid-cols-2">
        <Block title="Company overview">{b.company_overview}</Block><Block title="Industry analysis">{b.industry_analysis}</Block>
        <Block title="Products and services"><Bullets items={b.products_and_services} none="Unknown" /></Block><Block title="Target customers"><Bullets items={b.target_customers} none="Unknown" /></Block>
      </div>
      <dl className="grid gap-3 rounded-lg border p-3 sm:grid-cols-3">{[['Employees', b.employee_count], ['Annual revenue', b.annual_revenue], ['Recent funding', b.recent_funding]].map(([k, v]) => <div key={k}><dt className="text-xs text-ink-2">{k}</dt><dd className={cn('font-medium', v === 'Unknown' && 'text-ink-2')}>{v}</dd></div>)}</dl>
      <section className="rounded-lg border p-4">
        <h3 className="mb-2 flex items-center gap-1.5 font-semibold"><CircleCheck className="size-4 text-good" />Verified facts</h3>
        {b.verified_facts.length ? <ul className="space-y-2">{b.verified_facts.map((f) => <li key={f.statement}>{f.statement}<span className="block text-xs text-ink-2">Source: <SourceLink url={f.source} /></span></li>)}</ul> : <p className="text-ink-2">No fact could be tied to a source.</p>}
        {b.unverified_claims.length > 0 && <div className="mt-3 border-t pt-3"><p className="mb-1 text-xs font-medium text-warn">Removed from the facts because no source supports them</p><Bullets items={b.unverified_claims} /></div>}
      </section>
      <section className="rounded-lg border border-dashed p-4">
        <h3 className="flex items-center gap-1.5 font-semibold"><CircleDashed className="size-4 text-warn" />AI hypotheses</h3>
        <p className="mb-3 text-xs text-ink-2">Ideas to test in a conversation, not facts.</p>
        <div className="grid gap-5 md:grid-cols-2"><Block title="Business challenges"><Bullets items={b.business_challenges} /></Block><Block title="Pain points"><Bullets items={b.pain_points} /></Block></div>
      </section>
      <Block title="Buying signals"><Bullets items={b.buying_signals.map((s) => `${label(s.signal_type)}: ${s.description} (${s.confidence} confidence, ${s.source})`)} none="No sourced signals found" /></Block>
      <div className="grid gap-5 md:grid-cols-2">
        <Block title={`Product fit: ${b.product_fit_rating}`}>{b.product_fit_analysis}</Block><Block title="Recommended approach">{b.recommended_approach}</Block>
        <Block title="Likely decision makers"><Bullets items={b.decision_maker_roles} /></Block><Block title="Outreach suggestions"><Bullets items={b.outreach_suggestions} /></Block>
        <Block title="Discovery questions"><Bullets items={b.discovery_questions} /></Block>
        <Block title="Sources">{b.sources.length ? <ul className="space-y-1">{b.sources.map((s) => <li key={s.url}><SourceLink url={s.url} title={s.title} /></li>)}</ul> : <p className="text-ink-2">No external sources</p>}</Block>
      </div>
    </div>
  )
}

export const ACTIVE = ['queued', 'running']
function StepIcon({ status }: { status: string }) {
  if (status === 'completed') return <CircleCheck className="size-5 text-good" />
  if (status === 'running') return <LoaderCircle className="size-5 animate-spin text-brand" />
  if (status === 'failed') return <CircleAlert className="size-5 text-bad" />
  if (status === 'waiting') return <Clock className="size-5 text-warn" />
  if (status === 'cancelled') return <Ban className="size-5 text-ink-2" />
  return status === 'skipped' ? <CircleMinus className="size-5 text-ink-2" /> : <CircleDashed className="size-5 text-ink-2" />
}
export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol>
      {steps.map((s, i) => (
        <li key={s.name} className="relative flex gap-3 pb-4 last:pb-0">
          {i < steps.length - 1 && <span className={cn('absolute top-6 bottom-1 left-2.5 w-px', s.status === 'completed' ? 'bg-good' : 'bg-line')} aria-hidden />}
          <span className="shrink-0"><StepIcon status={s.status} /></span>
          <div className="min-w-0 flex-1">
            <p className={cn('font-medium', s.status === 'pending' && 'text-ink-2')}>{s.label}<span className="ml-2 text-xs font-normal text-ink-2">{label(s.status)}{s.duration_ms != null && `, ${duration(s.duration_ms)}`}{s.runs > 1 && `, ${s.runs} attempts`}</span></p>
            {s.detail && <p className="text-xs break-words text-ink-2">{s.detail}</p>}
          </div>
        </li>
      ))}
    </ol>
  )
}

/** Retry, cancel and the decision buttons for one execution. */
export function ExecutionActions({ execution: ex }: { execution: Execution }) {
  const can = useCan()
  const refresh = ['/executions', '/leads', '/outreach', '/research', '/monitoring', '/dashboard', '/scoring']
  const decide = useAction((approved: boolean) => api.post<{ message: string }>(`/agent/${ex.id}/decision`, { approved }), { success: (r) => r.message, refresh })
  const act = useAction((verb: 'retry' | 'cancel') => api.post<Execution>(`/executions/${ex.id}/${verb}`), { success: (r) => (r.status === 'cancelled' ? 'Execution cancelled' : 'Resuming from the failed step'), refresh })
  return (
    <div className="flex flex-wrap gap-2">
      {ex.status === 'waiting_approval' && (can('ai:approve')
        ? <><Button size="sm" busy={decide.isPending} onClick={() => decide.mutate(true)}><Check />Approve and update CRM</Button><Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate(false)}><X />Reject</Button></>
        : <span className="text-xs text-ink-2">Waiting for a manager or account executive to approve</span>)}
      {ex.status === 'failed' && !ex.is_synthetic && can('ai:approve') && <Button size="sm" busy={act.isPending} onClick={() => act.mutate('retry')}>Resume from failed step</Button>}
      {[...ACTIVE, 'waiting_approval'].includes(ex.status) && !ex.is_synthetic && <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate('cancel')}><Ban />Cancel</Button>}
    </div>
  )
}

const VALUES: Record<string, string[]> = { industry: INDUSTRIES, company_size: SIZES, status: STATUSES, signal_type: SIGNALS, source: SOURCES, classification: CLASSES }
const OPS: Record<string, string[]> = { score: ['gte', 'gt', 'lt', 'lte', 'eq'], company_size: ['eq', 'neq', 'gte', 'lte', 'in'] }
export const describe = (c: Condition) => `${label(c.field)} ${label(c.op)} ${Array.isArray(c.value) ? c.value.map(label).join(', ') : label(String(c.value))}`

export function Conditions({ value, onChange }: { value: Condition[]; onChange: (value: Condition[]) => void }) {
  const set = (i: number, patch: Partial<Condition>) => onChange(value.map((c, j) => (i === j ? { ...c, ...patch } : c)))
  const first = (field: string) => (field === 'score' ? 80 : VALUES[field]?.[0] ?? '')
  return (
    <div className="grid gap-2">
      {value.map((c, i) => {
        const options = VALUES[c.field]
        return (
          <div key={i} className="grid grid-cols-[1fr_1fr_1fr_auto] gap-2">
            <Select aria-label="Condition field" value={c.field} onChange={(e) => set(i, { field: e.target.value, op: OPS[e.target.value]?.[0] ?? 'eq', value: first(e.target.value) })}>
              {['score', 'industry', 'company_size', 'status', 'signal_type', 'location', 'source', 'classification'].map((f) => <option key={f} value={f}>{label(f)}</option>)}
            </Select>
            <Select aria-label="Condition operator" value={c.op} onChange={(e) => set(i, { op: e.target.value, value: e.target.value === 'in' ? [String(c.value)] : Array.isArray(c.value) ? c.value[0] ?? '' : c.value })}>
              {(OPS[c.field] ?? ['eq', 'neq', 'in']).map((o) => <option key={o} value={o}>{label(o)}</option>)}
            </Select>
            {c.op === 'in' && options ? (
              <select multiple aria-label="Condition values" className="h-24 rounded-lg border bg-surface px-2 py-1 text-sm" value={c.value as string[]} onChange={(e) => set(i, { value: [...e.target.selectedOptions].map((o) => o.value) })}>{options.map((o) => <option key={o} value={o}>{label(o)}</option>)}</select>
            ) : options ? (
              <Select aria-label="Condition value" value={String(c.value)} onChange={(e) => set(i, { value: e.target.value })}>{options.map((o) => <option key={o} value={o}>{label(o)}</option>)}</Select>
            ) : c.field === 'score' ? (
              <Input aria-label="Condition value" type="number" required min={0} max={100} value={String(c.value)} onChange={(e) => set(i, { value: Number(e.target.value) })} />
            ) : (
              <Input aria-label="Condition value" required maxLength={300} placeholder={c.op === 'in' ? 'Comma-separated' : ''} value={Array.isArray(c.value) ? c.value.join(',') : String(c.value)} onChange={(e) => set(i, { value: c.op === 'in' ? e.target.value.split(',') : e.target.value })} />
            )}
            <Button variant="ghost" size="icon" aria-label="Remove condition" onClick={() => onChange(value.filter((_, j) => j !== i))}><Trash2 /></Button>
          </div>
        )
      })}
      <div><Button variant="outline" size="sm" disabled={value.length >= 10} onClick={() => onChange([...value, { field: 'score', op: 'gte', value: 80 }])}><Plus />Add condition</Button></div>
    </div>
  )
}
