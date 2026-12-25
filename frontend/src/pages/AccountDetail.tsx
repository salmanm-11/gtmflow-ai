import { ArrowLeft, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { accountFields, contactFields } from '@/components/accountForm'
import { Detail, Empty, Loaded, PageHeader, Priority, Sample, Score, Status } from '@/components/common'
import { ActivityList } from '@/components/records'
import { RecordForm } from '@/components/RecordForm'
import { Badge, Button, Card, CardHeader, Confirm } from '@/components/ui'
import { useAction, useApi, useCan, useMembers } from '@/hooks'
import { api } from '@/services/api'
import type { Account, Activity, Contact, Lead, Opportunity, ReportSummary, Signal } from '@/types'
import { ago, date, label, money } from '@/utils'
import { SIGNALS } from '@/utils/options'

interface Full { account: Account; leads: Lead[]; contacts: Contact[]; opportunities: Opportunity[]; signals: Signal[]; activities: Activity[]; research: ReportSummary[]; committee: { id: string; role: string; contact: Contact }[] }
const ROLES = ['champion', 'economic_buyer', 'technical_buyer', 'influencer', 'user', 'blocker']

export default function AccountDetail() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const can = useCan()
  const { data: members = [] } = useMembers()
  const [dialog, setDialog] = useState<'edit' | 'delete' | 'contact' | 'signal' | 'committee' | null>(null)
  const query = useApi<Full>(`/accounts/${id}`)
  const options = (success: string) => ({ success, refresh: ['/accounts', '/contacts', '/signals', '/dashboard'], onDone: () => setDialog(null) })
  const save = useAction((v: unknown) => api.patch(`/accounts/${id}`, v), options('Account saved'))
  const contact = useAction((v: object) => api.post('/contacts', { ...v, account_id: id }), options('Contact added'))
  const signal = useAction((v: object) => api.post('/signals', { ...v, account_id: id }), options('Signal recorded'))
  const committee = useAction((v: unknown) => api.post(`/accounts/${id}/committee`, v), options('Buying committee updated'))
  const leave = useAction((member: string) => api.delete(`/committee-members/${member}`), options('Removed from the committee'))
  const remove = useAction(() => api.delete(`/accounts/${id}`), { success: 'Account deleted', refresh: ['/dashboard'], onDone: () => navigate('/accounts') })
  const close = () => setDialog(null)
  return (
    <Loaded query={query}>{(d) => {
      const a = d.account
      return (
        <>
          <Link to="/accounts" className="mb-3 inline-flex items-center gap-1.5 text-ink-2 hover:text-ink"><ArrowLeft className="size-4" />Accounts</Link>
          <PageHeader title={<span className="flex items-center gap-2">{a.name}{a.is_synthetic && <Sample />}</span>} description={[a.industry, a.country].filter(Boolean).join(', ')}>
            <Button variant="outline" size="sm" onClick={() => setDialog('signal')}><Plus />Add signal</Button><Button variant="outline" size="sm" onClick={() => setDialog('contact')}><Plus />Add contact</Button>
            <Button variant="outline" size="sm" onClick={() => setDialog('edit')}><Pencil />Edit</Button>{can('leads:delete') && <Button variant="outline" size="iconSm" aria-label="Delete account" onClick={() => setDialog('delete')}><Trash2 /></Button>}
          </PageHeader>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <Card className="p-4 lg:col-span-2"><dl className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6"><Detail term="Website">{a.domain}</Detail><Detail term="Industry">{a.industry}</Detail><Detail term="Size">{a.company_size}</Detail><Detail term="Revenue">{a.annual_revenue_range}</Detail><Detail term="Owner">{a.owner?.full_name}</Detail><Detail term="Created">{date(a.created_at)}</Detail>{a.notes && <div className="sm:col-span-3 lg:col-span-6"><Detail term="Notes">{a.notes}</Detail></div>}</dl></Card>
            <Card><CardHeader title="Leads" /><ul className="divide-y px-4 pb-2">{d.leads.map((l) => <li key={l.id} className="flex items-center gap-3 py-2.5"><Link className="min-w-0 flex-1 truncate hover:underline" to={`/leads/${l.id}`}>{l.first_name} {l.last_name}<span className="block truncate text-xs text-ink-2">{l.job_title}</span></Link><Status value={l.status} /><Score value={l.score} /></li>)}</ul>{!d.leads.length && <Empty title="No leads" />}</Card>
            <Card><CardHeader title="Buying signals" /><ul className="divide-y px-4 pb-2">{d.signals.map((s) => <li key={s.id} className="py-2.5"><div className="flex flex-wrap items-center gap-1.5"><Badge tone="brand">{label(s.signal_type)}</Badge><Priority value={s.priority} /><span className="ml-auto text-xs text-ink-2">{ago(s.occurred_at)}</span></div><p className="mt-1.5">{s.description}</p><p className="text-xs text-ink-2">Source: {s.source}, {s.confidence} confidence</p>{s.recommended_action && <p className="mt-1 text-xs">Next: {s.recommended_action}</p>}</li>)}</ul>{!d.signals.length && <Empty title="No signals" />}</Card>
            <Card><CardHeader title="Buying committee" description="People who influence the decision">{d.contacts.length > 0 && <Button size="sm" variant="outline" onClick={() => setDialog('committee')}><Plus />Add person</Button>}</CardHeader>
              <ul className="divide-y px-4 pb-2">{d.committee.map((m) => <li key={m.id} className="flex items-center gap-2 py-2.5"><span className="min-w-0 flex-1 truncate">{m.contact.first_name} {m.contact.last_name}<span className="block truncate text-xs text-ink-2">{m.contact.job_title}</span></span><Badge>{label(m.role)}</Badge><Button size="iconSm" variant="ghost" aria-label={`Remove ${m.contact.first_name}`} onClick={() => leave.mutate(m.id)}><X /></Button></li>)}</ul>{!d.committee.length && <Empty title="No committee members" />}</Card>
            <Card><CardHeader title="Contacts" /><ul className="divide-y px-4 pb-2">{d.contacts.map((c) => <li key={c.id} className="py-2.5"><Link className="hover:underline" to={`/contacts?q=${encodeURIComponent(c.email)}`}>{c.first_name} {c.last_name}</Link><p className="truncate text-xs text-ink-2">{[c.job_title, c.email].filter(Boolean).join(', ')}</p></li>)}</ul>{!d.contacts.length && <Empty title="No contacts" />}</Card>
            <Card><CardHeader title="Opportunities" /><ul className="divide-y px-4 pb-2">{d.opportunities.map((o) => <li key={o.id} className="flex items-center gap-3 py-2.5"><Link className="min-w-0 flex-1 truncate hover:underline" to={`/pipeline?deal=${o.id}`}>{o.name}<span className="block text-xs text-ink-2">{label(o.stage)}</span></Link><span className="tabular-nums">{money(o.amount, o.currency)}</span></li>)}</ul>{!d.opportunities.length && <Empty title="No opportunities" />}</Card>
            <Card><CardHeader title="Research" /><ul className="divide-y px-4 pb-2">{d.research.map((r) => <li key={r.id} className="py-2.5"><Link className="hover:underline" to={`/research?report=${r.id}`}>Report from {date(r.created_at)}</Link><p className="text-xs text-ink-2">{label(r.evidence_quality)} evidence{r.provider === 'demo' && ', simulated'}</p></li>)}</ul>{!d.research.length && <Empty title="No research" />}</Card>
            <Card className="lg:col-span-2"><CardHeader title="Activity" /><ActivityList items={d.activities} /></Card>
          </div>
          {dialog === 'edit' && <RecordForm title="Edit account" submitLabel="Save changes" fields={accountFields(members)} initial={{ ...a, owner_id: a.owner?.id }} busy={save.isPending} onClose={close} onSubmit={(v) => save.mutate(v)} />}
          {dialog === 'contact' && <RecordForm title="Add contact" submitLabel="Add contact" fields={contactFields} busy={contact.isPending} onClose={close} onSubmit={(v) => contact.mutate({ ...v, last_name: v.last_name ?? '' })} />}
          {dialog === 'signal' && <RecordForm title="Add buying signal" description="High-priority signals rescore the lead, prepare research and alert the owner." submitLabel="Add signal" busy={signal.isPending} onClose={close} initial={{ confidence: 'medium', source: 'Manual entry' }}
            fields={[{ name: 'signal_type', label: 'Type', options: SIGNALS, required: true }, { name: 'confidence', label: 'Confidence', options: ['high', 'medium', 'low'], required: true }, { name: 'priority', label: 'Priority', options: ['high', 'medium', 'low'], hint: 'Based on the type if not set' }, { name: 'lead_id', label: 'Lead', options: d.leads.map((l) => ({ value: l.id, label: `${l.first_name} ${l.last_name}` })) }, { name: 'source', label: 'Source', required: true, maxLength: 300, wide: true }, { name: 'description', label: 'Description', type: 'textarea', required: true }]}
            onSubmit={(v) => signal.mutate(v)} />}
          {dialog === 'committee' && <RecordForm title="Add to buying committee" submitLabel="Save" busy={committee.isPending} onClose={close} fields={[{ name: 'contact_id', label: 'Contact', required: true, options: d.contacts.map((c) => ({ value: c.id, label: `${c.first_name} ${c.last_name}` })) }, { name: 'role', label: 'Role', required: true, options: ROLES }]} onSubmit={(v) => committee.mutate(v)} />}
          <Confirm open={dialog === 'delete'} onClose={close} busy={remove.isPending} onConfirm={() => remove.mutate(undefined)} title={`Delete ${a.name}?`} text="Its signals, activity and opportunities are deleted too. Leads and contacts stay, without an account. This cannot be undone." />
        </>
      )
    }}</Loaded>
  )
}
