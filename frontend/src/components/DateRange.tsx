import { useFilters } from '@/hooks'
import type { Params } from '@/services/api'
import { Input, Select } from './ui'

const RANGES = [['1', 'Today'], ['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days'], ['custom', 'Custom range']]
const iso = (daysAgo: number) => new Date(Date.now() - daysAgo * 86_400_000).toISOString().slice(0, 10)

export function useDateRange() {
  const { get, set } = useFilters()
  const range = get('range') || '30'
  const start = get('start'), end = get('end')
  const params: Params = range === 'custom' && start && end && start <= end ? { start, end } : { days: range === 'custom' ? 30 : range }
  const control = (
    <div className="flex flex-wrap items-center gap-2">
      {range === 'custom' && <>
        <Input type="date" aria-label="Start date" className="w-auto" value={start} max={end || iso(0)} onChange={(e) => set({ start: e.target.value })} />
        <span className="text-ink-2">to</span>
        <Input type="date" aria-label="End date" className="w-auto" value={end} min={start} max={iso(0)} onChange={(e) => set({ end: e.target.value })} />
      </>}
      <Select aria-label="Date range" className="w-auto" value={range} onChange={(e) => set(e.target.value === 'custom' ? { range: 'custom', start: iso(29), end: iso(0) } : { range: e.target.value, start: null, end: null })}>
        {RANGES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </Select>
    </div>
  )
  return { params, control }
}
