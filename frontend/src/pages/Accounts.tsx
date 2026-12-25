import { Plus } from 'lucide-react'
import { useNavigate } from 'react-router'
import { accountFields } from '@/components/accountForm'
import { DataTable, Empty, FilterSelect, Loaded, PageHeader, Pager, SearchBox, type Column } from '@/components/common'
import { RecordForm } from '@/components/RecordForm'
import { Button, Card } from '@/components/ui'
import { useAction, useApi, useFilters, useMembers } from '@/hooks'
import { api } from '@/services/api'
import type { Account, Page } from '@/types'
import { date } from '@/utils'
import { COUNTRIES, INDUSTRIES, SIZES } from '@/utils/options'

const COLUMNS: Column<Account>[] = [
  { key: 'name', header: 'Account', sort: 'name', cell: (a) => <span className="block"><span className="block truncate font-medium">{a.name}</span><span className="block truncate text-xs text-ink-2">{a.domain ?? 'No website'}</span></span> },
  { key: 'industry', header: 'Industry', sort: 'industry', cell: (a) => a.industry ?? 'Unknown' }, { key: 'size', header: 'Size', hide: 'sm', cell: (a) => a.company_size ?? 'Unknown' },
  { key: 'country', header: 'Country', sort: 'country', hide: 'md', cell: (a) => a.country ?? 'Unknown' }, { key: 'owner', header: 'Owner', hide: 'md', cell: (a) => a.owner?.full_name ?? <span className="text-ink-2">No owner</span> },
  { key: 'created', header: 'Created', sort: 'created_at', hide: 'lg', cell: (a) => date(a.created_at) },
]

export default function Accounts() {
  const { get, set, page } = useFilters()
  const navigate = useNavigate()
  const { data: members = [] } = useMembers()
  const sort = get('sort') || 'name', order = get('order') || 'asc'
  const query = useApi<Page<Account>>('/accounts', { q: get('q'), industry: get('industry'), country: get('country'), company_size: get('company_size'), sort, order, page })
  const create = useAction((v: unknown) => api.post<Account>('/accounts', v), { success: 'Account added', refresh: ['/accounts', '/dashboard'], onDone: (a) => navigate(`/accounts/${a.id}`) })
  return (
    <>
      <PageHeader title="Accounts" description="Companies, matched by website domain."><Button onClick={() => set({ new: 1 })}><Plus />Add account</Button></PageHeader>
      <Card>
        <div className="flex flex-wrap gap-2 p-3">
          <SearchBox value={get('q')} onChange={(q) => set({ q })} placeholder="Search name or domain" />
          <FilterSelect name="Industry" value={get('industry')} options={INDUSTRIES} onChange={(industry) => set({ industry })} /><FilterSelect name="Country" value={get('country')} options={COUNTRIES} onChange={(country) => set({ country })} />
          <FilterSelect name="Size" value={get('company_size')} options={SIZES} format={(v) => v} onChange={(company_size) => set({ company_size })} />
        </div>
        <Loaded query={query} rows={8}>{(d) => <><DataTable columns={COLUMNS} rows={d.items} sort={sort} order={order} onSort={(s, o) => set({ sort: s, order: o })} onOpen={(a) => navigate(`/accounts/${a.id}`)} openLabel={(a) => `Open ${a.name}`} empty={<Empty title="No accounts found" text="Accounts are also created when you import leads." />} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded>
      </Card>
      {get('new') && <RecordForm title="Add account" submitLabel="Add account" fields={accountFields(members)} busy={create.isPending} onClose={() => set({ new: null })} onSubmit={(v) => create.mutate(v)} />}
    </>
  )
}
