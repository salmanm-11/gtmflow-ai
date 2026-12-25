import { Bot, Copy, Download, FileText, Mail, RefreshCw, Save, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Empty, LeadPicker, Loaded, PageHeader, Pager, Provider, SearchBox, Status } from '@/components/common'
import { OutreachForm } from '@/components/OutreachForm'
import { ACTIVE, copy, ExecutionActions, reportToMarkdown, ReportView, Steps } from '@/components/records'
import { Button, Card, CardHeader, Field, Input, Tabs, TabPanel, Textarea } from '@/components/ui'
import { useAction, useApi, useCan, useFilters, useMe } from '@/hooks'
import { api } from '@/services/api'
import type { Execution, Lead, Message, Page, Report, ReportSummary, Step } from '@/types'
import { ago, cn, dateTime, download, duration, number } from '@/utils'
import { INDUSTRIES } from '@/utils/options'

function Generate() {
  const { set } = useFilters()
  const { data: me } = useMe()
  const [lead, setLead] = useState<Lead | null>(null)
  const usage = useApi<{ calls: number; input_tokens: number; output_tokens: number; estimated_cost_usd: number; budget_usd: number; live: boolean }>('/research/usage')
  const generate = useAction((body: unknown) => api.post<Report>('/research/generate', body), { success: 'Research report ready', refresh: ['/research'], onDone: (r) => set({ tab: 'reports', report: r.id }) })
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[1.7fr_1fr]">
      <Card>
        <CardHeader title="Research a company" description="Facts need a source. Anything that cannot be found is marked Unknown." />
        <form key={lead?.id ?? 'blank'} className="grid gap-4 px-4 pb-4 sm:grid-cols-2" onSubmit={(e) => {
          e.preventDefault()
          const v = Object.fromEntries([...new FormData(e.currentTarget)].map(([k, x]) => [k, String(x).trim()]).filter(([, x]) => x)) as Record<string, string>
          const { approved_sources, ...rest } = v
          generate.mutate({ ...rest, lead_id: lead?.id, approved_sources: approved_sources?.split(/\s+/).filter(Boolean) ?? [] })
        }}>
          <Field label="Start from a lead" hint="Optional. Fills in the form and links the report." className="sm:col-span-2">{(id) => <LeadPicker id={id} value={lead} onChange={setLead} />}</Field>
          <Field label="Company name" required>{(id) => <Input id={id} name="company_name" required maxLength={160} defaultValue={lead?.company_name} />}</Field>
          <Field label="Website">{(id) => <Input id={id} name="website" maxLength={255} placeholder="example.com" defaultValue={lead?.website ?? ''} />}</Field>
          <Field label="Industry">{(id) => <><Input id={id} name="industry" maxLength={80} list="research-industries" defaultValue={lead?.industry ?? ''} /><datalist id="research-industries">{INDUSTRIES.map((i) => <option key={i} value={i} />)}</datalist></>}</Field>
          <Field label="Contact name">{(id) => <Input id={id} name="contact_name" maxLength={160} defaultValue={lead ? `${lead.first_name} ${lead.last_name}`.trim() : ''} />}</Field>
          <Field label="Contact job title">{(id) => <Input id={id} name="contact_title" maxLength={160} defaultValue={lead?.job_title ?? ''} />}</Field>
          <Field label="Product or service you sell">{(id) => <Input id={id} name="product" maxLength={600} placeholder="Uses the product from Lead Scoring" />}</Field>
          <Field label="What you already know" className="sm:col-span-2">{(id) => <Textarea id={id} name="account_info" maxLength={3000} />}</Field>
          <Field label="Approved sources" hint="Up to 5 https links, one per line. Only these pages and grounded search results count as evidence." className="sm:col-span-2">{(id) => <Textarea id={id} name="approved_sources" className="min-h-16" placeholder="https://example.com/about" />}</Field>
          <div className="sm:col-span-2"><Button type="submit" busy={generate.isPending}><Sparkles />{generate.isPending ? 'Researching...' : 'Generate research'}</Button></div>
        </form>
      </Card>
      <Card className="p-4">
        <h2 className="font-semibold">AI provider</h2>
        <p className="mt-1 mb-3 text-ink-2">{me?.ai_provider}</p>
        {me?.mode === 'demo' && <p className="mb-3 rounded-lg bg-warn-soft p-3 text-xs leading-relaxed text-warn">Demo mode builds example reports from workspace data with fixed rules. It does not call Gemini or search the web.</p>}
        {usage.data && <dl className="space-y-2">{[['Requests this month', number(usage.data.calls)], ['Tokens in', number(usage.data.input_tokens)], ['Tokens out', number(usage.data.output_tokens)], ['Estimated cost', `$${usage.data.estimated_cost_usd.toFixed(2)} of $${usage.data.budget_usd.toFixed(2)}`]].map(([k, v]) => <div key={k} className="flex justify-between gap-2"><dt className="text-ink-2">{k}</dt><dd className="tabular-nums">{v}</dd></div>)}</dl>}
      </Card>
    </div>
  )
}

function Reports() {
  const { get, set, page } = useFilters()
  const can = useCan()
  const [outreach, setOutreach] = useState(false)
  const list = useApi<Page<ReportSummary>>('/research', { q: get('q'), page, page_size: 20 })
  const id = get('report') || list.data?.items[0]?.id || null
  const report = useApi<Report>(id && `/research/${id}`)
  const r = report.data?.id === id ? report.data : undefined
  const lead = useApi<Lead>(r?.lead_id ? `/leads/${r.lead_id}` : null)
  const regenerate = useAction((x: Report) => api.post<Report>('/research/generate', { company_name: x.company_name, ...x.input, lead_id: x.lead_id, account_id: x.account_id, force: true }), { success: 'New report ready', refresh: ['/research'], onDone: (x) => set({ report: x.id }) })
  const toCrm = useAction((x: Report) => api.post<Message>(`/research/${x.id}/save-to-crm`), { success: (m) => m.message, refresh: ['/research', '/leads'] })
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[18rem_1fr]">
      <Card>
        <div className="flex p-3"><SearchBox value={get('q')} onChange={(q) => set({ q, report: null })} placeholder="Search companies" /></div>
        <Loaded query={list}>{(d) => d.items.length ? <>
          <ul className="max-h-[34rem] overflow-y-auto border-t">{d.items.map((x) => <li key={x.id}><button type="button" aria-current={x.id === id} className={cn('w-full border-b px-4 py-2.5 text-left -outline-offset-2 hover:bg-muted/60', x.id === id && 'bg-brand-soft')} onClick={() => set({ report: x.id, page })}><span className="block truncate font-medium">{x.company_name}</span><span className="text-xs text-ink-2">{ago(x.created_at)}, {x.evidence_quality} evidence</span></button></li>)}</ul>
          <Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p, report: null })} /></> : <Empty icon={FileText} title="No reports found" />}</Loaded>
      </Card>
      {id ? r ? (
        <Card>
          <CardHeader title={r.company_name} description={r.lead_id ? <Link className="text-brand-ink hover:underline" to={`/leads/${r.lead_id}`}>View lead</Link> : 'Not linked to a lead'}>
            <Button size="sm" variant="outline" onClick={() => copy(reportToMarkdown(r))}><Copy />Copy</Button>
            <Button size="sm" variant="outline" onClick={() => download(`${r.company_name.replace(/[^\w]+/g, '-').toLowerCase()}-research.md`, reportToMarkdown(r), 'text/markdown')}><Download />Export</Button>
            <Button size="sm" variant="outline" busy={regenerate.isPending} onClick={() => regenerate.mutate(r)}><RefreshCw />Regenerate</Button>
            {lead.data && lead.data.id === r.lead_id && <Button size="sm" variant="outline" onClick={() => setOutreach(true)}><Mail />Draft outreach</Button>}
            {r.lead_id && can('ai:approve') && <Button size="sm" busy={toCrm.isPending} onClick={() => toCrm.mutate(r)}><Save />Approve and save to CRM</Button>}
          </CardHeader>
          <div className="border-t p-4"><ReportView report={r} /></div>
        </Card>
      ) : <Loaded query={{ ...report, data: undefined }}>{() => null}</Loaded> : null}
      {outreach && lead.data && <OutreachForm lead={lead.data} onClose={() => setOutreach(false)} />}
    </div>
  )
}

function Agent() {
  const { get, set } = useFilters()
  const [lead, setLead] = useState<Lead | null>(null)
  const nodes = useApi<{ name: string; label: string }[]>('/agent/nodes')
  const runs = useApi<Page<Execution>>('/executions', { kind: 'research_agent', page_size: 12 }, { poll: 5000 })
  const id = get('run') || runs.data?.items[0]?.id || null
  const { data } = useApi<Execution>(id && `/executions/${id}`, undefined, { poll: (x) => (!x || ACTIVE.includes(x.status) ? 1000 : x.status === 'waiting_approval' ? 5000 : false) })
  const ex = data?.id === id ? data : undefined
  const start = useAction(() => api.post<Execution>('/agent/run', { lead_id: lead!.id }), { success: 'The agent started', refresh: ['/executions'], onDone: (x) => { set({ run: x.id }); setLead(null) } })
  const steps: Step[] = nodes.data?.map((n) => ex?.steps.find((s) => s.name === n.name) ?? { ...n, status: ex && !ACTIVE.includes(ex.status) && ex.status !== 'waiting_approval' ? 'skipped' : 'pending', runs: 0 }) ?? []
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[1.6fr_1fr]">
      <Card>
        <CardHeader title={ex ? ex.name : 'Workflow'} description={ex ? `Started ${dateTime(ex.created_at)}${ex.duration_ms != null ? `, took ${duration(ex.duration_ms)}` : ''}` : 'Eleven steps, with your approval before the CRM is changed'}>{ex && <Status value={ex.status} />}</CardHeader>
        {ex && (ex.error || ex.status === 'waiting_approval' || ex.status === 'failed' || ACTIVE.includes(ex.status)) && (
          <div className="mx-4 mb-4 grid gap-3 rounded-lg border bg-muted/50 p-3">
            {ex.error && <p className="text-bad">{ex.error}</p>}
            {ex.status === 'waiting_approval' && <p>Review the research and drafts before you approve. Approving updates the CRM record. No email is sent.</p>}
            <ExecutionActions execution={ex} />
          </div>
        )}
        {ex && <div className="flex flex-wrap gap-4 px-4 pb-4 text-brand-ink">
          {ex.lead_id && <Link className="hover:underline" to={`/leads/${ex.lead_id}`}>View lead</Link>}{ex.result.research_id && <Link className="hover:underline" to={`/research?tab=reports&report=${ex.result.research_id}`}>Review research</Link>}
          {ex.lead_id && !!ex.result.draft_ids?.length && <Link className="hover:underline" to={`/leads/${ex.lead_id}?tab=outreach`}>Review {ex.result.draft_ids.length} drafts</Link>}
        </div>}
        <div className="border-t p-4" aria-live="polite"><Steps steps={steps} /></div>
      </Card>
      <div className="grid gap-4">
        <Card className="p-4"><h2 className="mb-3 font-semibold">Run the agent</h2>
          <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (lead) start.mutate(undefined) }}><Field label="Lead" required>{(fid) => <LeadPicker id={fid} value={lead} onChange={setLead} />}</Field><div><Button type="submit" disabled={!lead} busy={start.isPending}><Bot />Run agent</Button></div></form></Card>
        <Card><CardHeader title="Recent runs" />{runs.data?.items.length ? <ul>{runs.data.items.map((x) => <li key={x.id}><button type="button" aria-current={x.id === id} className={cn('flex w-full items-center gap-2 border-t px-4 py-2.5 text-left -outline-offset-2 hover:bg-muted/60', x.id === id && 'bg-brand-soft')} onClick={() => set({ run: x.id })}><span className="min-w-0 flex-1"><span className="block truncate">{x.name}</span><span className="text-xs text-ink-2">{ago(x.created_at)}{x.is_synthetic && ', sample history'}</span></span><Status value={x.status} /></button></li>)}</ul> : <Empty title="No runs yet" />}</Card>
      </div>
    </div>
  )
}

export default function Research() {
  const { get, set } = useFilters()
  const { data: me } = useMe()
  const tab = get('tab') || (get('report') ? 'reports' : 'generate')
  return (
    <>
      <PageHeader title="AI Research Agent" description="Research companies, detect signals and prepare outreach for review."><Provider provider={me?.mode === 'live' ? 'gemini' : 'demo'} model={me?.ai_provider} /></PageHeader>
      <Tabs tabs={[{ id: 'generate', label: 'New research' }, { id: 'reports', label: 'Reports' }, { id: 'agent', label: 'Agent workflow' }]} value={tab} onChange={(t) => set({ tab: t, report: null, run: null, q: null })}>
        <TabPanel value="generate"><Generate /></TabPanel><TabPanel value="reports"><Reports /></TabPanel><TabPanel value="agent"><Agent /></TabPanel>
      </Tabs>
    </>
  )
}
