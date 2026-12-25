import { ArrowLeft, Bot, Pencil, RefreshCw, Sparkles, Trash2, Wand2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { Detail, Empty, Loaded, PageHeader, Sample, Score, Status } from '@/components/common'
import { leadFields } from '@/components/leadForm'
import { OutreachForm } from '@/components/OutreachForm'
import { RecordForm } from '@/components/RecordForm'
import { ActivityList, DraftCard, ReportView } from '@/components/records'
import { ScoreBreakdown } from '@/components/ScoreBreakdown'
import { Button, Card, CardHeader, Confirm, Select, Tabs, TabPanel, Textarea } from '@/components/ui'
import { useAction, useApi, useCan, useFilters, useMembers } from '@/hooks'
import { api } from '@/services/api'
import type { Activity, Draft, Execution, Lead, Message, Page, Report, ReportSummary, SyncLog } from '@/types'
import { date, dateTime, label } from '@/utils'

const TABS = [['overview', 'Overview'], ['research', 'AI Research'], ['activities', 'Activities'], ['notes', 'Notes'], ['outreach', 'Outreach'], ['crm', 'CRM History'], ['score', 'Score Breakdown']].map(([id, text]) => ({ id, label: text }))

function Overview({ lead }: { lead: Lead }) {
  const can = useCan()
  const { data: members = [] } = useMembers()
  const history = useApi<{ id: string; created_at: string; from: string | null; to: string | null; rule: string; reason: string }[]>(`/leads/${lead.id}/assignments`)
  const assign = useAction((user_id: string | null) => api.post<Lead>(`/leads/${lead.id}/assign`, { user_id }), { success: 'Assignment updated', refresh: ['/leads'] })
  return (
    <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
      <Card className="p-4"><h2 className="mb-4 font-semibold">Details</h2>
        <dl className="grid gap-4 sm:grid-cols-2">
          <Detail term="Email"><a className="text-brand-ink hover:underline" href={`mailto:${lead.email}`}>{lead.email}</a></Detail><Detail term="Phone">{lead.phone}</Detail>
          <Detail term="Company">{lead.account_id ? <Link className="text-brand-ink hover:underline" to={`/accounts/${lead.account_id}`}>{lead.company_name}</Link> : lead.company_name}</Detail><Detail term="Website">{lead.website}</Detail>
          <Detail term="Industry">{lead.industry}</Detail><Detail term="Company size">{lead.company_size}</Detail><Detail term="Country">{lead.location}</Detail><Detail term="Annual revenue">{lead.annual_revenue_range}</Detail>
          <Detail term="Source">{label(lead.source)}</Detail><Detail term="Data quality">{lead.data_quality != null && `${lead.data_quality}%`}</Detail><Detail term="Last activity">{dateTime(lead.last_activity_at)}</Detail><Detail term="Created">{date(lead.created_at)}</Detail>
          <Detail term="Updated">{dateTime(lead.updated_at)}</Detail><Detail term="Lead ID"><span className="font-mono text-xs">{lead.id}</span></Detail>
          <div className="sm:col-span-2"><Detail term="Notes">{lead.notes && <span className="whitespace-pre-wrap">{lead.notes}</span>}</Detail></div>
        </dl>
      </Card>
      <Card>
        <CardHeader title="Assignment" description="Who owns this lead, and why" />
        <div className="px-4 pb-4">
          <Select aria-label="Assigned representative" disabled={!can('leads:assign') || assign.isPending} value={lead.assigned_to?.id ?? ''} onChange={(e) => assign.mutate(e.target.value || null)}>
            <option value="">Unassigned</option>{members.map((m) => <option key={m.id} value={m.user.id}>{m.user.full_name}</option>)}
          </Select>
          <ul className="mt-3 space-y-3">{history.data?.map((h) => <li key={h.id} className="border-l-2 pl-3"><p>{h.from ? `${h.from} to ` : ''}{h.to ?? 'Unassigned'}</p><p className="text-xs text-ink-2">{h.reason}</p><p className="text-xs text-ink-2">{h.rule}, {dateTime(h.created_at)}</p></li>)}</ul>
          {history.data?.length === 0 && <p className="mt-3 text-xs text-ink-2">No assignment changes recorded</p>}
        </div>
      </Card>
    </div>
  )
}

function Research({ lead }: { lead: Lead }) {
  const list = useApi<Page<ReportSummary>>('/research', { lead_id: lead.id, page_size: 20 })
  const [picked, setPicked] = useState<string | null>(null)
  const id = picked ?? list.data?.items[0]?.id ?? null
  const report = useApi<Report>(id && `/research/${id}`)
  const generate = useAction((force: boolean) => api.post<Report>('/research/generate', { company_name: lead.company_name, website: lead.website, industry: lead.industry, contact_name: `${lead.first_name} ${lead.last_name}`.trim(), contact_title: lead.job_title, lead_id: lead.id, force }), { success: 'Research report ready', refresh: ['/research'], onDone: (r) => setPicked(r.id) })
  return (
    <Loaded query={list}>{(l) => l.items.length ? (
      <Card className="p-4">
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Select aria-label="Report version" className="w-auto" value={id ?? ''} onChange={(e) => setPicked(e.target.value)}>{l.items.map((r) => <option key={r.id} value={r.id}>Report from {dateTime(r.created_at)}</option>)}</Select>
          <Button size="sm" variant="outline" busy={generate.isPending} onClick={() => generate.mutate(true)}><RefreshCw />Regenerate</Button><Link className="ml-auto text-brand-ink hover:underline" to={`/research?report=${id}`}>Open in research</Link>
        </div>
        {report.data && report.data.id === id ? <ReportView report={report.data} /> : <Loaded query={{ ...report, data: undefined }}>{() => null}</Loaded>}
      </Card>
    ) : <Card><Empty icon={Bot} title="No research yet" text="Generate a report that separates sourced facts from ideas."><Button busy={generate.isPending} onClick={() => generate.mutate(false)}><Sparkles />Generate research</Button></Empty></Card>}</Loaded>
  )
}

function Notes({ lead }: { lead: Lead }) {
  const [text, setText] = useState('')
  const query = useApi<Page<Activity>>(`/leads/${lead.id}/activities`, { kind: 'note', page_size: 100 })
  const add = useAction(() => api.post<Activity>(`/leads/${lead.id}/notes`, { text }), { success: 'Note added', refresh: ['/leads'], onDone: () => setText('') })
  return (
    <Card>
      <form className="grid gap-2 border-b p-4" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined) }}>
        <Textarea aria-label="New note" placeholder="What did you learn?" value={text} maxLength={5000} onChange={(e) => setText(e.target.value)} /><div><Button type="submit" size="sm" disabled={!text.trim()} busy={add.isPending}>Add note</Button></div>
      </form>
      <Loaded query={query}>{(d) => (d.items.length ? <ActivityList items={d.items} /> : <Empty title="No notes yet" />)}</Loaded>
    </Card>
  )
}

export default function LeadDetail() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const can = useCan()
  const { get, set } = useFilters()
  const [dialog, setDialog] = useState<'edit' | 'delete' | 'outreach' | null>(null)
  const query = useApi<Lead>(`/leads/${id}`)
  const activity = useApi<Page<Activity>>(`/leads/${id}/activities`, { page_size: 100 })
  const drafts = useApi<Page<Draft>>('/outreach', { lead_id: id, page_size: 50 })
  const logs = useApi<SyncLog[]>(`/leads/${id}/crm-history`)
  const close = () => setDialog(null)
  const refresh = ['/leads', '/scoring', '/dashboard']
  const save = useAction((body: unknown) => api.patch<Lead>(`/leads/${id}`, body), { success: 'Lead saved', refresh, onDone: close })
  const remove = useAction(() => api.delete(`/leads/${id}`), { success: 'Lead deleted', refresh: ['/leads?', '/dashboard'], onDone: () => navigate('/leads') })
  const act = useAction((verb: 'enrich' | 'crm-sync') => api.post<Message>(`/leads/${id}/${verb}`), { success: (r) => r.message, refresh })
  const agent = useAction(() => api.post<Execution>('/agent/run', { lead_id: id }), { success: 'The research agent started', refresh: ['/executions'], onDone: (x) => navigate(`/research?tab=agent&run=${x.id}`) })
  return (
    <Loaded query={query}>{(lead) => (
      <>
        <Link to="/leads" className="mb-3 inline-flex items-center gap-1.5 text-ink-2 hover:text-ink"><ArrowLeft className="size-4" />Leads</Link>
        <PageHeader title={<span className="flex flex-wrap items-center gap-2">{lead.first_name} {lead.last_name}<Status value={lead.status} /><Status value={lead.classification} />{lead.is_synthetic && <Sample />}</span>}
          description={<span className="flex flex-wrap items-center gap-3">{[lead.job_title, lead.company_name].filter(Boolean).join(' at ')}<Score value={lead.score} /></span>}>
          <Button variant="outline" size="sm" busy={act.isPending} onClick={() => act.mutate('enrich')}><Wand2 />Enrich</Button>
          {can('crm:write') && <Button variant="outline" size="sm" disabled={act.isPending} onClick={() => act.mutate('crm-sync')}><RefreshCw />Sync to CRM</Button>}
          <Button variant="outline" size="sm" onClick={() => setDialog('edit')}><Pencil />Edit</Button>
          {can('leads:delete') && <Button variant="outline" size="iconSm" aria-label="Delete lead" onClick={() => setDialog('delete')}><Trash2 /></Button>}
          <Button size="sm" busy={agent.isPending} onClick={() => agent.mutate(undefined)}><Bot />Run agent</Button>
        </PageHeader>
        <Tabs tabs={TABS} value={get('tab') || 'overview'} onChange={(tab) => set({ tab })}>
          <TabPanel value="overview"><Overview lead={lead} /></TabPanel>
          <TabPanel value="research"><Research lead={lead} /></TabPanel>
          <TabPanel value="activities"><Card><Loaded query={activity}>{(d) => <ActivityList items={d.items} />}</Loaded></Card></TabPanel>
          <TabPanel value="notes"><Notes lead={lead} /></TabPanel>
          <TabPanel value="outreach">
            <div className="mb-3"><Button size="sm" onClick={() => setDialog('outreach')}><Sparkles />Generate drafts</Button></div>
            <Loaded query={drafts}>{(d) => (d.items.length ? <div className="grid items-start gap-4 lg:grid-cols-2">{d.items.map((x) => <DraftCard key={x.id} draft={x} />)}</div> : <Card><Empty title="No drafts yet" /></Card>)}</Loaded>
          </TabPanel>
          <TabPanel value="crm">
            <Card><CardHeader title="CRM history" description={lead.external_crm_id ? `Linked to CRM record ${lead.external_crm_id}, last synced ${dateTime(lead.crm_synced_at)}` : 'Not linked to a CRM record yet'} />
              <Loaded query={logs}>{(d) => (d.length ? <ul className="divide-y px-4 pb-2">{d.map((x) => <li key={x.id} className="flex flex-wrap items-center gap-2 py-2.5"><Status value={x.operation} /><span>{label(x.object_type)} {x.direction === 'push' ? 'sent to' : 'received from'} {x.mode === 'demo' ? 'the demo CRM' : 'HubSpot'}</span>{x.error && <span className="text-bad">{x.error}</span>}<span className="ml-auto text-xs text-ink-2">{dateTime(x.created_at)}</span></li>)}</ul> : <Empty title="No syncs yet" />)}</Loaded></Card>
          </TabPanel>
          <TabPanel value="score"><ScoreBreakdown lead={lead} /></TabPanel>
        </Tabs>
        {dialog === 'edit' && <RecordForm title="Edit lead" submitLabel="Save changes" fields={leadFields(true)} initial={{ ...lead }} busy={save.isPending} onClose={close} onSubmit={(v) => save.mutate(v)} />}
        {dialog === 'outreach' && <OutreachForm lead={lead} onClose={close} />}
        <Confirm open={dialog === 'delete'} onClose={close} busy={remove.isPending} onConfirm={() => remove.mutate(undefined)} title={`Delete ${lead.first_name} ${lead.last_name}?`} text="Scores, notes and drafts for this lead are deleted too. This cannot be undone." />
      </>
    )}</Loaded>
  )
}
