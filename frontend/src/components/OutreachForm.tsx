import { Sparkles } from 'lucide-react'
import { useState } from 'react'
import { useAction } from '@/hooks'
import { api } from '@/services/api'
import type { Draft, Lead } from '@/types'
import { label } from '@/utils'
import { DRAFT_TYPES, TONES } from '@/utils/options'
import { LeadPicker } from './common'
import { Button, Field, Input, Modal, Select, Textarea } from './ui'

export function OutreachForm({ lead: fixed, onClose, onDone }: { lead?: Lead; onClose: () => void; onDone?: () => void }) {
  const [lead, setLead] = useState<Lead | null>(fixed ?? null)
  const generate = useAction((body: unknown) => api.post<Draft[]>('/outreach/generate', body), {
    success: (d) => `${d.length} draft(s) created. Review them before use.`, refresh: ['/outreach', '/research/usage'], onDone: () => { onClose(); onDone?.() },
  })
  return (
    <Modal open wide onClose={onClose} title="Generate outreach" description="Drafts use only what is known about the lead. Nothing is sent."
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="outreach" disabled={!lead} busy={generate.isPending}><Sparkles />Generate drafts</Button></>}>
      <form id="outreach" className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => {
        e.preventDefault()
        const v = Object.fromEntries([...new FormData(e.currentTarget)].filter(([, x]) => String(x).trim()))
        generate.mutate({ ...v, variations: Number(v.variations), lead_id: lead!.id })
      }}>
        <Field label="Lead" required className="sm:col-span-2">{(id) => fixed ? <Input id={id} readOnly value={`${fixed.first_name} ${fixed.last_name}, ${fixed.company_name}`} /> : <LeadPicker id={id} value={lead} onChange={setLead} />}</Field>
        <Field label="Type">{(id) => <Select id={id} name="draft_type">{DRAFT_TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>}</Field>
        <Field label="Tone">{(id) => <Select id={id} name="tone">{TONES.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>}</Field>
        <Field label="Length">{(id) => <Select id={id} name="length" defaultValue="medium">{['short', 'medium', 'long'].map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select>}</Field>
        <Field label="Versions">{(id) => <Select id={id} name="variations" defaultValue="2">{[1, 2, 3].map((t) => <option key={t}>{t}</option>)}</Select>}</Field>
        <Field label="Product description" hint="Uses the product from Lead Scoring if empty" className="sm:col-span-2">{(id) => <Textarea id={id} name="product" maxLength={600} />}</Field>
        <Field label="Target audience">{(id) => <Input id={id} name="target_audience" maxLength={300} />}</Field>
        <Field label="Call to action">{(id) => <Input id={id} name="call_to_action" maxLength={300} />}</Field>
      </form>
    </Modal>
  )
}
