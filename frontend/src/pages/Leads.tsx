import { Download, Plus, Trash2, Upload, UserCheck, X } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { DataTable, Empty, FilterSelect, Loaded, PageHeader, Pager, SearchBox, Score, Status, type Column } from '@/components/common'
import { ImportDialog } from '@/components/ImportDialog'
import { leadFields } from '@/components/leadForm'
import { RecordForm } from '@/components/RecordForm'
import { Button, Card, Confirm, Input, Menu, MenuItem } from '@/components/ui'
import { useAction, useApi, useCan, useFilters, useMembers } from '@/hooks'
import { api, request } from '@/services/api'
import type { Lead, Message, Page } from '@/types'
import { ago, date, download, label } from '@/utils'
import { CLASSES, COUNTRIES, INDUSTRIES, SIZES, SOURCES, STATUSES } from '@/utils/options'

const COLUMNS: Column<Lead>[] = [
  { key: 'name', header: 'Lead', sort: 'name', cell: (l) => <span className="block"><span className="block truncate font-medium">{l.first_name} {l.last_name}</span><span className="block truncate text-xs text-ink-2">{l.job_title ?? l.email}</span></span> },
  { key: 'company', header: 'Company', sort: 'company_name', cell: (l) => <span className="block"><span className="block truncate">{l.company_name}</span><span className="block truncate text-xs text-ink-2">{l.industry ?? 'Industry unknown'}</span></span> },
  { key: 'score', header: 'Score', sort: 'score', cell: (l) => <Score value={l.score} /> },
  { key: 'class', header: 'Priority', hide: 'md', cell: (l) => <Status value={l.classification} /> },
  { key: 'status', header: 'Status', sort: 'status', hide: 'sm', cell: (l) => <Status value={l.status} /> },
  { key: 'owner', header: 'Assigned to', hide: 'md', cell: (l) => l.assigned_to?.full_name ?? <span className="text-ink-2">Unassigned</span> },
  { key: 'source', header: 'Source', hide: 'lg', cell: (l) => label(l.source) },
  { key: 'activity', header: 'Last activity', sort: 'last_activity_at', hide: 'lg', cell: (l) => <span className="text-ink-2">{ago(l.last_activity_at)}</span> },
  { key: 'created', header: 'Created', sort: 'created_at', hide: 'lg', cell: (l) => <span className="whitespace-nowrap text-ink-2">{date(l.created_at)}</span> },
]
const KEYS = ['q', 'status', 'source', 'industry', 'company_size', 'location', 'classification', 'assigned_to', 'min_score', 'max_score', 'created_from', 'created_to']

export default function Leads() {
  const { get, set, page } = useFilters()
  const navigate = useNavigate()
  const can = useCan()
  const { data: members = [] } = useMembers()
  const [selected, setSelected] = useState(new Set<string>())
  const [more, setMore] = useState(() => ['min_score', 'max_score', 'created_from', 'created_to', 'company_size', 'location'].some(get))
  const [deleting, setDeleting] = useState(false)
  const sort = get('sort') || 'created_at', order = get('order') || 'desc'
  const filters = Object.fromEntries(KEYS.map((k) => [k, get(k)]))
  const query = useApi<Page<Lead>>('/leads', { ...filters, sort, order, page, page_size: 25 })
  const refresh = ['/leads', '/dashboard', '/scoring']
  const bulk = useAction((body: Record<string, unknown>) => api.post<Message>('/leads/bulk', { lead_ids: [...selected], ...body }), { success: (r) => r.message, refresh, onDone: () => { setSelected(new Set()); setDeleting(false) } })
  const create = useAction((body: unknown) => api.post<Lead>('/leads', body), { success: 'Lead added', refresh, onDone: (l) => navigate(`/leads/${l.id}`) })
  const exportCsv = useAction(async () => {
    const response = await request('GET', '/leads/export', { params: { ...filters, sort, order } })
    download(`leads-${new Date().toISOString().slice(0, 10)}.csv`, await response.blob(), 'text/csv')
  }, { success: 'Export downloaded', refresh: [] })
  const filtered = KEYS.some(get)
  return (
    <>
      <PageHeader title="Leads" description="Search, score and assign every prospect.">
        <Button variant="outline" busy={exportCsv.isPending} onClick={() => exportCsv.mutate(undefined)}><Download />Export</Button>
        <Button variant="outline" onClick={() => set({ import: 1 })}><Upload />Import</Button>
        <Button onClick={() => set({ new: 1 })}><Plus />Add lead</Button>
      </PageHeader>
      <Card>
        <div className="flex flex-wrap items-center gap-2 p-3">
          <SearchBox value={get('q')} onChange={(q) => set({ q })} placeholder="Search name, email or company" />
          <FilterSelect name="Status" value={get('status')} options={STATUSES} onChange={(status) => set({ status })} />
          <FilterSelect name="Priority" value={get('classification')} options={CLASSES} onChange={(classification) => set({ classification })} />
          <FilterSelect name="Industry" value={get('industry')} options={INDUSTRIES} onChange={(industry) => set({ industry })} />
          <FilterSelect name="Source" value={get('source')} options={SOURCES} onChange={(source) => set({ source })} />
          <FilterSelect name="Owner" value={get('assigned_to')} options={members.map((m) => ({ value: m.user.id, label: m.user.full_name }))} onChange={(assigned_to) => set({ assigned_to })} />
          <Button variant="ghost" size="sm" aria-expanded={more} onClick={() => setMore(!more)}>{more ? 'Fewer filters' : 'More filters'}</Button>
          {filtered && <Button variant="ghost" size="sm" onClick={() => set(Object.fromEntries(KEYS.map((k) => [k, null])))}><X />Clear filters</Button>}
        </div>
        {more && (
          <div className="flex flex-wrap items-center gap-2 px-3 pb-3 text-xs text-ink-2">
            <FilterSelect name="Size" value={get('company_size')} options={SIZES} format={(v) => v} onChange={(company_size) => set({ company_size })} />
            <FilterSelect name="Country" value={get('location')} options={COUNTRIES} onChange={(location) => set({ location })} />
            <span>Score</span>
            <Input type="number" min={0} max={100} className="w-20" aria-label="Minimum score" placeholder="Min" value={get('min_score')} onChange={(e) => set({ min_score: e.target.value })} />
            <Input type="number" min={0} max={100} className="w-20" aria-label="Maximum score" placeholder="Max" value={get('max_score')} onChange={(e) => set({ max_score: e.target.value })} />
            <span>Created</span>
            <Input type="date" className="w-auto" aria-label="Created from" value={get('created_from')} onChange={(e) => set({ created_from: e.target.value })} />
            <Input type="date" className="w-auto" aria-label="Created to" value={get('created_to')} onChange={(e) => set({ created_to: e.target.value })} />
          </div>
        )}
        {selected.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-t bg-brand-soft px-4 py-2">
            <span className="mr-2 font-medium">{selected.size} selected</span>
            {can('leads:assign') && <Menu align="start" trigger={<Button size="sm" variant="outline"><UserCheck />Assign</Button>}>
              <MenuItem onSelect={() => bulk.mutate({ action: 'auto_route' })}>Use routing rules</MenuItem>
              {members.filter((m) => m.receives_leads).map((m) => <MenuItem key={m.id} onSelect={() => bulk.mutate({ action: 'assign', user_id: m.user.id })}>{m.user.full_name}</MenuItem>)}
            </Menu>}
            <Menu align="start" trigger={<Button size="sm" variant="outline">Set status</Button>}>{STATUSES.map((s) => <MenuItem key={s} onSelect={() => bulk.mutate({ action: 'status', status: s })}>{label(s)}</MenuItem>)}</Menu>
            <Button size="sm" variant="outline" busy={bulk.isPending} onClick={() => bulk.mutate({ action: 'score' })}>Recalculate scores</Button>
            {can('leads:assign') && <Button size="sm" variant="outline" className="text-bad" onClick={() => setDeleting(true)}><Trash2 />Delete</Button>}
            <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Clear</Button>
          </div>
        )}
        <Loaded query={query} rows={8}>{(d) => <>
          <DataTable columns={COLUMNS} rows={d.items} sort={sort} order={order} onSort={(s, o) => set({ sort: s, order: o })} onOpen={(l) => navigate(`/leads/${l.id}`)} openLabel={(l) => `Open ${l.first_name} ${l.last_name}`} selected={selected} onSelect={setSelected}
            empty={filtered ? <Empty title="No leads match these filters" text="Change or clear a filter to see more." /> : <Empty title="No leads yet" text="Add your first lead or import a file."><Button onClick={() => set({ new: 1 })}><Plus />Add lead</Button><Button variant="outline" onClick={() => set({ import: 1 })}><Upload />Import</Button></Empty>} />
          <Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => { set({ page: p }); setSelected(new Set()) }} />
        </>}</Loaded>
      </Card>
      {get('new') && <RecordForm title="Add lead" submitLabel="Add lead" fields={leadFields(false)} initial={{ source: 'manual' }} busy={create.isPending} onClose={() => set({ new: null })} onSubmit={(v) => create.mutate(v)} />}
      {get('import') && <ImportDialog onClose={() => set({ import: null })} />}
      <Confirm open={deleting} onClose={() => setDeleting(false)} busy={bulk.isPending} onConfirm={() => bulk.mutate({ action: 'delete' })} title={`Delete ${selected.size} lead(s)?`} text="Their scores, notes and drafts are deleted too. This cannot be undone." />
    </>
  )
}
