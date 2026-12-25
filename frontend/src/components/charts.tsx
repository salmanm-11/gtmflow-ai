import { Table2, ChartNoAxesColumn } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { compact, number, shortDay } from '@/utils'
import { Button, Card, CardHeader } from './ui'

export interface Series { key: string; name: string; color?: string }
type Row = Record<string, string | number>
const COLORS = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)']
const AXIS = { fontSize: 11, fill: 'var(--ink-2)' }

function Tip({ active, payload, label, format, title }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string | number; format: (n: number) => string; title: (v: string) => string }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border bg-surface px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-medium">{title(String(label))}</p>
      {payload.map((p) => (
        <p key={p.name} className="flex items-center gap-2 text-ink-2"><span className="size-2 rounded-sm" style={{ background: p.color }} />{p.name}<span className="ml-auto pl-3 font-medium text-ink tabular-nums">{format(p.value)}</span></p>
      ))}
    </div>
  )
}

/** A chart card that can always be read as a table too. */
export function ChartCard({ title, description, data, series, x, kind, format = number, xFormat, children, className }: {
  title: string; description?: string; data: object[]; series: Series[]; x: string; kind: 'line' | 'area' | 'bar' | 'stacked' | 'rows'
  format?: (n: number) => string; xFormat?: (v: string) => string; children?: ReactNode; className?: string
}) {
  const [table, setTable] = useState(false)
  const rows = data as Row[]
  const fx = xFormat ?? (x === 'date' ? shortDay : (v: string) => v)
  const empty = !rows.some((r) => series.some((s) => Number(r[s.key]) > 0))
  const colored = series.map((s, i) => ({ ...s, color: s.color ?? COLORS[i] }))
  const grid = <CartesianGrid vertical={kind === 'rows'} horizontal={kind !== 'rows'} stroke="var(--line)" />
  const tip = <Tooltip cursor={kind === 'line' || kind === 'area' ? { stroke: 'var(--ink-2)', strokeWidth: 1 } : { fill: 'var(--muted)', opacity: 0.6 }} content={<Tip format={format} title={fx} />} isAnimationActive={false} />
  const legend = series.length > 1 ? <Legend itemSorter={null} iconType="square" iconSize={8} wrapperStyle={{ fontSize: 12 }} formatter={(v) => <span className="text-ink-2">{v}</span>} /> : null
  const xAxis = <XAxis dataKey={x} tickFormatter={fx} tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--line)' }} minTickGap={24} />
  const yAxis = <YAxis tick={AXIS} tickLine={false} axisLine={false} width={48} tickFormatter={compact} allowDecimals={false} />
  const shared = { data: rows, margin: { top: 8, right: 12, bottom: 0, left: 0 } }
  const dots = { r: 4, strokeWidth: 2, stroke: 'var(--surface)' }

  let chart
  if (kind === 'line') chart = <LineChart {...shared}>{grid}{xAxis}{yAxis}{tip}{legend}{colored.map((s) => <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} dot={rows.length === 1 && dots} activeDot={dots} type="linear" isAnimationActive={false} />)}</LineChart>
  else if (kind === 'area') chart = <AreaChart {...shared}>{grid}{xAxis}{yAxis}{tip}{legend}{colored.map((s) => <Area key={s.key} dataKey={s.key} name={s.name} stroke={s.color} fill={s.color} fillOpacity={0.1} strokeWidth={2} dot={rows.length === 1 && dots} activeDot={dots} type="linear" isAnimationActive={false} />)}</AreaChart>
  else if (kind === 'rows') chart = (
    <BarChart {...shared} layout="vertical" margin={{ top: 4, right: 44, bottom: 0, left: 0 }}>
      <XAxis type="number" hide /><YAxis type="category" dataKey={x} tickFormatter={fx} tick={AXIS} tickLine={false} axisLine={false} width={118} interval={0} />{tip}
      {colored.map((s) => <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} maxBarSize={18} radius={[0, 4, 4, 0]} isAnimationActive={false} label={{ position: 'right', fontSize: 11, fill: 'var(--ink)', formatter: (v: unknown) => format(Number(v)) }} />)}
    </BarChart>
  )
  else chart = (
    <BarChart {...shared} barGap={2}>{grid}{xAxis}{yAxis}{tip}{legend}
      {colored.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} maxBarSize={24} stackId={kind === 'stacked' ? 'a' : undefined} stroke="var(--surface)" strokeWidth={kind === 'stacked' ? 1 : 0} radius={kind === 'stacked' && i < series.length - 1 ? 0 : [4, 4, 0, 0]} isAnimationActive={false} />)}
    </BarChart>
  )

  return (
    <Card className={className}>
      <CardHeader title={title} description={description}>
        {children}
        <Button variant="ghost" size="iconSm" aria-label={table ? `Show ${title} as a chart` : `Show ${title} as a table`} title={table ? 'Show chart' : 'Show table'} onClick={() => setTable(!table)}>{table ? <ChartNoAxesColumn /> : <Table2 />}</Button>
      </CardHeader>
      <div className="h-60 px-3 pb-3">
        {empty ? <p className="grid h-full place-items-center text-ink-2">No data in this period</p> : table ? (
          <div className="h-full overflow-auto" tabIndex={0} aria-label={`${title} data`}>
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-surface text-left text-ink-2"><tr><th className="py-1 font-medium">{x === 'date' ? 'Date' : 'Name'}</th>{series.map((s) => <th key={s.key} className="py-1 text-right font-medium">{s.name}</th>)}</tr></thead>
              <tbody>{rows.map((r) => <tr key={r[x]} className="border-t"><td className="py-1">{fx(String(r[x]))}</td>{series.map((s) => <td key={s.key} className="py-1 text-right tabular-nums">{format(Number(r[s.key]))}</td>)}</tr>)}</tbody>
            </table>
          </div>
        ) : <ResponsiveContainer width="100%" height="100%">{chart}</ResponsiveContainer>}
      </div>
    </Card>
  )
}
