import { DndContext, KeyboardSensor, PointerSensor, TouchSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core'
import { useQueryClient } from '@tanstack/react-query'
import { CalendarDays, GripVertical, Plus, Sparkles, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { dealFields } from '@/components/accountForm'
import { AccountPicker, Detail, Empty, FilterSelect, Loaded, PageHeader, Provider, Sample, SearchBox } from '@/components/common'
import { RecordForm } from '@/components/RecordForm'
import { Button, Card, Confirm, Field, Modal, Select } from '@/components/ui'
import { useAction, useApi, useCan, useFilters, useMembers } from '@/hooks'
import { api, type Params } from '@/services/api'
import type { Account, Opportunity } from '@/types'
import { ago, cn, date, dateTime, label, money } from '@/utils'
import { CURRENCIES, STAGES } from '@/utils/options'

interface Advice { next_action: string; rationale: string; provider: string; model: string }

const sum = (deals: Opportunity[], key: 'amount' | 'weighted_amount') => {
  const totals = new Map<string, number>()
  for (const d of deals) totals.set(d.currency, (totals.get(d.currency) ?? 0) + d[key])
  return [...totals].sort((a, b) => b[1] - a[1]).map(([c, v]) => money(v, c, true)).join(' + ') || money(0)
}

function Deal({ deal, onOpen, movable }: { deal: Opportunity; onOpen: () => void; movable: boolean }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: deal.id, disabled: !movable })
  return (
    <div ref={setNodeRef} style={transform ? { transform: `translate(${transform.x}px, ${transform.y}px)` } : undefined} className={cn('relative rounded-lg border bg-surface p-3 shadow-xs', isDragging && 'z-20 shadow-lg ring-2 ring-brand')}>
      <div className="flex items-start gap-1">
        <button type="button" className="min-w-0 flex-1 text-left" onClick={onOpen}><span className="block truncate font-medium">{deal.account.name}</span><span className="block truncate text-xs text-ink-2">{deal.name}</span></button>
        {movable && <button type="button" className="-mr-1 cursor-grab touch-none rounded p-0.5 text-ink-2 hover:bg-muted" {...attributes} {...listeners} aria-label={`Move ${deal.name}`}><GripVertical className="size-4" /></button>}
      </div>
      <p className="mt-2 font-semibold tabular-nums">{money(deal.amount, deal.currency)}<span className="ml-1.5 text-xs font-normal text-ink-2">{deal.probability}%</span></p>
      {deal.next_action && <p className="mt-1 line-clamp-2 text-xs text-ink-2">{deal.next_action}</p>}
      <p className="mt-2 flex items-center justify-between gap-2 text-xs text-ink-2"><span className="truncate">{deal.owner?.full_name ?? 'No owner'}</span>{deal.expected_close_date && <span className="flex shrink-0 items-center gap-1"><CalendarDays className="size-3" />{date(deal.expected_close_date)}</span>}</p>
    </div>
  )
}

function Stage({ stage, deals, children }: { stage: string; deals: Opportunity[]; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: stage })
  return (
    <section ref={setNodeRef} aria-label={label(stage)} className={cn('flex w-64 shrink-0 flex-col rounded-xl border bg-muted/50 transition-colors', isOver && 'border-brand bg-brand-soft')}>
      <header className="border-b px-3 py-2.5"><h2 className="flex justify-between font-medium">{label(stage)}<span className="text-ink-2">{deals.length}</span></h2><p className="truncate text-xs text-ink-2">{sum(deals, 'amount')}</p></header>
      <div className="flex min-h-32 flex-1 flex-col gap-2 p-2">{children}</div>
    </section>
  )
}

function DealDialog({ deal, onClose, onEdit }: { deal: Opportunity; onClose: () => void; onEdit: () => void }) {
  const can = useCan()
  const [advice, setAdvice] = useState<Advice | null>(null)
  const [removing, setRemoving] = useState(false)
  const history = useApi<{ id: string; from_stage: string | null; to_stage: string; created_at: string }[]>(`/opportunities/${deal.id}/history`)
  const refresh = ['/opportunities', '/dashboard', '/accounts']
  const suggest = useAction(() => api.post<Advice>(`/opportunities/${deal.id}/next-step`), { refresh: ['/research/usage'], onDone: setAdvice })
  const update = useAction((v: unknown) => api.patch(`/opportunities/${deal.id}`, v), { success: 'Opportunity updated', refresh })
  const remove = useAction(() => api.delete(`/opportunities/${deal.id}`), { success: 'Opportunity deleted', refresh, onDone: onClose })
  const editable = can('deals:write')
  return (
    <Modal open wide onClose={onClose} title={deal.name} footer={editable && <><Button variant="ghost" className="mr-auto text-bad" onClick={() => setRemoving(true)}><Trash2 />Delete</Button><Button variant="outline" onClick={onEdit}>Edit</Button></>}>
      <div className="grid gap-5">
        <dl className="grid gap-4 sm:grid-cols-3">
          <Detail term="Account"><Link className="text-brand-ink hover:underline" to={`/accounts/${deal.account.id}`}>{deal.account.name}</Link></Detail><Detail term="Contact">{deal.contact && `${deal.contact.first_name} ${deal.contact.last_name}`}</Detail><Detail term="Owner">{deal.owner?.full_name}</Detail>
          <Detail term="Value">{money(deal.amount, deal.currency)}</Detail><Detail term="Weighted value">{money(deal.weighted_amount, deal.currency)} at {deal.probability}%</Detail><Detail term="Expected close">{date(deal.expected_close_date)}</Detail>
          <Detail term="Last activity">{ago(deal.last_activity_at)}</Detail>
          <Field label="Stage">{(id) => <Select id={id} disabled={!editable || update.isPending} value={deal.stage} onChange={(e) => update.mutate({ stage: e.target.value })}>{STAGES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>}</Field>
          {deal.is_synthetic && <div className="self-end"><Sample /></div>}
        </dl>
        <div className="rounded-lg border p-4"><p className="text-xs text-ink-2">Next action</p><p className="mt-1">{deal.next_action ?? 'Not set'}</p>
          {advice ? <div className="mt-3 border-t pt-3" aria-live="polite"><Provider provider={advice.provider} model={advice.model} /><p className="mt-2 font-medium">{advice.next_action}</p><p className="mt-1 text-xs text-ink-2">{advice.rationale}</p>{editable && <Button size="sm" className="mt-2" busy={update.isPending} onClick={() => { update.mutate({ next_action: advice.next_action.slice(0, 300) }); setAdvice(null) }}>Use this action</Button>}</div>
            : <Button size="sm" variant="soft" className="mt-3" busy={suggest.isPending} onClick={() => suggest.mutate(undefined)}><Sparkles />Suggest a next step</Button>}
        </div>
        <div><h3 className="mb-2 font-medium">History</h3><ul className="space-y-1.5">{history.data?.map((h) => <li key={h.id} className="flex justify-between gap-3"><span>{h.from_stage ? `${label(h.from_stage)} to ${label(h.to_stage)}` : `Created in ${label(h.to_stage)}`}</span><span className="text-xs text-ink-2">{dateTime(h.created_at)}</span></li>)}</ul></div>
      </div>
      <Confirm open={removing} onClose={() => setRemoving(false)} busy={remove.isPending} onConfirm={() => remove.mutate(undefined)} title="Delete this opportunity?" text="Its history is deleted too. This cannot be undone." />
    </Modal>
  )
}

export default function Pipeline() {
  const { get, set } = useFilters()
  const can = useCan()
  const client = useQueryClient()
  const { data: members = [] } = useMembers()
  const [form, setForm] = useState<Opportunity | 'new' | null>(null)
  const [account, setAccount] = useState<Account | null>(null)
  const params: Params = { q: get('q'), owner_id: get('owner'), currency: get('currency') }
  const query = useApi<Opportunity[]>('/opportunities', params)
  const open = query.data?.find((o) => o.id === get('deal'))
  const refresh = ['/opportunities', '/dashboard', '/accounts', '/analytics']
  const move = useAction(({ id, stage }: { id: string; stage: string }) => api.patch<Opportunity>(`/opportunities/${id}`, { stage }), { success: (o) => `Moved to ${label(o.stage)}`, refresh })
  const current = form === 'new' ? null : form
  const save = useAction((v: object) => (current ? api.patch(`/opportunities/${current.id}`, v) : api.post('/opportunities', v)), { success: 'Opportunity saved', refresh, onDone: () => setForm(null) })
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }), useSensor(TouchSensor), useSensor(KeyboardSensor, { coordinateGetter: (e, { currentCoordinates: c }) => (e.code === 'ArrowRight' ? { ...c, x: c.x + 268 } : e.code === 'ArrowLeft' ? { ...c, x: c.x - 268 } : undefined) }))
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    const deal = query.data?.find((o) => o.id === active.id)
    if (!over || !deal || deal.stage === over.id) return
    const key = ['/opportunities', params]
    client.setQueryData<Opportunity[]>(key, (old) => old?.map((o) => (o.id === deal.id ? { ...o, stage: String(over.id) } : o)))
    move.mutate({ id: deal.id, stage: String(over.id) }, { onError: () => client.invalidateQueries({ queryKey: key }) })
  }
  return (
    <>
      <PageHeader title="Sales Pipeline" description="Drag a deal by its handle, or open it to change the stage.">{can('deals:write') && <Button onClick={() => { setAccount(null); setForm('new') }}><Plus />Add opportunity</Button>}</PageHeader>
      <div className="mb-4 flex flex-wrap gap-2"><SearchBox value={get('q')} onChange={(q) => set({ q })} placeholder="Search deals or accounts" /><FilterSelect name="Owner" value={get('owner')} options={members.map((m) => ({ value: m.user.id, label: m.user.full_name }))} onChange={(owner) => set({ owner })} /><FilterSelect name="Currency" value={get('currency')} options={CURRENCIES} format={(v) => v} onChange={(currency) => set({ currency })} /></div>
      <Loaded query={query}>{(deals) => {
        const active = deals.filter((d) => !d.stage.startsWith('closed'))
        return <>
          <dl className="mb-4 grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-line lg:grid-cols-4">{[['Open deals', active.length], ['Open value', sum(active, 'amount')], ['Weighted value', sum(active, 'weighted_amount')], ['Won value', sum(deals.filter((d) => d.stage === 'closed_won'), 'amount')]].map(([k, v]) => <div key={k} className="bg-surface p-3"><dt className="text-xs text-ink-2">{k}</dt><dd className="mt-0.5 font-semibold tabular-nums">{v}</dd></div>)}</dl>
          {!deals.length && <Card className="mb-4"><Empty title="No opportunities found" text="Add one, or change the filters." /></Card>}
          <DndContext sensors={sensors} onDragEnd={onDragEnd} accessibility={{ announcements: { onDragStart: () => 'Picked up the deal. Use the arrow keys to move between stages.', onDragOver: ({ over }) => (over ? `Over ${label(String(over.id))}` : undefined), onDragEnd: ({ over }) => (over ? `Dropped in ${label(String(over.id))}` : 'Dropped'), onDragCancel: () => 'Move cancelled' } }}>
            <div className="flex gap-3 overflow-x-auto pb-3">{STAGES.map((s) => { const own = deals.filter((d) => d.stage === s); return <Stage key={s} stage={s} deals={own}>{own.map((d) => <Deal key={d.id} deal={d} movable={can('deals:write')} onOpen={() => set({ deal: d.id })} />)}</Stage> })}</div>
          </DndContext>
        </>
      }}</Loaded>
      {open && !form && <DealDialog deal={open} onClose={() => set({ deal: null })} onEdit={() => setForm(open)} />}
      {form && <RecordForm title={current ? 'Edit opportunity' : 'Add opportunity'} submitLabel="Save opportunity" fields={dealFields(members, STAGES, CURRENCIES)} initial={current ? { ...current, owner_id: current.owner?.id } : { stage: 'new_lead', currency: 'USD' }} busy={save.isPending} onClose={() => setForm(null)}
        onSubmit={(v) => { if (!current && !account) return void toast.error('Choose an account'); save.mutate({ ...v, ...(current ? {} : { account_id: account!.id }) }) }}>
        {!current && <Field label="Account" required className="sm:col-span-2">{(id) => <AccountPicker id={id} value={account} onChange={setAccount} />}</Field>}
      </RecordForm>}
    </>
  )
}
