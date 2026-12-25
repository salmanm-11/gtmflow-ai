import { FileUp } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useAction, useApi } from '@/hooks'
import { request } from '@/services/api'
import type { Page, PipelineIssue, PipelineRun } from '@/types'
import { cn, download, label } from '@/utils'
import { Status } from './common'
import { Button, Modal } from './ui'

const TEMPLATE = 'first_name,last_name,email,company_name,job_title,phone,website,industry,company_size,location\nAsha,Rao,asha.rao@lumenworks.example.com,Lumen Works,VP Sales,+14155550134,lumenworks.example.com,SaaS,201-500,United States\n'

export function RunCounts({ run }: { run: PipelineRun }) {
  return (
    <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-lg border bg-line sm:grid-cols-6">
      {(['extracted', 'transformed', 'inserted', 'updated', 'duplicates', 'failed'] as const).map((k) => <div key={k} className="bg-surface p-2.5"><dt className="text-xs text-ink-2">{label(k)}</dt><dd className="text-base font-semibold tabular-nums">{run[k].toLocaleString()}</dd></div>)}
    </dl>
  )
}
export function RunIssues({ id }: { id: string }) {
  const { data } = useApi<Page<PipelineIssue>>(`/pipelines/${id}/errors`, { page_size: 50 })
  if (!data?.items.length) return null
  return (
    <div>
      <p className="mb-2 font-medium">Records that need attention{data.total > 50 && ` (first 50 of ${data.total})`}</p>
      <ul className="max-h-56 divide-y overflow-y-auto rounded-lg border">{data.items.map((e) => (
        <li key={e.id} className="px-3 py-2"><div className="flex items-center gap-2"><span className="text-xs text-ink-2">Row {e.row_number}</span><Status value={e.kind} /><span className="truncate">{e.raw.email || [e.raw.first_name, e.raw.last_name].filter(Boolean).join(' ') || e.raw.company_name || 'No name'}</span></div><p className="text-xs text-ink-2">{e.reasons.join('. ')}</p></li>
      ))}</ul>
    </div>
  )
}

export function ImportDialog({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [over, setOver] = useState(false)
  const [runId, setRunId] = useState<string | null>(null)
  const { data: run } = useApi<PipelineRun>(runId && `/pipelines/${runId}`, undefined, { poll: (r) => (!r || ['queued', 'running'].includes(r.status) ? 800 : false) })
  const upload = useAction(async (f: File) => {
    const body = new FormData()
    body.append('file', f)
    return (await request('POST', '/leads/import', { body })).json() as Promise<PipelineRun>
  }, { refresh: [], onDone: (r) => setRunId(r.id) })
  const finished = useAction(async () => {}, { refresh: ['/leads', '/pipelines', '/dashboard', '/accounts'] })
  const close = () => { finished.mutate(undefined); onClose() }
  const done = run && !['queued', 'running'].includes(run.status)
  return (
    <Modal open onClose={close} wide title="Import leads" description="Upload a CSV or JSON file. Records are cleaned, checked and matched before they are saved."
      footer={runId ? <Button onClick={close} disabled={!done}>Done</Button> : <><Button variant="ghost" onClick={() => download('lead-template.csv', TEMPLATE, 'text/csv')}>Download template</Button><Button disabled={!file} busy={upload.isPending} onClick={() => file && upload.mutate(file)}>Import file</Button></>}>
      {!runId ? (
        <label className={cn('flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors focus-within:border-brand hover:bg-muted/50', over && 'border-brand bg-brand-soft')}
          onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null) }}>
          <FileUp className="size-6 text-ink-2" /><span className="font-medium">{file ? file.name : 'Choose a file or drop it here'}</span>
          <span className="text-xs text-ink-2">{file ? `${(file.size / 1024).toFixed(1)} KB` : 'First name, email and company are required'}</span>
          <input type="file" accept=".csv,.json,.txt" className="sr-only" aria-label="Lead file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
      ) : run ? (
        <div className="grid gap-4" aria-live="polite">
          <p className="flex items-center gap-2"><Status value={run.status} />{done ? run.error ?? 'Import finished' : 'Working on your file...'}</p>
          <RunCounts run={run} />{done && <RunIssues id={run.id} />}
          {done && <Link className="text-brand-ink hover:underline" to="/pipelines" onClick={close}>View all pipeline runs</Link>}
        </div>
      ) : <p className="text-ink-2">Starting...</p>}
    </Modal>
  )
}
