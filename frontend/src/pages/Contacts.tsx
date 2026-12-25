import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { contactFields } from '@/components/accountForm'
import { AccountPicker, DataTable, Empty, Loaded, PageHeader, Pager, SearchBox, type Column } from '@/components/common'
import { RecordForm } from '@/components/RecordForm'
import { Button, Card, Confirm, Field } from '@/components/ui'
import { useAction, useApi, useCan, useFilters } from '@/hooks'
import { api } from '@/services/api'
import type { Account, Contact, Page } from '@/types'

export default function Contacts() {
  const { get, set, page } = useFilters()
  const can = useCan()
  const [editing, setEditing] = useState<Contact | 'new' | null>(null)
  const [account, setAccount] = useState<{ id: string; name: string } | null>(null)
  const [removing, setRemoving] = useState<Contact | null>(null)
  const sort = get('sort') || 'first_name', order = get('order') || 'asc'
  const query = useApi<Page<Contact>>('/contacts', { q: get('q'), sort, order, page })
  const current = editing === 'new' ? null : editing
  const save = useAction((v: object) => (current ? api.patch(`/contacts/${current.id}`, v) : api.post('/contacts', v)), { success: 'Contact saved', refresh: ['/contacts', '/accounts'], onDone: () => setEditing(null) })
  const remove = useAction((id: string) => api.delete(`/contacts/${id}`), { success: 'Contact deleted', refresh: ['/contacts', '/accounts'], onDone: () => setRemoving(null) })
  const open = (c: Contact | 'new') => { setAccount(c === 'new' ? null : c.account); setEditing(c) }
  const columns: Column<Contact>[] = [
    { key: 'name', header: 'Contact', sort: 'first_name', cell: (c) => <span className="block"><span className="block truncate font-medium">{c.first_name} {c.last_name}</span><span className="block truncate text-xs text-ink-2">{c.job_title}</span></span> },
    { key: 'email', header: 'Email', sort: 'email', cell: (c) => <a className="block truncate text-brand-ink hover:underline" href={`mailto:${c.email}`}>{c.email}</a> },
    { key: 'account', header: 'Account', hide: 'sm', cell: (c) => (c.account ? <Link className="hover:underline" to={`/accounts/${c.account.id}`}>{c.account.name}</Link> : <span className="text-ink-2">None</span>) },
    { key: 'phone', header: 'Phone', hide: 'md', cell: (c) => c.phone ?? <span className="text-ink-2">Not set</span> },
    { key: 'actions', header: 'Actions', align: 'right', cell: (c) => <span className="inline-flex"><Button size="iconSm" variant="ghost" aria-label={`Edit ${c.first_name} ${c.last_name}`} onClick={() => open(c)}><Pencil /></Button>{can('leads:delete') && <Button size="iconSm" variant="ghost" aria-label={`Delete ${c.first_name} ${c.last_name}`} onClick={() => setRemoving(c)}><Trash2 /></Button>}</span> },
  ]
  return (
    <>
      <PageHeader title="Contacts" description="People at your accounts."><Button onClick={() => open('new')}><Plus />Add contact</Button></PageHeader>
      <Card>
        <div className="flex p-3"><SearchBox value={get('q')} onChange={(q) => set({ q })} placeholder="Search name, email or job title" /></div>
        <Loaded query={query} rows={8}>{(d) => <><DataTable columns={columns} rows={d.items} sort={sort} order={order} onSort={(s, o) => set({ sort: s, order: o })} empty={<Empty title="No contacts found" />} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded>
      </Card>
      {editing && <RecordForm title={current ? 'Edit contact' : 'Add contact'} submitLabel="Save contact" fields={contactFields} initial={current ? { ...current } : undefined} busy={save.isPending} onClose={() => setEditing(null)} onSubmit={(v) => save.mutate({ ...v, last_name: v.last_name ?? '', account_id: account?.id ?? null })}>
        <Field label="Account" className="sm:col-span-2">{(id) => <AccountPicker id={id} value={account as Account | null} onChange={setAccount} />}</Field>
      </RecordForm>}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} busy={remove.isPending} onConfirm={() => removing && remove.mutate(removing.id)} title={`Delete ${removing?.first_name} ${removing?.last_name}?`} text="This cannot be undone." />
    </>
  )
}
