import { Pencil, Play, Plus, RotateCw, Trash2, Upload } from 'lucide-react'
import { useState } from 'react'
import { DataTable, Empty, FilterSelect, Loaded, PageHeader, Pager, Status, type Column } from '@/components/common'
import { ImportDialog, RunCounts, RunIssues } from '@/components/ImportDialog'
import { RecordForm, type FormField } from '@/components/RecordForm'
import { Badge, Button, Card, CardHeader, Confirm, Modal } from '@/components/ui'
import { useAction, useApi, useCan, useFilters } from '@/hooks'
import { api } from '@/services/api'
import type { Page, PipelineRun, Source } from '@/types'
import { ago, dateTime, duration, label, number } from '@/utils'

const busy = (status?: string) => status === 'queued' || status === 'running'
const COLUMNS: Column<PipelineRun>[] = [
  { key: 'name', header: 'Pipeline', cell: (r) => <span className="block"><span className="block truncate font-medium">{r.pipeline_name}</span><span className="text-xs text-ink-2">{label(r.source_type)}, {ago(r.created_at)}{r.is_synthetic && ', sample history'}</span></span> },
  { key: 'status', header: 'Status', cell: (r) => <Status value={r.status} /> },
  ...(['extracted', 'transformed', 'inserted', 'updated', 'duplicates', 'failed'] as const).map((k): Column<PipelineRun> => ({ key: k, header: label(k), align: 'right', hide: k === 'transformed' ? 'lg' : k === 'inserted' ? undefined : 'md', cell: (r) => number(r[k]) })),
  { key: 'duration', header: 'Duration', align: 'right', hide: 'lg', cell: (r) => duration(r.duration_ms) },
]
const fields = (type?: string): FormField[] => [
  { name: 'name', label: 'Name', required: true, maxLength: 160 },
  ...(type ? [] : [{ name: 'type', label: 'Type', required: true, options: [{ value: 'rest_api', label: 'REST API' }, { value: 'synthetic', label: 'Synthetic data' }] } as FormField]),
  ...(!type || type === 'rest_api' ? [{ name: 'url', label: 'API address', placeholder: 'https://api.example.com/leads', maxLength: 500, wide: true, hint: 'REST sources only. Public https addresses that return JSON.' }, { name: 'since_param', label: 'Incremental parameter', placeholder: 'updated_since', maxLength: 60 }] as FormField[] : []),
  ...(!type || type === 'synthetic' ? [{ name: 'count', label: 'Records per run', type: 'number', min: 1, max: 5000, hint: 'Synthetic sources only' } as FormField] : []),
  { name: 'schedule_minutes', label: 'Run every (minutes)', type: 'number', min: 5, max: 43200, hint: 'Leave empty to run manually' },
]

export default function DataPipelines() {
  const { get, set, page } = useFilters()
  const can = useCan()
  const [importing, setImporting] = useState(false)
  const [editing, setEditing] = useState<Source | 'new' | null>(null)
  const [removing, setRemoving] = useState<Source | null>(null)
  const sources = useApi<Source[]>('/pipelines/sources', undefined, { poll: (d) => (d?.some((s) => busy(s.last_run?.status)) ? 1500 : 30_000) })
  const history = useApi<Page<PipelineRun>>('/pipelines/history', { status: get('status'), page, page_size: 15 }, { poll: (d) => (d?.items.some((r) => busy(r.status)) ? 1500 : 30_000) })
  const { data: run } = useApi<PipelineRun>(get('run') ? `/pipelines/${get('run')}` : null, undefined, { poll: (r) => (busy(r?.status) ? 1000 : false) })
  const refresh = ['/pipelines', '/leads', '/dashboard', '/accounts', '/integrations']
  const start = useAction((source_id: string) => api.post<PipelineRun>('/pipelines/run', { source_id }), { success: 'Pipeline started', refresh, onDone: (r) => set({ run: r.id }) })
  const retry = useAction((id: string) => api.post<PipelineRun>(`/pipelines/${id}/retry`), { success: 'Pipeline queued again', refresh })
  const current = editing === 'new' ? null : editing
  const save = useAction((v: object) => (current ? api.put(`/pipelines/sources/${current.id}`, { type: current.type, enabled: current.enabled, ...v }) : api.post('/pipelines/sources', v)), { success: 'Data source saved', refresh, onDone: () => setEditing(null) })
  const remove = useAction((id: string) => api.delete(`/pipelines/sources/${id}`), { success: 'Data source deleted', refresh, onDone: () => setRemoving(null) })
  const runnable = (s: Source) => !['csv', 'json', 'webhook'].includes(s.type)
  return (
    <>
      <PageHeader title="Data Pipelines" description="Extract, clean, match and load leads. Running a pipeline twice does not create duplicates.">
        <Button variant="outline" onClick={() => setImporting(true)}><Upload />Import file</Button>{can('pipelines:run') && <Button onClick={() => setEditing('new')}><Plus />Add source</Button>}
      </PageHeader>
      <Loaded query={sources}>{(d) => <div className="mb-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">{d.map((s) => (
        <Card key={s.id} className="flex flex-col p-4">
          <div className="flex items-start justify-between gap-2"><div className="min-w-0"><h2 className="truncate font-semibold">{s.name}</h2><p className="text-xs text-ink-2">{label(s.type)}</p></div>{s.last_run ? <Status value={s.last_run.status} /> : <Badge>Not run</Badge>}</div>
          <dl className="mt-3 grid flex-1 grid-cols-2 content-start gap-2 text-xs"><div><dt className="text-ink-2">Last run</dt><dd>{ago(s.last_run?.created_at)}</dd></div><div><dt className="text-ink-2">Next run</dt><dd>{s.next_run_at ? dateTime(s.next_run_at) : runnable(s) ? 'Manual' : s.type === 'webhook' ? 'When data arrives' : 'On upload'}</dd></div></dl>
          {(s.last_run || (can('pipelines:run') && runnable(s))) && <div className="mt-3 flex gap-1 border-t pt-3">
            {s.last_run && <Button size="sm" variant="ghost" onClick={() => set({ run: s.last_run!.id })}>View last run</Button>}
            {can('pipelines:run') && runnable(s) && <span className="ml-auto flex"><Button size="sm" variant="soft" disabled={start.isPending || busy(s.last_run?.status)} onClick={() => start.mutate(s.id)}><Play />Run now</Button><Button size="iconSm" variant="ghost" aria-label={`Edit ${s.name}`} onClick={() => setEditing(s)}><Pencil /></Button><Button size="iconSm" variant="ghost" aria-label={`Delete ${s.name}`} onClick={() => setRemoving(s)}><Trash2 /></Button></span>}
          </div>}
        </Card>
      ))}</div>}</Loaded>
      <Card><CardHeader title="Run history"><FilterSelect name="Status" value={get('status')} options={['success', 'partial', 'failed', 'running', 'queued']} onChange={(status) => set({ status })} /></CardHeader>
        <Loaded query={history} rows={6}>{(d) => <><DataTable columns={COLUMNS} rows={d.items} onOpen={(r) => set({ run: r.id, page })} openLabel={(r) => `Open run of ${r.pipeline_name}`} empty={<Empty title="No runs found" />} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded></Card>
      {get('run') && run && run.id === get('run') && <Modal open wide onClose={() => set({ run: null, page })} title={run.pipeline_name} description={`${label(run.trigger)} run, ${dateTime(run.created_at)}`} footer={run.status === 'failed' && !run.is_synthetic && can('pipelines:run') ? <Button busy={retry.isPending} onClick={() => retry.mutate(run.id)}><RotateCw />Retry pipeline</Button> : undefined}>
        <div className="grid gap-4"><p className="flex flex-wrap items-center gap-3"><Status value={run.status} /><span>Duration: {duration(run.duration_ms)}</span><span>Attempts: {run.attempts}</span>{run.avg_quality != null && <span>Data quality: {run.avg_quality}%</span>}</p>{run.error && <p className="rounded-lg bg-bad-soft p-3 text-bad">{run.error}</p>}<RunCounts run={run} />{!busy(run.status) && <RunIssues id={run.id} />}</div>
      </Modal>}
      {importing && <ImportDialog onClose={() => setImporting(false)} />}
      {editing && <RecordForm title={current ? 'Edit data source' : 'Add data source'} submitLabel="Save source" fields={fields(current?.type)} initial={current ? { ...current, ...current.config } : { type: 'rest_api' }} busy={save.isPending} onClose={() => setEditing(null)} onSubmit={(v) => { if (v.type === 'synthetic') { v.url = null; v.since_param = null } save.mutate(v) }} />}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} busy={remove.isPending} onConfirm={() => removing && remove.mutate(removing.id)} title={`Delete "${removing?.name}"?`} text="Leads and run history stay." />
    </>
  )
}
