import { Copy, Plus, Send, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { DataTable, Empty, Loaded, PageHeader, Pager } from '@/components/common'
import { copy } from '@/components/records'
import { RecordForm } from '@/components/RecordForm'
import { Badge, Button, Card, CardHeader, Confirm, Field, Input, Modal, Select, Switch, Tabs, TabPanel } from '@/components/ui'
import { useAction, useApi, useCan, useFilters, useMe, useMembers } from '@/hooks'
import { api } from '@/services/api'
import type { Member, Message, Page, Settings as Data } from '@/types'
import { dateTime, label } from '@/utils'
import { COUNTRIES, INDUSTRIES, ROLES } from '@/utils/options'

function Profile() {
  const { data: me } = useMe()
  const save = useAction((v: unknown) => api.patch('/auth/me', v), { success: 'Profile saved', refresh: ['/auth/me', '/members'] })
  const password = useAction((v: unknown) => api.post<Message>('/auth/password', v), { success: (r) => r.message, refresh: [] })
  if (!me) return null
  const zones = Intl.supportedValuesOf('timeZone')
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Your profile" description={me.user.email} /><form className="grid gap-4 px-4 pb-4" onSubmit={(e) => { e.preventDefault(); const v = Object.fromEntries(new FormData(e.currentTarget)); save.mutate({ ...v, job_title: v.job_title || null }) }}>
        <Field label="Full name" required>{(id) => <Input id={id} name="full_name" required maxLength={160} defaultValue={me.user.full_name} />}</Field><Field label="Job title">{(id) => <Input id={id} name="job_title" maxLength={300} defaultValue={me.user.job_title ?? ''} />}</Field>
        <Field label="Time zone">{(id) => <Select id={id} name="timezone" defaultValue={me.user.timezone}>{!zones.includes(me.user.timezone) && <option>{me.user.timezone}</option>}{zones.map((z) => <option key={z}>{z}</option>)}</Select>}</Field><div><Button type="submit" busy={save.isPending}>Save profile</Button></div></form></Card>
      <Card><CardHeader title="Password" description={me.workspace.is_demo ? 'Shared demo accounts keep their password' : 'Changing it signs out your other sessions'} /><form className="grid gap-4 px-4 pb-4" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; password.mutate(Object.fromEntries(new FormData(f)), { onSuccess: () => f.reset() }) }}>
        <fieldset disabled={me.workspace.is_demo} className="grid gap-4"><Field label="Current password" required>{(id) => <Input id={id} name="current_password" type="password" required autoComplete="current-password" />}</Field><Field label="New password" required hint="At least 10 characters">{(id) => <Input id={id} name="new_password" type="password" required minLength={10} maxLength={128} autoComplete="new-password" />}</Field><div><Button type="submit" busy={password.isPending}>Change password</Button></div></fieldset></form></Card>
    </div>
  )
}

function EditMember({ member, onClose }: { member: Member; onClose: () => void }) {
  const [m, setM] = useState(member)
  const save = useAction(() => api.patch(`/members/${m.id}`, { role: m.role, territories: m.territories, industries: m.industries, capacity: m.capacity, is_available: m.is_available, receives_leads: m.receives_leads }), { success: 'Member saved', refresh: ['/members', '/auth/me'], onDone: onClose })
  const checks = (name: string, options: string[], value: string[], onChange: (v: string[]) => void) => <fieldset><legend className="mb-1.5 text-xs font-medium text-ink-2">{name}</legend><div className="grid grid-cols-2 gap-1 sm:grid-cols-3">{options.map((o) => <label key={o} className="flex items-center gap-1.5"><input type="checkbox" className="accent-brand" checked={value.includes(o)} onChange={(e) => onChange(e.target.checked ? [...value, o] : value.filter((x) => x !== o))} />{o}</label>)}</div></fieldset>
  return (
    <Modal open wide onClose={onClose} title={member.user.full_name} description="These settings control access and lead routing." footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button busy={save.isPending} disabled={!(m.capacity >= 1)} onClick={() => save.mutate(undefined)}>Save member</Button></>}>
      <div className="grid gap-4"><div className="grid gap-4 sm:grid-cols-2"><Field label="Role">{(id) => <Select id={id} value={m.role} onChange={(e) => setM({ ...m, role: e.target.value })}>{ROLES.map((r) => <option key={r} value={r}>{label(r)}</option>)}</Select>}</Field><Field label="Maximum open leads">{(id) => <Input id={id} type="number" min={1} max={100000} value={m.capacity || ''} onChange={(e) => setM({ ...m, capacity: Number(e.target.value) })} />}</Field></div>
        <label className="flex items-center gap-3"><Switch checked={m.receives_leads} onCheckedChange={(receives_leads) => setM({ ...m, receives_leads })} />Receives leads from routing</label><label className="flex items-center gap-3"><Switch checked={m.is_available} onCheckedChange={(is_available) => setM({ ...m, is_available })} />Available now</label>
        {checks('Territories', COUNTRIES, m.territories, (territories) => setM({ ...m, territories }))}{checks('Industries', INDUSTRIES, m.industries, (industries) => setM({ ...m, industries }))}</div>
    </Modal>
  )
}

function Team() {
  const query = useMembers()
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<Member | null>(null)
  const [removing, setRemoving] = useState<Member | null>(null)
  const add = useAction((v: unknown) => api.post('/members', v), { success: 'Member added', refresh: ['/members'], onDone: () => setAdding(false) })
  const remove = useAction((id: string) => api.delete(`/members/${id}`), { success: 'Member removed', refresh: ['/members'], onDone: () => setRemoving(null) })
  return (
    <Card><CardHeader title="Members"><Button size="sm" onClick={() => setAdding(true)}><Plus />Add member</Button></CardHeader>
      <Loaded query={query}>{(d) => <DataTable rows={d} onOpen={setEditing} openLabel={(m) => `Edit ${m.user.full_name}`} empty={null} columns={[
        { key: 'name', header: 'Name', cell: (m) => <span><span className="block font-medium">{m.user.full_name}</span><span className="text-xs text-ink-2">{m.user.email}</span></span> }, { key: 'role', header: 'Role', cell: (m) => label(m.role) }, { key: 'territory', header: 'Territories', hide: 'md', cell: (m) => <span className="text-xs text-ink-2">{m.territories.join(', ')}</span> },
        { key: 'status', header: 'Lead routing', hide: 'sm', cell: (m) => (!m.receives_leads ? <Badge>Off</Badge> : m.is_available ? <Badge tone="good">Available</Badge> : <Badge tone="warn">Unavailable</Badge>) }, { key: 'x', header: 'Remove', align: 'right', cell: (m) => <Button size="iconSm" variant="ghost" aria-label={`Remove ${m.user.full_name}`} onClick={(e) => { e.stopPropagation(); setRemoving(m) }}><Trash2 /></Button> }]} />}</Loaded>
      {adding && <RecordForm title="Add member" description="Share the starting password with them privately." submitLabel="Add member" busy={add.isPending} onClose={() => setAdding(false)} onSubmit={(v) => add.mutate(v)} initial={{ role: 'bdr' }} fields={[{ name: 'full_name', label: 'Full name', required: true, maxLength: 160 }, { name: 'email', label: 'Email', type: 'email', required: true }, { name: 'role', label: 'Role', required: true, options: ROLES }, { name: 'password', label: 'Starting password', type: 'password', required: true, hint: 'At least 10 characters' }]} />}
      {editing && <EditMember member={editing} onClose={() => setEditing(null)} />}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} action="Remove" busy={remove.isPending} onConfirm={() => removing && remove.mutate(removing.id)} title={`Remove ${removing?.user.full_name}?`} text="They lose access immediately. Leads assigned to them stay assigned." />
    </Card>
  )
}

function Notifications({ settings }: { settings: Data }) {
  const [enabled, setEnabled] = useState(settings.notifications.slack_enabled)
  const [events, setEvents] = useState(settings.notifications.slack_events)
  const save = useAction(() => api.put<Message>('/settings/notifications', { slack_enabled: enabled, slack_events: events }), { success: (r) => r.message, refresh: ['/settings'] })
  const test = useAction(() => api.post<Message>('/settings/notifications/test'), { success: (r) => r.message, refresh: ['/notifications'] })
  const slack = settings.integrations.slack
  return (
    <Card><CardHeader title="Slack notifications" description={slack.live ? (slack.configured ? 'A Slack webhook is configured' : 'Set SLACK_WEBHOOK_URL on the server first') : 'Simulated in this workspace. No message leaves the app.'}><Button size="sm" variant="outline" busy={test.isPending} onClick={() => test.mutate(undefined)}><Send />Send test</Button></CardHeader>
      <div className="grid gap-4 px-4 pb-4"><label className="flex items-center gap-3 font-medium"><Switch checked={enabled} onCheckedChange={setEnabled} />Send notifications to Slack</label>
        <fieldset disabled={!enabled}><legend className="mb-2 text-xs font-medium text-ink-2">Events</legend><div className="grid gap-2 sm:grid-cols-2">{Object.entries(settings.notification_events).map(([k, t]) => <label key={k} className="flex items-center gap-2"><input type="checkbox" className="accent-brand" checked={events.includes(k)} onChange={(e) => setEvents(e.target.checked ? [...events, k] : events.filter((x) => x !== k))} />{t}</label>)}</div></fieldset>
        <div><Button busy={save.isPending} onClick={() => save.mutate(undefined)}>Save notifications</Button></div></div></Card>
  )
}

function Integrations({ settings }: { settings: Data }) {
  const can = useCan()
  const [show, setShow] = useState(false)
  const { data: hook } = useApi<{ url: string; workspace: string; secret: string }>(can('workspace:manage') ? '/settings/webhook' : null)
  const rows = [['Google Gemini', settings.integrations.gemini, `GEMINI_API_KEY, model ${settings.integrations.gemini.model}`], ['HubSpot', settings.integrations.hubspot, 'HUBSPOT_ACCESS_TOKEN'], ['Slack', settings.integrations.slack, 'SLACK_WEBHOOK_URL']] as const
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Card><CardHeader title="Connections" description="Keys are set on the server and never shown here" /><ul className="divide-y px-4 pb-2">{rows.map(([n, s, env]) => <li key={n} className="flex items-center gap-3 py-3"><div className="min-w-0 flex-1"><p className="font-medium">{n}</p><p className="truncate font-mono text-xs text-ink-2">{env}</p></div>{!s.live ? <Badge tone="warn">Simulated</Badge> : s.configured ? <Badge tone="good">Configured</Badge> : <Badge tone="bad">Missing key</Badge>}</li>)}</ul></Card>
      {hook && <Card><CardHeader title="Lead webhook" description="Send signed JSON leads from forms or other tools" /><dl className="grid gap-3 px-4 pb-4">{([['Address', hook.url], ['X-Workspace', hook.workspace], ['Signing secret', hook.secret]] as const).map(([k, v]) => <div key={k}><dt className="text-xs text-ink-2">{k}</dt><dd className="mt-1 flex items-center gap-2"><code className="min-w-0 flex-1 truncate rounded-md bg-muted px-2 py-1.5 text-xs">{k === 'Signing secret' && !show ? 'Hidden' : v}</code>{k === 'Signing secret' && <Button size="sm" variant="ghost" onClick={() => setShow(!show)}>{show ? 'Hide' : 'Show'}</Button>}<Button size="iconSm" variant="ghost" aria-label={`Copy ${k.toLowerCase()}`} onClick={() => copy(v)}><Copy /></Button></dd></div>)}
        <p className="text-xs leading-relaxed text-ink-2">Add X-Timestamp, X-Event-Id and X-Signature, which is the hex HMAC-SHA256 of "timestamp.body" with this secret.</p></dl></Card>}
    </div>
  )
}

function Audit() {
  const { page, set } = useFilters()
  const query = useApi<Page<{ id: string; created_at: string; action: string; entity_type: string | null; user: string }>>('/audit-logs', { page, page_size: 25 })
  return <Card><Loaded query={query}>{(d) => <><DataTable rows={d.items} empty={<Empty title="No audit entries yet" />} columns={[{ key: 'action', header: 'Action', cell: (x) => <span className="font-mono text-xs">{x.action}</span> }, { key: 'entity', header: 'Record', cell: (x) => label(x.entity_type) }, { key: 'user', header: 'User', cell: (x) => x.user }, { key: 'when', header: 'Time', align: 'right', cell: (x) => dateTime(x.created_at) }]} /><Pager page={d.page} size={d.page_size} total={d.total} onPage={(p) => set({ page: p })} /></>}</Loaded></Card>
}

export default function Settings() {
  const { get, set } = useFilters()
  const can = useCan()
  const query = useApi<Data>('/settings')
  const admin = can('workspace:manage')
  const tabs = [{ id: 'profile', label: 'Profile' }, ...(admin ? [{ id: 'team', label: 'Team' }, { id: 'notifications', label: 'Notifications' }] : []), { id: 'integrations', label: 'Integrations' }, ...(admin ? [{ id: 'audit', label: 'Audit log' }] : [])]
  const tab = tabs.some((t) => t.id === get('tab')) ? get('tab') : 'profile'
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs tabs={tabs} value={tab} onChange={(t) => set({ tab: t })}>
        <TabPanel value="profile"><Profile /></TabPanel>{admin && <TabPanel value="team"><Team /></TabPanel>}{admin && <TabPanel value="notifications"><Loaded query={query}>{(s) => <Notifications settings={s} />}</Loaded></TabPanel>}
        <TabPanel value="integrations"><Loaded query={query}>{(s) => <Integrations settings={s} />}</Loaded></TabPanel>{admin && <TabPanel value="audit"><Audit /></TabPanel>}
      </Tabs>
    </>
  )
}
