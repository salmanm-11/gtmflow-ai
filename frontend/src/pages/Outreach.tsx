import { Sparkles } from 'lucide-react'
import { useState } from 'react'
import { Empty, FilterSelect, Loaded, PageHeader, Pager } from '@/components/common'
import { OutreachForm } from '@/components/OutreachForm'
import { DraftCard } from '@/components/records'
import { Button, Card } from '@/components/ui'
import { useApi, useFilters } from '@/hooks'
import type { Draft, Page } from '@/types'
import { DRAFT_TYPES } from '@/utils/options'

export default function Outreach() {
  const { get, set, page } = useFilters()
  const [open, setOpen] = useState(false)
  const query = useApi<Page<Draft>>('/outreach', { status: get('status'), draft_type: get('type'), page, page_size: 12 })
  return (
    <>
      <PageHeader title="Outreach" description="Drafts for a person to edit and approve. The platform never sends them."><Button onClick={() => setOpen(true)}><Sparkles />Generate outreach</Button></PageHeader>
      <div className="mb-4 flex flex-wrap gap-2"><FilterSelect name="Status" value={get('status')} options={['draft', 'approved', 'rejected']} onChange={(status) => set({ status })} /><FilterSelect name="Type" value={get('type')} options={DRAFT_TYPES} onChange={(type) => set({ type })} /></div>
      <Loaded query={query}>{(d) => d.items.length ? <><div className="grid gap-4 lg:grid-cols-2">{d.items.map((x) => <DraftCard key={x.id} draft={x} showLead />)}</div><Card className="mt-4"><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></Card></> : <Card><Empty title="No drafts found" text="Generate a draft for any lead."><Button onClick={() => setOpen(true)}>Generate outreach</Button></Empty></Card>}</Loaded>
      {open && <OutreachForm onClose={() => setOpen(false)} onDone={() => set({ status: null, type: null, page: null })} />}
    </>
  )
}
