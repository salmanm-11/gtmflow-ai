import { Pencil, Plus, RotateCw, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { DataTable, Empty, Loaded, PageHeader, Pager, Score, Status } from '@/components/common'
import { Conditions, describe } from '@/components/records'
import { Badge, Button, Card, CardHeader, Confirm, Field, Input, Modal, Select, Switch, Tabs, TabPanel, Textarea } from '@/components/ui'
import { useAction, useApi, useCan, useFilters, useMembers } from '@/hooks'
import { api } from '@/services/api'
import type { Lead, Message, Page, Rule } from '@/types'
import { cn, label } from '@/utils'
import { INDUSTRIES, SIZES } from '@/utils/options'

interface Config { weights: Record<string, number>; icp: Record<string, string | string[]>; labels: Record<string, string> }

function Chips({ name, options, value, onChange, disabled }: { name: string; options: string[]; value: string[]; onChange: (v: string[]) => void; disabled: boolean }) {
  return (
    <fieldset disabled={disabled}><legend className="mb-1.5 text-xs font-medium text-ink-2">{name}</legend><div className="flex flex-wrap gap-1.5">{options.map((o) => {
      const on = value.includes(o)
      return <button key={o} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((v) => v !== o) : [...value, o])} className={cn('rounded-md border px-2 py-1 text-xs transition-colors', on ? 'border-brand bg-brand-soft font-medium text-brand-ink' : 'text-ink-2 hover:bg-muted')}>{o}</button>
    })}</div></fieldset>
  )
}

function Model({ config }: { config: Config }) {
  const can = useCan()
  const editable = can('scoring:configure')
  const [weights, setWeights] = useState(config.weights)
  const [icp, setIcp] = useState(config.icp)
  const total = Object.values(weights).reduce((a, b) => a + b, 0)
  const save = useAction(() => api.put<Message>('/scoring/config', { weights, icp }), { success: (r) => r.message, refresh: ['/scoring', '/leads'] })
  const list = (key: string) => (icp[key] as string[]) ?? []
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Scoring weights" description="The seven factors must add up to 100 points"><Badge tone={total === 100 ? 'good' : 'bad'}>Total {total}</Badge></CardHeader>
        <div className="space-y-4 px-4 pb-4">{Object.keys(config.labels).map((k) => (
          <div key={k}><div className="mb-1 flex items-center justify-between"><label htmlFor={`w-${k}`}>{config.labels[k]}</label><Input type="number" min={0} max={100} aria-label={`${config.labels[k]} points`} className="h-8 w-18 text-right" disabled={!editable} value={weights[k]} onChange={(e) => setWeights({ ...weights, [k]: Math.max(0, Math.min(100, Math.round(Number(e.target.value)))) })} /></div>
            <input id={`w-${k}`} type="range" min={0} max={50} disabled={!editable} value={weights[k]} className="w-full accent-brand" onChange={(e) => setWeights({ ...weights, [k]: Number(e.target.value) })} /></div>
        ))}
          <p className="text-xs text-ink-2">80 to 100 is Hot, 60 to 79 is Warm, 40 to 59 is Nurture, and below 40 is Low Priority.</p></div>
      </Card>
      <Card><CardHeader title="Ideal customer" description="What a good fit looks like, also used in AI prompts" />
        <div className="grid gap-4 px-4 pb-4">
          <Field label="Product name">{(id) => <Input id={id} maxLength={600} disabled={!editable} value={icp.product_name as string} onChange={(e) => setIcp({ ...icp, product_name: e.target.value })} />}</Field>
          <Field label="Product description">{(id) => <Textarea id={id} maxLength={600} disabled={!editable} value={icp.product_description as string} onChange={(e) => setIcp({ ...icp, product_description: e.target.value })} />}</Field>
          <Chips name="Target industries (full points)" options={INDUSTRIES} value={list('target_industries')} disabled={!editable} onChange={(v) => setIcp({ ...icp, target_industries: v })} />
          <Chips name="Related industries (partial points)" options={INDUSTRIES} value={list('adjacent_industries')} disabled={!editable} onChange={(v) => setIcp({ ...icp, adjacent_industries: v })} />
          <Chips name="Target company sizes" options={SIZES} value={list('target_sizes')} disabled={!editable} onChange={(v) => setIcp({ ...icp, target_sizes: v })} />
          <Chips name="Related company sizes" options={SIZES} value={list('adjacent_sizes')} disabled={!editable} onChange={(v) => setIcp({ ...icp, adjacent_sizes: v })} />
          <Field label="Relevant job functions" hint="Comma-separated words found in job titles">{(id) => <Input id={id} disabled={!editable} defaultValue={list('relevant_functions').join(', ')} onBlur={(e) => setIcp({ ...icp, relevant_functions: e.target.value.split(',').map((x) => x.trim().toLowerCase()).filter(Boolean) })} />}</Field>
        </div>
      </Card>
      {editable ? <div className="lg:col-span-2"><Button busy={save.isPending} disabled={total !== 100} onClick={() => save.mutate(undefined)}><Save />Save and rescore all leads</Button></div> : <p className="text-ink-2">Only managers can change the scoring model.</p>}
    </div>
  )
}

const STRATEGIES: Record<string, string> = { account_owner: 'Existing account owner', territory: 'Territory match', industry: 'Industry specialist', least_loaded: 'Lowest workload', round_robin: 'Round robin' }
function Routing() {
  const can = useCan()
  const { data: members = [] } = useMembers()
  const query = useApi<Rule[]>('/routing/rules')
  const [rule, setRule] = useState<Omit<Rule, 'id'> & { id?: string } | null>(null)
  const [removing, setRemoving] = useState<Rule | null>(null)
  const options = (success: string) => ({ success, refresh: ['/routing'], onDone: () => { setRule(null); setRemoving(null) } })
  const save = useAction(({ id, ...r }: Omit<Rule, 'id'> & { id?: string }) => { const body = { name: r.name, priority: r.priority, conditions: r.conditions, strategy: r.strategy, assignee_ids: r.assignee_ids, enabled: r.enabled }; return id ? api.put(`/routing/rules/${id}`, body) : api.post('/routing/rules', body) }, options('Routing rule saved'))
  const remove = useAction((id: string) => api.delete(`/routing/rules/${id}`), options('Routing rule deleted'))
  const names = Object.fromEntries(members.map((m) => [m.user.id, m.user.full_name]))
  const editable = can('routing:configure')
  return (
    <Card>
      <CardHeader title="Routing rules" description="Checked in order. The first rule that finds an available representative wins.">{editable && <Button size="sm" onClick={() => setRule({ name: '', priority: 50, conditions: [], strategy: 'round_robin', assignee_ids: [], enabled: true })}><Plus />Add rule</Button>}</CardHeader>
      <Loaded query={query}>{(d) => d.length ? <ol className="divide-y border-t">{d.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
          <span className="w-8 text-xs text-ink-2 tabular-nums">{r.priority}</span>
          <div className="min-w-0 flex-1"><p className="font-medium">{r.name}</p><p className="text-xs text-ink-2">{STRATEGIES[r.strategy]}{r.conditions.length > 0 && `, when ${r.conditions.map(describe).join(' and ')}`}{r.assignee_ids.length > 0 && `, only ${r.assignee_ids.map((i) => names[i] ?? 'former member').join(', ')}`}</p></div>
          <Switch aria-label={`Enable ${r.name}`} disabled={!editable || save.isPending} checked={r.enabled} onCheckedChange={(enabled) => save.mutate({ ...r, enabled })} />
          {editable && <span><Button size="iconSm" variant="ghost" aria-label={`Edit ${r.name}`} onClick={() => setRule(r)}><Pencil /></Button><Button size="iconSm" variant="ghost" aria-label={`Delete ${r.name}`} onClick={() => setRemoving(r)}><Trash2 /></Button></span>}
        </li>
      ))}</ol> : <Empty title="No routing rules" text="New leads stay unassigned until you add one." />}</Loaded>
      {rule && <Modal open wide onClose={() => setRule(null)} title={rule.id ? 'Edit routing rule' : 'Add routing rule'} footer={<><Button variant="outline" onClick={() => setRule(null)}>Cancel</Button><Button type="submit" form="rule" busy={save.isPending}>Save rule</Button></>}>
        <form id="rule" className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(rule) }}>
          <Field label="Name" required>{(id) => <Input id={id} required maxLength={160} value={rule.name} onChange={(e) => setRule({ ...rule, name: e.target.value })} />}</Field>
          <Field label="Order" hint="Lower numbers are checked first" required>{(id) => <Input id={id} type="number" required min={1} max={1000} value={rule.priority} onChange={(e) => setRule({ ...rule, priority: Number(e.target.value) })} />}</Field>
          <Field label="Assign by" className="sm:col-span-2">{(id) => <Select id={id} value={rule.strategy} onChange={(e) => setRule({ ...rule, strategy: e.target.value })}>{Object.entries(STRATEGIES).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</Select>}</Field>
          <fieldset className="sm:col-span-2"><legend className="mb-1.5 text-xs font-medium text-ink-2">Only when all of these match</legend><Conditions value={rule.conditions} onChange={(conditions) => setRule({ ...rule, conditions })} /></fieldset>
          <fieldset className="sm:col-span-2"><legend className="mb-1.5 text-xs font-medium text-ink-2">Limit to these people (everyone if none are selected)</legend><div className="flex flex-wrap gap-x-4 gap-y-1.5">{members.filter((m) => m.receives_leads).map((m) => <label key={m.id} className="flex items-center gap-1.5"><input type="checkbox" className="accent-brand" checked={rule.assignee_ids.includes(m.user.id)} onChange={(e) => setRule({ ...rule, assignee_ids: e.target.checked ? [...rule.assignee_ids, m.user.id] : rule.assignee_ids.filter((i) => i !== m.user.id) })} />{m.user.full_name}</label>)}</div></fieldset>
        </form></Modal>}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} busy={remove.isPending} onConfirm={() => removing && remove.mutate(removing.id)} title={`Delete "${removing?.name}"?`} text="Existing assignments do not change." />
    </Card>
  )
}

export default function Scoring() {
  const { get, set, page } = useFilters()
  const navigate = useNavigate()
  const can = useCan()
  const config = useApi<Config>('/scoring/config')
  const tab = get('tab') || 'ranking'
  const leads = useApi<Page<Lead>>(tab === 'ranking' ? '/leads' : null, { sort: 'score', order: 'desc', page, page_size: 20 })
  const rescore = useAction(() => api.post<Message>('/scoring/calculate', { all_leads: true }), { success: (r) => r.message, refresh: ['/leads'] })
  return (
    <>
      <PageHeader title="Lead Scoring" description="Fixed rules give each lead 0 to 100 points and a reason for every one.">{can('scoring:configure') && <Button variant="outline" busy={rescore.isPending} onClick={() => rescore.mutate(undefined)}><RotateCw />Rescore all leads</Button>}</PageHeader>
      <Tabs tabs={[{ id: 'ranking', label: 'Lead ranking' }, { id: 'model', label: 'Scoring model' }, { id: 'routing', label: 'Lead routing' }]} value={tab} onChange={(t) => set({ tab: t })}>
        <TabPanel value="ranking"><Card><Loaded query={leads} rows={8}>{(d) => <><DataTable rows={d.items} onOpen={(l) => navigate(`/leads/${l.id}?tab=score`)} openLabel={(l) => `Open score of ${l.first_name} ${l.last_name}`} empty={<Empty title="No leads yet" />} columns={[
          { key: 'name', header: 'Lead', cell: (l) => <span className="block"><span className="block truncate font-medium">{l.first_name} {l.last_name}</span><span className="block truncate text-xs text-ink-2">{l.company_name}</span></span> },
          { key: 'score', header: 'Score', cell: (l) => <Score value={l.score} /> }, { key: 'class', header: 'Priority', cell: (l) => <Status value={l.classification} /> },
          { key: 'title', header: 'Job title', hide: 'md', cell: (l) => l.job_title }, { key: 'industry', header: 'Industry', hide: 'md', cell: (l) => l.industry }, { key: 'status', header: 'Status', hide: 'sm', cell: (l) => label(l.status) },
        ]} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded></Card></TabPanel>
        <TabPanel value="model"><Loaded query={config}>{(c) => <Model config={c} />}</Loaded></TabPanel>
        <TabPanel value="routing"><Routing /></TabPanel>
      </Tabs>
    </>
  )
}
