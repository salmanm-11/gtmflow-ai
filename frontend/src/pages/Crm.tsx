import { FlaskConical, PlugZap, RefreshCw, RotateCw, Save } from 'lucide-react'
import { useState } from 'react'
import { DataTable, Empty, FilterSelect, Loaded, PageHeader, Pager, Status } from '@/components/common'
import { Badge, Button, Card, CardHeader, Field, Input, Select, Switch } from '@/components/ui'
import { useAction, useApi, useCan, useFilters } from '@/hooks'
import { api } from '@/services/api'
import type { CrmConfig, CrmStatus, Message, Page, PipelineRun, SyncLog } from '@/types'
import { ago, dateTime, label, number } from '@/utils'

const FIELDS: Record<string, { required: string[]; all: string[] }> = {
  companies: { required: ['name'], all: ['name', 'domain', 'industry', 'country'] }, contacts: { required: ['email'], all: ['email', 'first_name', 'last_name', 'job_title', 'phone'] }, deals: { required: ['name', 'stage'], all: ['name', 'amount', 'stage', 'expected_close_date'] },
}
function Config({ status }: { status: CrmStatus }) {
  const can = useCan()
  const editable = can('integrations:manage')
  const [config, setConfig] = useState<CrmConfig>(status.config)
  const save = useAction(() => {
    const mappings = Object.fromEntries(Object.entries(config.mappings).map(([k, m]) => [k, Object.fromEntries(Object.entries(m).filter(([, v]) => v))]))
    return api.put<Message>('/integrations/hubspot', { direction: config.direction, conflict_strategy: config.conflict_strategy, write_enabled: config.write_enabled, mappings })
  }, { success: (r) => r.message, refresh: ['/integrations'] })
  return (
    <form className="grid items-start gap-4 lg:grid-cols-[1fr_1.6fr]" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}>
      <Card><CardHeader title="Synchronization" /><fieldset disabled={!editable} className="grid gap-4 px-4 pb-4">
        <Field label="Direction">{(id) => <Select id={id} value={config.direction} onChange={(e) => setConfig({ ...config, direction: e.target.value })}><option value="both">Both ways</option><option value="pull">CRM to GTMFlow only</option><option value="push">GTMFlow to CRM only</option></Select>}</Field>
        <Field label="When both sides changed">{(id) => <Select id={id} value={config.conflict_strategy} onChange={(e) => setConfig({ ...config, conflict_strategy: e.target.value })}><option value="most_recent">Keep the most recent change</option><option value="crm_wins">Keep the CRM value</option><option value="local_wins">Keep the GTMFlow value</option></Select>}</Field>
        <label className="flex items-start gap-3"><Switch checked={config.write_enabled} disabled={!editable} onCheckedChange={(write_enabled) => setConfig({ ...config, write_enabled })} /><span><span className="block font-medium">Allow automatic CRM writes</span><span className="text-xs text-ink-2">When off, records are sent only after a person approves them.</span></span></label>
        {editable ? <div><Button type="submit" busy={save.isPending}><Save />Save settings</Button></div> : <p className="text-xs text-ink-2">Only administrators can change these settings.</p>}
      </fieldset></Card>
      <Card><CardHeader title="Field mapping" description="HubSpot internal property names. Clear an optional field to skip it." /><fieldset disabled={!editable} className="grid gap-5 px-4 pb-4 md:grid-cols-3">{Object.entries(FIELDS).map(([kind, f]) => (
        <div key={kind} className="grid content-start gap-3"><h3 className="font-medium">{label(kind)}</h3>{f.all.map((name) => <Field key={name} label={label(name)} required={f.required.includes(name)}>{(id) => <Input id={id} className="font-mono text-xs" pattern="[a-z][a-z0-9_]*" title="Lowercase letters, numbers and underscores" required={f.required.includes(name)} value={config.mappings[kind]?.[name] ?? ''} onChange={(e) => setConfig({ ...config, mappings: { ...config.mappings, [kind]: { ...config.mappings[kind], [name]: e.target.value } } })} />}</Field>)}</div>
      ))}</fieldset></Card>
    </form>
  )
}

export default function Crm() {
  const { get, set, page } = useFilters()
  const can = useCan()
  const [runId, setRunId] = useState<string | null>(null)
  const { data: run } = useApi<PipelineRun>(runId && `/pipelines/${runId}`, undefined, { poll: (r) => (!r || ['queued', 'running'].includes(r.status) ? 1000 : false) })
  const syncing = !!runId && (!run || ['queued', 'running'].includes(run.status))
  const query = useApi<CrmStatus>('/integrations/hubspot', undefined, { poll: syncing ? 1500 : 30_000 })
  const logs = useApi<Page<SyncLog>>('/integrations/hubspot/logs', { operation: get('operation'), object_type: get('object'), page, page_size: 15 }, { poll: syncing ? 1500 : false })
  const refresh = ['/integrations', '/pipelines', '/leads', '/accounts', '/contacts', '/opportunities', '/dashboard']
  const sync = useAction(() => api.post<PipelineRun>('/integrations/hubspot/sync'), { success: 'Synchronization started', refresh, onDone: (r) => setRunId(r.id) })
  const test = useAction(() => api.post<{ ok: boolean; message: string }>('/integrations/hubspot/test').then((r) => { if (!r.ok) throw new Error(r.message); return r }), { success: (r) => r.message, refresh: ['/integrations'] })
  const retry = useAction(() => api.post<Message>('/integrations/hubspot/retry-failed'), { success: (r) => r.message, refresh })
  return (
    <>
      <PageHeader title="CRM Integration" description="Keep companies, contacts, leads and deals in step with HubSpot.">
        {can('integrations:manage') && <Button variant="outline" busy={test.isPending} onClick={() => test.mutate(undefined)}><PlugZap />Test connection</Button>}{can('pipelines:run') && <Button busy={sync.isPending || syncing} onClick={() => sync.mutate(undefined)}><RefreshCw />{syncing ? 'Synchronizing...' : 'Sync now'}</Button>}
      </PageHeader>
      <Loaded query={query}>{(s) => <div className="grid gap-4">
        {s.mode === 'demo' && <p className="flex items-start gap-2 rounded-xl border bg-warn-soft px-4 py-3 text-warn"><FlaskConical className="mt-0.5 size-4 shrink-0" />Demo synchronization. Records go to a local mock CRM, and HubSpot is never contacted.</p>}
        {s.mode === 'live' && !s.configured && <p className="rounded-xl border bg-bad-soft px-4 py-3 text-bad">The HubSpot access token is missing. Set HUBSPOT_ACCESS_TOKEN on the server.</p>}
        <Card><dl className="grid grid-cols-2 gap-4 p-4 sm:grid-cols-3 lg:grid-cols-5">
          <div><dt className="text-xs text-ink-2">Connection</dt><dd className="mt-1"><Status value={s.status} /></dd></div><div><dt className="text-xs text-ink-2">Last sync</dt><dd className="mt-1 font-medium">{ago(s.last_sync_at)}</dd></div>
          <div><dt className="text-xs text-ink-2">Records synchronized</dt><dd className="mt-1 font-medium tabular-nums">{number(s.synced)}</dd></div><div><dt className="text-xs text-ink-2">Open failures</dt><dd className="mt-1 flex items-center gap-2 font-medium tabular-nums">{number(s.open_failures)}{s.open_failures > 0 && can('pipelines:run') && <Button size="sm" variant="outline" busy={retry.isPending} onClick={() => retry.mutate(undefined)}><RotateCw />Retry</Button>}</dd></div>
          <div><dt className="text-xs text-ink-2">Webhooks</dt><dd className="mt-1">{s.mode === 'demo' ? <Badge>Live mode only</Badge> : s.webhooks_configured ? <Badge tone="good">Configured</Badge> : <Badge tone="warn">Client secret missing</Badge>}</dd></div></dl>
          {s.last_error && <p className="border-t px-4 py-3 text-bad">{s.last_error}</p>}{run && !syncing && <p className="border-t px-4 py-3 text-ink-2">Last run from this page: {run.status !== 'failed' ? `${run.inserted} created, ${run.updated} updated, ${run.failed} failed` : run.error}</p>}
        </Card>
        <Config status={s} />
      </div>}</Loaded>
      <Card className="mt-4"><CardHeader title="Synchronization log"><FilterSelect name="Result" value={get('operation')} options={['created', 'updated', 'skipped', 'conflict', 'failed']} onChange={(operation) => set({ operation })} /><FilterSelect name="Record" value={get('object')} options={['companies', 'contacts', 'leads', 'deals']} onChange={(object) => set({ object })} /></CardHeader>
        <Loaded query={logs}>{(d) => <><DataTable rows={d.items} empty={<Empty title="No log entries found" />} columns={[
          { key: 'type', header: 'Record', cell: (x) => <span>{label(x.object_type)}<span className="block text-xs text-ink-2">{x.external_id}</span></span> }, { key: 'op', header: 'Result', cell: (x) => <span className="flex gap-1"><Status value={x.operation} />{x.operation === 'failed' && x.resolved_at && <Badge tone="good">Resolved</Badge>}</span> },
          { key: 'dir', header: 'Direction', hide: 'sm', cell: (x) => (x.direction === 'push' ? 'To CRM' : 'From CRM') }, { key: 'mode', header: 'Mode', hide: 'sm', cell: (x) => <Badge tone={x.mode === 'demo' ? 'warn' : 'good'}>{label(x.mode)}</Badge> }, { key: 'error', header: 'Details', hide: 'md', cell: (x) => <span className="text-xs text-ink-2">{x.error}</span> }, { key: 'when', header: 'Time', align: 'right', cell: (x) => <span className="whitespace-nowrap">{dateTime(x.created_at)}</span> },
        ]} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded></Card>
    </>
  )
}
