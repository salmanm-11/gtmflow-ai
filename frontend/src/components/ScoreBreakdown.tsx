import { Sparkles } from 'lucide-react'
import { useState } from 'react'
import { useAction, useApi } from '@/hooks'
import { api, ApiError } from '@/services/api'
import type { Lead, Message, ScoreDetail } from '@/types'
import { dateTime, label } from '@/utils'
import { Empty, Loaded, Provider, Status } from './common'
import { Button, Card, CardHeader } from './ui'

interface Explanation { summary: string; increased_by: string[]; held_back_by: string[]; next_action: string; provider: string; model: string }

export function ScoreBreakdown({ lead }: { lead: Lead }) {
  const query = useApi<ScoreDetail>(`/scoring/${lead.id}`)
  const [explanation, setExplanation] = useState<Explanation | null>(null)
  const explain = useAction(() => api.post<Explanation>(`/scoring/${lead.id}/explain`), { refresh: ['/research/usage'], onDone: setExplanation })
  const score = useAction(() => api.post<Message>('/scoring/calculate', { lead_ids: [lead.id] }), { success: 'Score recalculated', refresh: ['/scoring', '/leads'], onDone: () => setExplanation(null) })
  if (query.error instanceof ApiError && query.error.status === 404 && !query.data)
    return <Card><Empty title="Not scored yet"><Button busy={score.isPending} onClick={() => score.mutate(undefined)}>Calculate score</Button></Empty></Card>
  return (
    <Loaded query={query}>{({ current: c, history }) => (
      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title={<span className="flex items-center gap-2">{c.score} out of 100 <Status value={c.classification} /></span>} description={`Fixed rules, calculated ${dateTime(c.created_at)}`}>
            <Button size="sm" variant="outline" busy={score.isPending} onClick={() => score.mutate(undefined)}>Recalculate</Button><Button size="sm" variant="soft" busy={explain.isPending} onClick={() => explain.mutate(undefined)}><Sparkles />Explain with AI</Button>
          </CardHeader>
          <ul className="space-y-3 px-4 pb-4">{c.breakdown.map((f) => (
            <li key={f.key}>
              <div className="flex justify-between gap-3"><span className="font-medium">{f.label}</span><span className="tabular-nums">{f.points} of {f.max_points}</span></div>
              <div className="my-1 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-brand" style={{ width: `${f.max_points ? (100 * f.points) / f.max_points : 0}%` }} /></div>
              <p className="text-xs text-ink-2">{f.reason}</p>
            </li>
          ))}</ul>
        </Card>
        <div className="grid content-start gap-4">
          {c.recommendation && <Card className="p-4"><h2 className="text-xs text-ink-2">Recommended next action</h2><p className="mt-1 font-medium">{c.recommendation}</p></Card>}
          <Card className="p-4"><h2 className="text-xs text-ink-2">Missing information</h2><p className="mt-1">{c.missing.length ? c.missing.map(label).join(', ') : 'Nothing is missing'}</p></Card>
          {explanation && <Card className="space-y-2 p-4" aria-live="polite"><Provider provider={explanation.provider} model={explanation.model} /><p>{explanation.summary}</p>
            {explanation.increased_by.length > 0 && <p className="text-xs"><b>Raised the score:</b> {explanation.increased_by.join('; ')}</p>}{explanation.held_back_by.length > 0 && <p className="text-xs"><b>Held it back:</b> {explanation.held_back_by.join('; ')}</p>}<p className="text-xs"><b>Next:</b> {explanation.next_action}</p></Card>}
          <Card><CardHeader title="Score history" /><ul className="divide-y px-4 pb-2">{history.map((h) => <li key={h.id} className="flex items-center gap-2 py-2"><b className="w-8 tabular-nums">{h.score}</b><Status value={h.classification} /><span className="ml-auto text-right text-xs text-ink-2">{label(h.trigger)}, {dateTime(h.created_at)}</span></li>)}</ul></Card>
        </div>
      </div>
    )}</Loaded>
  )
}
