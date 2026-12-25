import { Link } from 'react-router'
import { ChartCard } from '@/components/charts'
import { DataTable, Empty, Loaded, PageHeader, Sample } from '@/components/common'
import { useDateRange } from '@/components/DateRange'
import { Badge, Card, CardHeader } from '@/components/ui'
import { useApi, useMe } from '@/hooks'
import type { Analytics as Data } from '@/types'
import { label } from '@/utils'
import { STAGES } from '@/utils/options'

const pct = (n: number | null) => (n == null ? 'n/a' : `${n}%`)

export default function Analytics() {
  const { params, control } = useDateRange()
  const { data: me } = useMe()
  const query = useApi<Data>('/analytics', params)
  return (
    <>
      <PageHeader title={<span className="flex items-center gap-2">Analytics {me?.workspace.is_demo && <Sample />}</span>} description="Which sources, industries and representatives produce results.">{control}</PageHeader>
      <Loaded query={query}>{(d) => <div className="grid gap-4 xl:grid-cols-2">
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-line md:grid-cols-4 xl:col-span-2">{[['Deals won', d.win_loss.won], ['Deals lost', d.win_loss.lost], ['Win rate', pct(d.win_loss.win_rate)], ['Average days to close', d.win_loss.avg_days_to_close ?? 'n/a']].map(([k, v]) => <div key={k} className="bg-surface p-4"><dt className="text-xs text-ink-2">{k}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{v}</dd></div>)}</dl>
        <ChartCard title="Average score by industry" description="Industries with the most leads" data={d.industries.slice(0, 8).map((i) => ({ ...i, avg_score: i.avg_score ?? 0 }))} x="name" kind="rows" series={[{ key: 'avg_score', name: 'Average score' }]} />
        <ChartCard title="Buying signals by type" data={d.signals.slice(0, 8)} x="name" kind="rows" xFormat={label} series={[{ key: 'value', name: 'Signals' }]} />
        <ChartCard className="xl:col-span-2" title="Opportunities by stage reached" description="Opportunities created in this period, and how many were won" data={STAGES.flatMap((s) => { const row = d.stages.find((x) => x.stage === s); return row ? [row] : [] })} x="stage" kind="bar" xFormat={label} series={[{ key: 'entered', name: 'Reached the stage' }, { key: 'won', name: 'Later won' }]} />
        <Card className="xl:col-span-2"><CardHeader title="Lead sources" /><DataTable rows={d.sources.map((s) => ({ ...s, id: s.name }))} empty={<Empty title="No leads in this period" />} columns={[
          { key: 'name', header: 'Source', cell: (s) => <Link className="font-medium hover:underline" to={`/leads?source=${s.name}`}>{label(s.name)}</Link> }, { key: 'leads', header: 'Leads', align: 'right', cell: (s) => s.leads }, { key: 'score', header: 'Average score', align: 'right', cell: (s) => s.avg_score ?? 'n/a' }, { key: 'quality', header: 'Data quality', align: 'right', hide: 'sm', cell: (s) => pct(s.avg_quality) }, { key: 'conversion', header: 'Converted', align: 'right', cell: (s) => pct(s.conversion_rate) }]} /></Card>
        <Card className="xl:col-span-2"><CardHeader title="Representatives" /><DataTable rows={d.representatives} empty={<Empty title="No representatives receive leads" />} columns={[
          { key: 'name', header: 'Name', cell: (r) => <span className="flex items-center gap-2 font-medium">{r.name}{!r.is_available && <Badge>Unavailable</Badge>}</span> }, { key: 'open', header: 'Open leads', align: 'right', cell: (r) => `${r.open_leads} of ${r.capacity}` }, { key: 'activities', header: 'Activities', align: 'right', hide: 'sm', cell: (r) => r.activities }, { key: 'converted', header: 'Leads converted', align: 'right', cell: (r) => r.converted }, { key: 'won', header: 'Deals won', align: 'right', cell: (r) => r.won }]} /></Card>
      </div>}</Loaded>
    </>
  )
}
