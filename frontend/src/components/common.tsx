import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown, FlaskConical, Inbox, RotateCw, Search, Sparkles, TriangleAlert, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useApi, useDebounced } from '@/hooks'
import type { Account, Lead, Page } from '@/types'
import { cn, label, number } from '@/utils'
import { Badge, Button, Card, Input, Select, Skeleton, type Tone } from './ui'

export function PageHeader({ title, description, children }: { title: ReactNode; description?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-ink-2">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  )
}

export function Empty({ title, text, icon: Icon = Inbox, children }: { title: string; text?: string; icon?: LucideIcon; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
      <Icon className="size-6 text-ink-2" aria-hidden />
      <p className="font-medium">{title}</p>
      {text && <p className="max-w-sm text-sm text-ink-2">{text}</p>}
      {children && <div className="mt-2 flex flex-wrap justify-center gap-2">{children}</div>}
    </div>
  )
}

/** One place for the loading, error and ready states of a query. */
export function Loaded<T>({ query, children, rows = 4 }: { query: { data: T | undefined; error: Error | null; refetch: () => unknown }; children: (data: T) => ReactNode; rows?: number }) {
  if (query.data !== undefined) return <>{children(query.data)}</>
  if (query.error)
    return (
      <Card><Empty icon={TriangleAlert} title="This could not be loaded" text={query.error.message}><Button variant="outline" onClick={() => query.refetch()}><RotateCw />Try again</Button></Empty></Card>
    )
  return <div className="grid gap-3" role="status" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-16" />)}</div>
}

const STATUS: Record<string, Tone> = {
  Hot: 'bad', Warm: 'warn', Nurture: 'brand', new: 'brand', contacted: 'neutral', qualified: 'good', converted: 'good', nurture: 'warn', disqualified: 'neutral',
  completed: 'good', success: 'good', approved: 'good', connected: 'good', healthy: 'good', created: 'good', updated: 'good', high: 'good', accepted: 'good',
  running: 'brand', queued: 'neutral', simulated: 'brand', draft: 'neutral', pending: 'neutral', skipped: 'neutral', medium: 'warn', partial: 'warn', waiting: 'warn',
  waiting_approval: 'warn', degraded: 'warn', conflict: 'warn', possible_duplicate: 'warn', duplicate: 'neutral', failed: 'bad', error: 'bad', down: 'bad', rejected: 'bad', cancelled: 'neutral', low: 'neutral',
}
export const Status = ({ value }: { value: string | null | undefined }) => (value ? <Badge tone={STATUS[value] ?? 'neutral'}>{label(value)}</Badge> : <span className="text-ink-2">Not set</span>)
export const Priority = ({ value }: { value: string }) => <Badge tone={value === 'high' ? 'bad' : value === 'medium' ? 'warn' : 'neutral'}>{label(value)} priority</Badge>
export const Sample = () => <Badge title="Generated demonstration data"><FlaskConical />Synthetic</Badge>
export const Provider = ({ provider, model }: { provider: string; model?: string }) =>
  provider === 'demo' ? <Badge tone="warn"><FlaskConical />Simulated AI</Badge> : <Badge tone="brand"><Sparkles />{model ?? 'Gemini'}</Badge>

export function Score({ value }: { value: number | null }) {
  if (value === null) return <span className="text-ink-2">Not scored</span>
  const color = value >= 80 ? 'bg-rose-600' : value >= 60 ? 'bg-amber-500' : value >= 40 ? 'bg-brand' : 'bg-slate-400'
  return (
    <span className="inline-flex items-center gap-2 tabular-nums">
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-muted" aria-hidden><span className={cn('block h-full rounded-full', color)} style={{ width: `${value}%` }} /></span>
      {value}
    </span>
  )
}

export interface Column<T> { key: string; header: string; cell: (row: T) => ReactNode; sort?: string; align?: 'right'; hide?: 'sm' | 'md' | 'lg' }
const HIDE = { sm: 'hidden sm:table-cell', md: 'hidden md:table-cell', lg: 'hidden xl:table-cell' }

export function DataTable<T extends { id: string }>({ columns, rows, sort, order, onSort, onOpen, openLabel, selected, onSelect, empty }: {
  columns: Column<T>[]; rows: T[]; sort?: string; order?: string; onSort?: (key: string, order: 'asc' | 'desc') => void
  onOpen?: (row: T) => void; openLabel?: (row: T) => string; selected?: Set<string>; onSelect?: (ids: Set<string>) => void; empty: ReactNode
}) {
  if (!rows.length) return <>{empty}</>
  const allChecked = selected && rows.every((r) => selected.has(r.id))
  const toggle = (ids: string[], on: boolean) => {
    const next = new Set(selected)
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)))
    onSelect?.(next)
  }
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-y bg-muted/50 text-xs text-ink-2">
            {selected && <th className="w-10 py-2 pl-4"><input type="checkbox" className="accent-brand" aria-label="Select all rows on this page" checked={allChecked} onChange={(e) => toggle(rows.map((r) => r.id), e.target.checked)} /></th>}
            {columns.map((c) => (
              <th key={c.key} aria-sort={c.sort && sort === c.sort ? (order === 'asc' ? 'ascending' : 'descending') : undefined}
                className={cn('px-3 py-2 font-medium whitespace-nowrap first:pl-4 last:pr-4', c.align === 'right' && 'text-right', c.hide && HIDE[c.hide])}>
                {c.sort && onSort ? (
                  <button type="button" className="inline-flex items-center gap-1 hover:text-ink" onClick={() => onSort(c.sort!, sort === c.sort && order === 'desc' ? 'asc' : 'desc')}>
                    {c.header}{sort === c.sort ? order === 'asc' ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" /> : <ChevronsUpDown className="size-3 opacity-50" />}
                  </button>
                ) : c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className={cn('border-b last:border-0', onOpen && 'cursor-pointer hover:bg-muted/50', selected?.has(row.id) && 'bg-brand-soft/50')} onClick={() => onOpen?.(row)}>
              {selected && <td className="py-2.5 pl-4" onClick={(e) => e.stopPropagation()}><input type="checkbox" className="accent-brand" aria-label="Select row" checked={selected.has(row.id)} onChange={(e) => toggle([row.id], e.target.checked)} /></td>}
              {columns.map((c, i) => (
                <td key={c.key} className={cn('max-w-72 px-3 py-2.5 first:pl-4 last:pr-4', c.align === 'right' && 'text-right tabular-nums', c.hide && HIDE[c.hide])}>
                  {i === 0 && onOpen ? <button type="button" className="max-w-full text-left" aria-label={openLabel?.(row)} onClick={(e) => { e.stopPropagation(); onOpen(row) }}>{c.cell(row)}</button> : c.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (page: number) => void }) {
  const last = Math.max(1, Math.ceil(total / size))
  if (!total) return null
  return (
    <div className="flex items-center justify-between gap-3 border-t px-4 py-2.5 text-xs text-ink-2">
      <span className="tabular-nums">{number((page - 1) * size + 1)} to {number(Math.min(total, page * size))} of {number(total)}</span>
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="iconSm" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft /></Button>
        <span className="tabular-nums">Page {page} of {last}</span>
        <Button variant="ghost" size="iconSm" aria-label="Next page" disabled={page >= last} onClick={() => onPage(page + 1)}><ChevronRight /></Button>
      </div>
    </div>
  )
}

export function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (value: string) => void; placeholder: string }) {
  const [text, setText] = useState(value)
  const debounced = useDebounced(text)
  const [seen, setSeen] = useState(value)
  if (value !== seen) { setSeen(value); if (value !== debounced) setText(value) }
  const latest = useRef(onChange)
  useEffect(() => { latest.current = onChange })
  const applied = useRef(value)
  useEffect(() => { if (debounced !== applied.current) { applied.current = debounced; latest.current(debounced) } }, [debounced])
  return (
    <div className="relative min-w-52 flex-1">
      <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-ink-2" aria-hidden />
      <Input className="pl-9" type="search" value={text} placeholder={placeholder} aria-label={placeholder} onChange={(e) => setText(e.target.value)} />
    </div>
  )
}

export function FilterSelect({ name, value, options, onChange, format = label }: { name: string; value: string; options: (string | { value: string; label: string })[]; onChange: (value: string) => void; format?: (v: string) => string }) {
  return (
    <Select aria-label={name} className={cn('w-auto max-w-44', value && 'border-brand')} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{name}: all</option>
      {options.map((o) => (typeof o === 'string' ? <option key={o} value={o}>{format(o)}</option> : <option key={o.value} value={o.value}>{o.label}</option>))}
    </Select>
  )
}

/** Keyboard-friendly search for one record. */
function Picker<T extends { id: string }>({ id, path, value, onChange, text, sub, placeholder }: {
  id?: string; path: string; value: T | null; onChange: (value: T | null) => void; text: (row: T) => string; sub: (row: T) => string; placeholder: string
}) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const { data } = useApi<Page<T>>(open ? path : null, { q: useDebounced(query, 200), page_size: 8 })
  const items = data?.items ?? []
  const pick = (row: T) => { onChange(row); setOpen(false); setQuery('') }
  const listId = `${id ?? 'picker'}-list`
  return (
    <div className="relative" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setOpen(false)}>
      <Input id={id} role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" autoComplete="off" placeholder={placeholder}
        aria-activedescendant={open && items[active] ? `${listId}-${active}` : undefined}
        value={open ? query : value ? `${text(value)} (${sub(value)})` : ''} onFocus={() => { setOpen(true); setActive(0) }} onChange={(e) => { setQuery(e.target.value); setActive(0); setOpen(true) }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive((i) => Math.min(i + 1, items.length - 1)) }
          else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)) }
          else if (e.key === 'Enter' && open) { e.preventDefault(); if (items[active]) pick(items[active]) }
          else if (e.key === 'Escape' && open) { e.stopPropagation(); setOpen(false) }
        }} />
      {open && (
        <ul id={listId} role="listbox" className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border bg-surface p-1 shadow-lg">
          {items.map((row, i) => (
            <li key={row.id} id={`${listId}-${i}`} role="option" aria-selected={i === active} className={cn('cursor-pointer rounded-md px-2.5 py-1.5', i === active && 'bg-muted')}
              onMouseDown={(e) => { e.preventDefault(); pick(row) }} onMouseEnter={() => setActive(i)}>
              <span className="block truncate">{text(row)}</span><span className="block truncate text-xs text-ink-2">{sub(row)}</span>
            </li>
          ))}
          {!items.length && <li className="px-2.5 py-2 text-ink-2">{data ? 'No matches' : 'Searching...'}</li>}
        </ul>
      )}
    </div>
  )
}
export const LeadPicker = (p: { id?: string; value: Lead | null; onChange: (lead: Lead | null) => void }) => (
  <Picker<Lead> {...p} path="/leads" placeholder="Search leads by name, company or email" text={(l) => `${l.first_name} ${l.last_name}`} sub={(l) => l.company_name} />
)
export const AccountPicker = (p: { id?: string; value: Account | null; onChange: (account: Account | null) => void }) => (
  <Picker<Account> {...p} path="/accounts" placeholder="Search accounts" text={(a) => a.name} sub={(a) => a.domain ?? a.industry ?? 'Account'} />
)

export const Detail = ({ term, children }: { term: string; children: ReactNode }) => (
  <div className="min-w-0"><dt className="text-xs text-ink-2">{term}</dt><dd className="mt-0.5 break-words">{children || <span className="text-ink-2">Not set</span>}</dd></div>
)
