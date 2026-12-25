import { ArrowDown, FlaskConical, Pencil, Play, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { DataTable, Empty, FilterSelect, LeadPicker, Loaded, PageHeader, Pager, Status } from '@/components/common'
import { ACTIVE, Conditions, describe, ExecutionActions, Steps } from '@/components/records'
import { Badge, Button, Card, Confirm, Field, Input, Modal, Select, Switch, Tabs, TabPanel, Textarea } from '@/components/ui'
import { useAction, useApi, useCan, useFilters } from '@/hooks'
import { api } from '@/services/api'
import type { Action, Condition, Execution, Lead, Page, Workflow } from '@/types'
import { ago, dateTime, duration, every, label } from '@/utils'
import { DRAFT_TYPES, STATUSES, TONES } from '@/utils/options'

type Form = Pick<Workflow, 'name' | 'description' | 'trigger' | 'conditions' | 'actions' | 'enabled' | 'schedule_minutes'> & { id?: string }
const BLANK: Form = { name: '', description: null, trigger: 'new_lead_created', conditions: [], actions: [{ type: 'create_notification', params: {} }], enabled: true, schedule_minutes: null }
const LEADLESS = ['scheduled', 'pipeline_completed']

function ActionRow({ action, onChange, onRemove, types, position }: { action: Action; onChange: (a: Action) => void; onRemove?: () => void; types: string[]; position: number }) {
  const param = (key: string, value: string | number | undefined) => onChange({ ...action, params: { ...action.params, [key]: value === '' ? undefined : value } })
  const choose = (key: string, name: string, options: string[], required?: boolean) => <Select aria-label={name} required={required} value={action.params[key] ?? ''} onChange={(e) => param(key, e.target.value)}><option value="">{required ? `Choose ${name.toLowerCase()}` : `${name}: default`}</option>{options.map((o) => <option key={o} value={o}>{label(o)}</option>)}</Select>
  return (
    <li className="grid gap-2 rounded-lg border p-3">
      <div className="flex gap-2"><Select aria-label={`Action ${position}`} value={action.type} onChange={(e) => onChange({ type: e.target.value, params: {} })}>{types.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>{onRemove && <Button variant="ghost" size="icon" aria-label="Remove action" onClick={onRemove}><Trash2 /></Button>}</div>
      {action.type === 'update_status' && choose('status', 'Status', STATUSES, true)}
      {action.type === 'generate_outreach' && <div className="grid grid-cols-2 gap-2">{choose('draft_type', 'Type', DRAFT_TYPES)}{choose('tone', 'Tone', TONES)}</div>}
      {['create_notification', 'create_task'].includes(action.type) && <Input aria-label="Title" placeholder="Title (optional)" maxLength={200} value={action.params.title ?? ''} onChange={(e) => param('title', e.target.value)} />}
      {action.type === 'create_notification' && <Input aria-label="Message" placeholder="Message (optional)" maxLength={1000} value={action.params.message ?? ''} onChange={(e) => param('message', e.target.value)} />}
      {action.type === 'create_task' && <Input aria-label="Due in days" type="number" min={0} max={365} placeholder="Due in days (2)" value={action.params.due_days ?? ''} onChange={(e) => param('due_days', e.target.value === '' ? '' : Number(e.target.value))} />}
      {action.type === 'sync_crm' && <p className="text-xs text-ink-2">Runs only when CRM writes are allowed in CRM Integration.</p>}
    </li>
  )
}

function Builder({ initial, onClose }: { initial: Form; onClose: () => void }) {
  const [form, setForm] = useState(initial)
  const { data: schema } = useApi<{ triggers: string[]; actions: string[] }>('/automations/schema')
  const save = useAction(({ id, ...f }: Form) => { const body = { name: f.name, description: f.description || null, trigger: f.trigger, conditions: f.conditions, actions: f.actions, enabled: f.enabled, schedule_minutes: f.schedule_minutes }; return id ? api.put(`/automations/${id}`, body) : api.post('/automations', body) }, { success: 'Automation saved', refresh: ['/automations', '/dashboard'], onDone: onClose })
  const leadless = LEADLESS.includes(form.trigger)
  const types = leadless ? ['create_notification'] : schema?.actions ?? []
  return (
    <Modal open wide onClose={onClose} title={form.id ? 'Edit automation' : 'New automation'} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="automation" busy={save.isPending}>Save automation</Button></>}>
      <form id="automation" className="grid gap-4" onSubmit={(e) => { e.preventDefault(); save.mutate(form) }}>
        <Field label="Name" required>{(id) => <Input id={id} required maxLength={160} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
        <Field label="Description">{(id) => <Textarea id={id} className="min-h-14" maxLength={1000} value={form.description ?? ''} onChange={(e) => setForm({ ...form, description: e.target.value })} />}</Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="When" required>{(id) => <Select id={id} value={form.trigger} onChange={(e) => { const trigger = e.target.value, none = LEADLESS.includes(trigger); setForm({ ...form, trigger, schedule_minutes: trigger === 'scheduled' ? form.schedule_minutes ?? 1440 : null, ...(none ? { conditions: [], actions: [{ type: 'create_notification', params: {} }] } : {}) }) }}>{schema?.triggers.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>}</Field>
          {form.trigger === 'scheduled' && <Field label="Every (minutes)" required>{(id) => <Input id={id} type="number" required min={5} max={43200} value={form.schedule_minutes ?? ''} onChange={(e) => setForm({ ...form, schedule_minutes: Number(e.target.value) })} />}</Field>}
        </div>
        {leadless ? <p className="rounded-lg bg-muted p-3 text-xs text-ink-2">This trigger has no lead, so it can only create a notification.</p> : <fieldset><legend className="mb-1.5 text-xs font-medium text-ink-2">And all of these match (optional)</legend><Conditions value={form.conditions} onChange={(conditions) => setForm({ ...form, conditions })} /></fieldset>}
        <fieldset><legend className="mb-1.5 text-xs font-medium text-ink-2">Then do this, in order</legend>
          <ol className="grid gap-2">{form.actions.map((a, i) => <ActionRow key={i} position={i + 1} action={a} types={types} onChange={(x) => setForm({ ...form, actions: form.actions.map((y, j) => (i === j ? x : y)) })} onRemove={form.actions.length > 1 ? () => setForm({ ...form, actions: form.actions.filter((_, j) => j !== i) }) : undefined} />)}</ol>
          <Button className="mt-2" variant="outline" size="sm" disabled={form.actions.length >= 10} onClick={() => setForm({ ...form, actions: [...form.actions, { type: 'create_notification', params: {} }] })}><Plus />Add action</Button></fieldset>
      </form>
    </Modal>
  )
}

function RunDialog({ workflow, mode, onClose, onRun }: { workflow: Workflow; mode: 'test' | 'run'; onClose: () => void; onRun: (id: string) => void }) {
  const [lead, setLead] = useState<Lead | null>(null)
  const [result, setResult] = useState<{ would_run: boolean; conditions: (Condition & { actual: unknown; passed: boolean })[]; actions: string[] } | null>(null)
  const needs = workflow.actions.some((a) => a.type !== 'create_notification') || workflow.conditions.length > 0
  const test = useAction(() => api.post<NonNullable<typeof result>>(`/automations/${workflow.id}/test`, { lead_id: lead?.id }), { refresh: [], onDone: setResult })
  const run = useAction(() => api.post<Execution>(`/automations/${workflow.id}/run`, { lead_id: lead?.id }), { success: 'Automation started', refresh: ['/executions', '/automations'], onDone: (x) => onRun(x.id) })
  const busy = test.isPending || run.isPending
  return (
    <Modal open onClose={onClose} title={mode === 'test' ? `Test "${workflow.name}"` : `Run "${workflow.name}"`} description={mode === 'test' ? 'Checks the conditions. No action is carried out.' : 'Runs every action now, without checking the conditions.'}
      footer={<Button disabled={needs && !lead} busy={busy} onClick={() => (mode === 'test' ? test : run).mutate(undefined)}>{mode === 'test' ? 'Run test' : 'Run now'}</Button>}>
      <Field label="Lead" required={needs}>{(id) => <LeadPicker id={id} value={lead} onChange={(l) => { setLead(l); setResult(null) }} />}</Field>
      {result && <div className="mt-4 grid gap-2" aria-live="polite"><p className="font-medium">{result.would_run ? 'This lead matches. These actions would run:' : 'This lead does not match, so nothing would run.'}</p>{result.conditions.map((c, i) => <p key={i} className="flex items-center gap-2"><Badge tone={c.passed ? 'good' : 'bad'}>{c.passed ? 'Match' : 'No match'}</Badge>{describe(c)}<span className="text-xs text-ink-2">Actual: {String(c.actual ?? 'not set')}</span></p>)}{result.would_run && <ol className="list-decimal pl-5">{result.actions.map((a, i) => <li key={i}>{label(a)}</li>)}</ol>}</div>}
      <div className="h-32" aria-hidden />
    </Modal>
  )
}

export default function Automations() {
  const { get, set, page } = useFilters()
  const can = useCan()
  const navigate = useNavigate()
  const editable = can('automations:write')
  const [editing, setEditing] = useState<Form | null>(null)
  const [removing, setRemoving] = useState<Workflow | null>(null)
  const [running, setRunning] = useState<{ workflow: Workflow; mode: 'test' | 'run' } | null>(null)
  const query = useApi<Workflow[]>('/automations')
  const tab = get('tab') || 'workflows'
  const history = useApi<Page<Execution>>(tab === 'history' ? '/executions' : null, { status: get('status'), kind: get('kind'), page, page_size: 15 }, { poll: (d) => (d?.items.some((x) => ACTIVE.includes(x.status)) ? 1500 : 15_000) })
  const { data: ex } = useApi<Execution>(get('run') ? `/executions/${get('run')}` : null, undefined, { poll: (x) => (!x || ACTIVE.includes(x.status) ? 1000 : false) })
  const toggle = useAction(({ id, enabled }: { id: string; enabled: boolean }) => api.patch<Workflow>(`/automations/${id}`, { enabled }), { success: (w) => `${w.name} is ${w.enabled ? 'on' : 'off'}`, refresh: ['/automations', '/dashboard'] })
  const remove = useAction((id: string) => api.delete(`/automations/${id}`), { success: 'Automation deleted', refresh: ['/automations', '/dashboard'], onDone: () => setRemoving(null) })
  return (
    <>
      <PageHeader title="Automations" description="When something happens to a lead, run a fixed set of approved actions.">{editable && <Button onClick={() => setEditing(BLANK)}><Plus />New automation</Button>}</PageHeader>
      <Tabs tabs={[{ id: 'workflows', label: 'Workflows' }, { id: 'history', label: 'Execution history' }]} value={tab} onChange={(t) => set({ tab: t, status: null, kind: null })}>
        <TabPanel value="workflows"><Loaded query={query}>{(d) => d.length ? <div className="grid gap-4 lg:grid-cols-2">{d.map((w) => (
          <Card key={w.id} className="flex flex-col p-4">
            <div className="flex items-start justify-between gap-3"><div className="min-w-0"><h2 className="font-semibold">{w.name}</h2>{w.description && <p className="mt-0.5 text-xs text-ink-2">{w.description}</p>}</div><Switch aria-label={`Enable ${w.name}`} checked={w.enabled} disabled={!editable || toggle.isPending} onCheckedChange={(enabled) => toggle.mutate({ id: w.id, enabled })} /></div>
            <div className="my-4 flex-1 space-y-1.5 text-xs"><p><b className="mr-2 font-medium text-ink-2">When</b>{label(w.trigger)}{w.schedule_minutes && `, ${every(w.schedule_minutes)}`}</p>{w.conditions.length > 0 && <p><b className="mr-2 font-medium text-ink-2">And</b>{w.conditions.map(describe).join(' and ')}</p>}
              <div className="flex flex-wrap items-center gap-1"><b className="mr-1 font-medium text-ink-2">Then</b>{w.actions.map((a, i) => <span key={i} className="flex items-center gap-1">{i > 0 && <ArrowDown className="size-3 -rotate-90 text-ink-2" />}<Badge>{label(a.type)}</Badge></span>)}</div></div>
            <div className="flex flex-wrap items-center gap-1 border-t pt-3"><span className="mr-auto text-xs text-ink-2">{w.last_run_at ? `Last run ${ago(w.last_run_at)}` : 'Not run yet'}</span>
              {editable && <><Button size="sm" variant="ghost" onClick={() => setRunning({ workflow: w, mode: 'test' })}><FlaskConical />Test</Button><Button size="sm" variant="ghost" onClick={() => setRunning({ workflow: w, mode: 'run' })}><Play />Run</Button><Button size="iconSm" variant="ghost" aria-label={`Edit ${w.name}`} onClick={() => setEditing(w)}><Pencil /></Button><Button size="iconSm" variant="ghost" aria-label={`Delete ${w.name}`} onClick={() => setRemoving(w)}><Trash2 /></Button></>}</div>
          </Card>
        ))}</div> : <Card><Empty title="No automations yet" text="Start with a trigger, then choose what should happen.">{editable && <Button onClick={() => setEditing(BLANK)}>New automation</Button>}</Empty></Card>}</Loaded></TabPanel>
        <TabPanel value="history"><Card>
          <div className="flex flex-wrap gap-2 p-3"><FilterSelect name="Status" value={get('status')} options={['completed', 'failed', 'running', 'queued', 'waiting_approval', 'cancelled']} onChange={(status) => set({ status })} /><FilterSelect name="Type" value={get('kind')} options={['automation', 'research_agent']} onChange={(kind) => set({ kind })} /></div>
          <Loaded query={history} rows={6}>{(d) => <><DataTable rows={d.items} onOpen={(x) => set({ run: x.id, page })} openLabel={(x) => `Open ${x.name}`} empty={<Empty title="No executions found" />} columns={[
            { key: 'name', header: 'Workflow', cell: (x) => <span className="block"><span className="block truncate font-medium">{x.name}</span><span className="text-xs text-ink-2">{label(x.trigger)}{x.is_synthetic && ', sample history'}</span></span> }, { key: 'status', header: 'Status', cell: (x) => <Status value={x.status} /> },
            { key: 'error', header: 'Error', hide: 'md', cell: (x) => <span className="block truncate text-xs text-ink-2">{x.error}</span> }, { key: 'duration', header: 'Duration', align: 'right', hide: 'sm', cell: (x) => duration(x.duration_ms) }, { key: 'when', header: 'Started', align: 'right', cell: (x) => <span className="whitespace-nowrap">{ago(x.created_at)}</span> },
          ]} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded></Card></TabPanel>
      </Tabs>
      {ex && ex.id === get('run') && <Modal open onClose={() => set({ run: null, page })} title={ex.name} description={`${dateTime(ex.created_at)}, ${ex.attempts} attempt(s), ${duration(ex.duration_ms)}`} footer={ex.lead_id ? <Button variant="outline" onClick={() => navigate(`/leads/${ex.lead_id}`)}>View lead</Button> : undefined}>
        <div className="grid gap-4" aria-live="polite"><div><Status value={ex.status} /></div>{ex.error && <p className="rounded-lg bg-bad-soft p-3 text-bad">{ex.error}</p>}<ExecutionActions execution={ex} /><Steps steps={ex.steps} /></div></Modal>}
      {(editing || (editable && get('new'))) && <Builder initial={editing ?? BLANK} onClose={() => { setEditing(null); if (get('new')) set({ new: null }) }} />}
      {running && <RunDialog {...running} onClose={() => setRunning(null)} onRun={(id) => { setRunning(null); set({ tab: 'history', run: id }) }} />}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} busy={remove.isPending} onConfirm={() => removing && remove.mutate(removing.id)} title={`Delete "${removing?.name}"?`} text="Its execution history stays." />
    </>
  )
}
