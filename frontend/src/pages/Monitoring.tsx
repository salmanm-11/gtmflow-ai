import { CircleAlert, CircleCheck, CircleMinus, FlaskConical, RotateCw, TriangleAlert } from 'lucide-react'
import { Empty, Loaded, PageHeader, Status } from '@/components/common'
import { Badge, Button, Card, CardHeader } from '@/components/ui'
import { useAction, useApi, useCan } from '@/hooks'
import { api } from '@/services/api'
import type { Message, Monitoring as Data, Service } from '@/types'
import { ago, dateTime, duration, every, label, number } from '@/utils'

const NAMES: Record<string, string> = { api: 'API', database: 'Database', redis: 'Redis', worker: 'Background worker', gemini: 'Gemini API', hubspot: 'HubSpot API' }
const ORDER = ['api', 'database', 'redis', 'worker', 'gemini', 'hubspot']
const Icon = ({ s }: { s: Service }) => s.status === 'healthy' ? <CircleCheck className="size-5 text-good" /> : s.status === 'simulated' ? <FlaskConical className="size-5 text-brand-ink" /> : s.status === 'not_used' ? <CircleMinus className="size-5 text-ink-2" /> : s.status === 'degraded' ? <TriangleAlert className="size-5 text-warn" /> : <CircleAlert className="size-5 text-bad" />

export default function Monitoring() {
  const can = useCan()
  const query = useApi<Data>('/monitoring', undefined, { poll: 15_000 })
  const retry = useAction((id: string) => api.post<Message>(`/monitoring/dead-letters/${id}/retry`), { success: (r) => r.message, refresh: ['/monitoring'] })
  return (
    <>
      <PageHeader title="Monitoring" description="Live health checks and results from the last 7 days."><Button variant="outline" busy={query.isFetching} onClick={() => query.refetch()}><RotateCw />Refresh</Button></PageHeader>
      <Loaded query={query}>{(d) => <div className="grid gap-4">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{ORDER.map((k) => { const s = d.services[k]; return <Card key={k} className="flex items-start gap-3 p-4"><Icon s={s} /><div className="min-w-0"><p className="font-medium">{NAMES[k]}</p><p className="text-xs text-ink-2">{label(s.status)}{s.latency_ms != null && `, ${s.latency_ms} ms`}{s.detail && `. ${s.detail}`}</p></div></Card> })}</div>
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-line md:grid-cols-4">{[
          ['API response time', d.api.avg_ms == null ? 'n/a' : `${d.api.avg_ms} ms`, d.api.p95_ms != null ? `P95 ${d.api.p95_ms} ms` : ''], ['API error rate', d.api.error_rate == null ? 'n/a' : `${d.api.error_rate}%`, 'Server errors'], ['Workflow success', d.workflows.success_rate == null ? 'n/a' : `${d.workflows.success_rate}%`, `${number(d.workflows.completed)} completed`], ['Workflow failures', number(d.workflows.failed), `${d.workflows.active} active now`],
          ['Average workflow time', duration(d.workflows.avg_duration_ms), 'Completed workflows'], ['Queue size', d.queue_size ?? 'n/a', 'Tasks waiting'], ['Pipeline runs', number(d.pipelines.runs), `${d.pipelines.failed} failed`], ['Webhooks received', number(d.webhooks.received), `${d.webhooks.failed} failed`],
        ].map(([k, v, n]) => <div key={k} className="bg-surface p-4"><dt className="text-xs text-ink-2">{k}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{v}</dd><dd className="text-xs text-ink-2">{n}</dd></div>)}</dl>
        {d.dead_letters.length > 0 && <Card><CardHeader title="Tasks that ran out of retries" description="Fix the cause, then run them again" /><ul className="divide-y border-t">{d.dead_letters.map((x) => <li key={x.id} className="flex flex-wrap items-center gap-3 px-4 py-3"><div className="min-w-0 flex-1"><p className="font-medium">{label(x.task)}</p><p className="text-xs break-words text-ink-2">{x.error}, {x.attempts} attempts, {ago(x.created_at)}</p></div>{can('monitoring:operate') && <Button size="sm" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate(x.id)}><RotateCw />Run again</Button>}</li>)}</ul></Card>}
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <Card><CardHeader title="Recent errors" />{d.errors.length ? <ul className="max-h-96 divide-y overflow-y-auto border-t">{d.errors.map((e) => <li key={e.id} className="px-4 py-2.5"><div className="flex items-center gap-2"><Badge tone="bad">{label(e.source)}</Badge><span className="ml-auto text-xs text-ink-2">{dateTime(e.created_at)}</span></div><p className="mt-1 break-words">{e.message}</p>{e.request_id && <p className="font-mono text-xs break-all text-ink-2">Request {e.request_id}</p>}</li>)}</ul> : <Empty icon={CircleCheck} title="No errors recorded" />}</Card>
          <Card><CardHeader title="Scheduled jobs" />{d.jobs.length ? <ul className="divide-y border-t">{d.jobs.map((j) => <li key={j.id} className="flex items-center gap-3 px-4 py-2.5"><div className="min-w-0 flex-1"><p className="font-medium">{label(j.name)}</p><p className="text-xs text-ink-2">Runs {every(Math.round(j.interval_seconds / 60))}, {number(j.run_count)} so far</p></div><p className="text-right text-xs text-ink-2">Last {ago(j.last_run_at)}<br />Next {dateTime(j.next_run_at)}</p></li>)}</ul> : <Empty title="No scheduled jobs yet" text="The scheduler adds them when it starts." />}</Card>
        </div>
        <p className="text-xs text-ink-2">Overall: <Status value={ORDER.some((k) => d.services[k].status === 'down') ? 'down' : ORDER.some((k) => d.services[k].status === 'degraded') ? 'degraded' : 'healthy'} /> Checked automatically every 15 seconds.</p>
      </div>}</Loaded>
    </>
  )
}
