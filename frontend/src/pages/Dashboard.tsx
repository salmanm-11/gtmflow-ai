import { ArrowRight, Lightbulb } from 'lucide-react'
import { Link } from 'react-router'
import { ChartCard } from '@/components/charts'
import { Empty, Loaded, PageHeader, Sample, Score, Status } from '@/components/common'
import { useDateRange } from '@/components/DateRange'
import { ActivityList } from '@/components/records'
import { Badge, Card, CardHeader } from '@/components/ui'
import { useApi } from '@/hooks'
import type { Activity, Dashboard as Data, Page } from '@/types'
import { ago, label, money, number } from '@/utils'

function Stat({ name, value, note, to }: { name: string; value: string; note?: string; to: string }) {
  return (
    <Link to={to} className="group bg-surface p-4 transition-colors -outline-offset-2 hover:bg-muted/50">
      <p className="flex items-center justify-between text-xs text-ink-2">{name}<ArrowRight className="size-3.5 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden /></p>
      <p className="mt-1 text-xl font-semibold tracking-tight tabular-nums">{value}</p>
      {note && <p className="mt-0.5 truncate text-xs text-ink-2">{note}</p>}
    </Link>
  )
}

export default function Dashboard() {
  const { params, control } = useDateRange()
  const query = useApi<Data>('/dashboard', params, { poll: 60_000 })
  const activity = useApi<Page<Activity>>('/activities', { page_size: 8 })
  return (
    <>
      <PageHeader title={<span className="flex items-center gap-2">Dashboard {query.data?.contains_synthetic_data && <Sample />}</span>} description="Lead, pipeline and automation results for the selected period.">{control}</PageHeader>
      <Loaded query={query}>{(d) => {
        const t = d.totals, runs = t.workflows_succeeded + t.workflows_failed, main = d.pipeline[0], usd = (n: number) => money(n, d.currency, true)
        return (
          <div className="grid gap-4">
            <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-line shadow-xs md:grid-cols-4">
              <Stat name="Leads" value={number(t.total_leads)} note="Created in this period" to="/leads" />
              <Stat name="Qualified leads" value={number(t.qualified_leads)} note={t.total_leads ? `${Math.round((100 * t.qualified_leads) / t.total_leads)}% of leads` : undefined} to="/leads?status=qualified" />
              <Stat name="Conversion rate" value={`${t.conversion_rate}%`} note={`${number(t.converted_leads)} converted`} to="/analytics" />
              <Stat name="Open pipeline" value={main ? money(main.value, main.currency, true) : money(0)} note={main ? `${money(main.weighted, main.currency, true)} weighted${d.pipeline.length > 1 ? `, plus ${d.pipeline.length - 1} other currencies` : ''}` : 'No open deals'} to="/pipeline" />
              <Stat name="Accounts" value={number(t.total_accounts)} note="All time" to="/accounts" />
              <Stat name="High-priority accounts" value={number(t.high_priority_accounts)} note="With a lead scoring 80 or more" to="/leads?classification=Hot" />
              <Stat name="AI research reports" value={number(t.research_reports)} note="In this period" to="/research" />
              <Stat name="Duplicates prevented" value={number(t.duplicates_prevented)} note="During imports" to="/pipelines" />
              <Stat name="Active automations" value={number(t.active_automations)} to="/automations" />
              <Stat name="Successful executions" value={number(t.workflows_succeeded)} note={runs ? `${Math.round((100 * t.workflows_succeeded) / runs)}% success rate` : 'No runs yet'} to="/automations?tab=history&status=completed" />
              <Stat name="Failed executions" value={number(t.workflows_failed)} to="/automations?tab=history&status=failed" />
              <Stat name="CRM sync" value={d.crm.last_sync_at ? ago(d.crm.last_sync_at) : 'Not synced'} note={d.crm.mode === 'demo' ? 'Demo CRM' : label(d.crm.status)} to="/crm" />
            </div>
            <div className="grid gap-4 xl:grid-cols-3">
              <ChartCard className="xl:col-span-2" title="Lead generation" description="Leads created per day" data={d.lead_trend} x="date" kind="line" series={[{ key: 'leads', name: 'Leads' }, { key: 'qualified', name: 'Qualified' }]} />
              <ChartCard title="Sales conversion funnel" description="Leads that reached each stage" data={d.funnel} x="name" kind="rows" series={[{ key: 'value', name: 'Leads' }]} />
              <ChartCard className="xl:col-span-2" title="Pipeline value over time" description={`Open deals in ${d.currency}`} data={d.pipeline_trend} x="date" kind="area" format={usd} series={[{ key: 'value', name: 'Total value' }, { key: 'weighted', name: 'Weighted value' }]} />
              <ChartCard title="Lead sources" data={d.sources.slice(0, 8)} x="name" kind="rows" xFormat={label} series={[{ key: 'value', name: 'Leads' }]} />
              <ChartCard title="Lead score distribution" data={d.score_distribution.map((s) => ({ ...s, range: s.bucket === 90 ? '90-100' : `${s.bucket}-${s.bucket + 9}` }))} x="range" kind="bar" series={[{ key: 'value', name: 'Leads' }]} />
              <ChartCard title="Automation executions" data={d.automation_trend} x="date" kind="stacked" series={[{ key: 'completed', name: 'Completed', color: 'var(--chart-2)' }, { key: 'failed', name: 'Failed', color: 'var(--chart-3)' }]} />
              <ChartCard title="CRM synchronization" description={d.crm.mode === 'demo' ? 'Simulated records' : 'HubSpot records'} data={d.crm_trend} x="date" kind="stacked" series={[{ key: 'synced', name: 'Synced', color: 'var(--chart-2)' }, { key: 'failed', name: 'Failed', color: 'var(--chart-3)' }]} />
            </div>
            <div className="grid gap-4 xl:grid-cols-3">
              <Card>
                <CardHeader title="Recommended next steps" description="Best open lead per account, from scoring rules" />
                {d.recommendations.length ? <ul className="divide-y px-4 pb-2">{d.recommendations.map((r) => (
                  <li key={r.id} className="py-2.5"><div className="flex items-center justify-between gap-2"><Link className="truncate font-medium hover:underline" to={`/leads/${r.lead_id}`}>{r.lead_name}, {r.name}</Link><Score value={r.score} /></div>
                    <p className="mt-1 flex gap-1.5 text-xs text-ink-2"><Lightbulb className="size-3.5 shrink-0" aria-hidden />{r.recommendation}</p>{r.signal_type && <Badge className="mt-1.5" tone="brand">{label(r.signal_type)}</Badge>}</li>
                ))}</ul> : <Empty title="No recommendations yet" text="Leads scoring 60 or more will appear here." />}
              </Card>
              <Card>
                <CardHeader title="Top accounts" description="By pipeline value" />
                {d.top_accounts.length ? <ul className="divide-y px-4 pb-2">{d.top_accounts.map((a) => (
                  <li key={a.id} className="flex items-center gap-3 py-2.5"><div className="min-w-0 flex-1"><Link className="block truncate font-medium hover:underline" to={`/accounts/${a.id}`}>{a.name}</Link><p className="truncate text-xs text-ink-2">{a.industry ?? 'Industry unknown'}, {a.leads} leads, {a.signals} signals</p></div>
                    <span className="font-medium tabular-nums">{money(a.pipeline_value, a.currency, true)}</span></li>
                ))}</ul> : <Empty title="No accounts yet" />}
              </Card>
              <Card><CardHeader title="Recent activity" /><Loaded query={activity} rows={3}>{(a) => <ActivityList items={a.items} />}</Loaded></Card>
            </div>
            <p className="flex items-center gap-2 text-xs text-ink-2">Dates use UTC. Status of the CRM connection: <Status value={d.crm.status} /></p>
          </div>
        )
      }}</Loaded>
    </>
  )
}
