import { useQueryClient } from '@tanstack/react-query'
import { Bell, Bot, Building2, Check, ChevronsUpDown, FlaskConical, LogOut, Menu as MenuIcon, Moon, Plus, Search, Sun, Upload, UserPlus, Workflow, X, Zap } from 'lucide-react'
import { Suspense, useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { Button, Field, Input, Menu, MenuItem, MenuLabel, MenuSeparator, Modal, Skeleton } from '@/components/ui'
import { useAction, useApi, useCan, useDebounced, useMe, useTheme } from '@/hooks'
import { api } from '@/services/api'
import type { Me, Message, Notice, Page, Settings, Workspace } from '@/types'
import { ago, cn, label } from '@/utils'
import { NAV } from './nav'

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { data: me } = useMe()
  const { data: settings } = useApi<Settings>('/settings')
  const client = useQueryClient()
  const navigate = useNavigate()
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const swap = useAction((id: string) => api.post<Me>(`/workspaces/${id}/switch`), {
    onDone: (next) => { client.clear(); client.setQueryData(['/auth/me'], next); navigate('/') },
  })
  const create = useAction((value: string) => api.post<Workspace>('/workspaces', { name: value }), { success: 'Workspace created', onDone: (w) => { setCreating(false); swap.mutate(w.id) } })
  const live = settings?.mode === 'live'
  const services = settings ? ([['Gemini', settings.integrations.gemini], ['HubSpot', settings.integrations.hubspot], ['Slack', settings.integrations.slack]] as const) : []
  return (
    <div className="flex h-full flex-col bg-navy text-slate-300">
      <div className="flex items-center gap-2.5 px-4 py-4">
        <img src="/favicon.svg" alt="" className="size-7" /><span className="font-semibold text-white">GTMFlow AI</span>
      </div>
      <div className="px-3">
        <Menu align="start" trigger={
          <button type="button" className="flex w-full items-center gap-2 rounded-lg bg-navy-2 px-3 py-2 text-left text-sm text-white hover:bg-slate-700/70" aria-label="Switch workspace">
            <Building2 className="size-4 shrink-0 text-slate-400" /><span className="min-w-0 flex-1 truncate">{me?.workspace.name}</span><ChevronsUpDown className="size-4 shrink-0 text-slate-400" />
          </button>}>
          <MenuLabel>Workspaces</MenuLabel>
          {me?.workspaces.map((w) => <MenuItem key={w.id} onSelect={() => w.id !== me.workspace.id && swap.mutate(w.id)}>{w.name}{w.id === me.workspace.id && <Check className="ml-auto" />}</MenuItem>)}
          {!me?.workspace.is_demo && <><MenuSeparator /><MenuItem onSelect={() => setCreating(true)}><Plus />New workspace</MenuItem></>}
        </Menu>
      </div>
      <nav className="mt-3 flex-1 space-y-0.5 overflow-y-auto px-3 pb-3" aria-label="Main">
        {NAV.map(({ to, label: text, icon: Icon }) => (
          <NavLink key={to} to={to} end={to === '/'} onClick={onNavigate}
            className={({ isActive }) => cn('flex items-center gap-2.5 rounded-lg px-3 py-1.5 text-sm transition-colors', isActive ? 'bg-indigo-600 font-medium text-white' : 'hover:bg-navy-2 hover:text-white')}>
            <Icon className="size-4 shrink-0" />{text}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-white/10 px-4 py-3 text-xs">
        <p className="mb-1.5 text-slate-400">Integrations</p>
        <ul className="space-y-1">
          {services.map(([title, s]) => (
            <li key={title} className="flex items-center gap-2"><span className={cn('size-2 rounded-full', !live ? 'bg-indigo-400' : s.configured ? 'bg-emerald-400' : 'bg-rose-400')} />{title}<span className="ml-auto text-slate-400">{!live ? 'Simulated' : s.configured ? 'Configured' : 'Missing key'}</span></li>
          ))}
        </ul>
      </div>
      <Modal open={creating} onClose={() => setCreating(false)} title="New workspace" description="Each workspace keeps its own leads, settings and members."
        footer={<Button form="new-workspace" type="submit" busy={create.isPending}>Create workspace</Button>}>
        <form id="new-workspace" onSubmit={(e) => { e.preventDefault(); create.mutate(name) }}>
          <Field label="Name" required>{(id) => <Input id={id} required maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        </form>
      </Modal>
    </div>
  )
}

function GlobalSearch() {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const navigate = useNavigate()
  const term = useDebounced(query.trim(), 200)
  const { data = [], isFetching } = useApi<{ id: string; type: string; title: string; subtitle: string; link: string }[]>(term.length >= 2 ? '/search' : null, { q: term })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); input.current?.focus() } }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  const go = (link: string) => { navigate(link); setOpen(false); setQuery(''); input.current?.blur() }
  const show = open && term.length >= 2
  return (
    <div className="relative max-w-md min-w-0 flex-1" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setOpen(false)}>
      <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-ink-2" aria-hidden />
      <Input ref={input} type="search" role="combobox" aria-expanded={show} aria-controls="global-results" aria-label="Search everything" placeholder="Search everything (Ctrl K)" className="pl-9" value={query}
        onFocus={() => setOpen(true)} onChange={(e) => { setQuery(e.target.value); setActive(0); setOpen(true) }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') { e.preventDefault(); setActive((i) => Math.min(i + 1, data.length - 1)) }
          if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)) }
          if (e.key === 'Enter' && data[active]) go(data[active].link)
          if (e.key === 'Escape') setOpen(false)
        }} />
      {show && (
        <ul id="global-results" role="listbox" className="absolute z-40 mt-1 max-h-96 w-full overflow-y-auto rounded-lg border bg-surface p-1 shadow-lg">
          {data.map((r, i) => (
            <li key={r.type + r.id} role="option" aria-selected={i === active} onMouseEnter={() => setActive(i)} onMouseDown={(e) => { e.preventDefault(); go(r.link) }} className={cn('flex cursor-pointer items-center gap-3 rounded-md px-3 py-2', i === active && 'bg-muted')}>
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{r.title}</span><span className="block truncate text-xs text-ink-2">{r.subtitle}</span></span><span className="text-xs text-ink-2">{label(r.type)}</span>
            </li>
          ))}
          {!data.length && <li className="px-3 py-2 text-ink-2">{isFetching ? 'Searching...' : 'No results'}</li>}
        </ul>
      )}
    </div>
  )
}

function Notifications() {
  const navigate = useNavigate()
  const { data } = useApi<Page<Notice> & { unread: number }>('/notifications', { page_size: 15 }, { poll: 20_000 })
  const read = useAction((id?: string) => api.post<Message>(`/notifications/read${id ? `?notification_id=${id}` : ''}`), { refresh: ['/notifications'] })
  const unread = data?.unread ?? 0
  return (
    <Menu trigger={
      <Button variant="ghost" size="icon" className="relative" aria-label={`Notifications, ${unread} unread`}><Bell />
        {unread > 0 && <span className="absolute top-1 right-0.5 rounded-full bg-rose-600 px-1 text-[10px] leading-4 font-semibold text-white">{unread > 99 ? '99+' : unread}</span>}
      </Button>}>
      <div className="w-80 max-w-[85vw]">
        <MenuLabel>Notifications</MenuLabel>
        {data?.items.map((n) => (
          <MenuItem key={n.id} className="items-start" onSelect={() => { if (!n.read_at) read.mutate(n.id); if (n.link) navigate(n.link) }}>
            <span className={cn('mt-1.5 size-2 shrink-0 rounded-full', n.read_at ? 'bg-transparent' : n.severity === 'error' ? 'bg-rose-500' : n.severity === 'warning' ? 'bg-amber-500' : 'bg-brand')} />
            <span className="min-w-0"><span className="block font-medium">{n.title}</span>{n.body && <span className="line-clamp-2 text-xs text-ink-2">{n.body}</span>}<span className="text-xs text-ink-2">{ago(n.created_at)}</span></span>
          </MenuItem>
        ))}
        {!data?.items.length && <p className="px-2.5 py-3 text-ink-2">Nothing yet</p>}
        {unread > 0 && <><MenuSeparator /><MenuItem onSelect={() => read.mutate(undefined)}><Check />Mark all as read</MenuItem></>}
      </div>
    </Menu>
  )
}

export default function AppLayout() {
  const { data: me } = useMe()
  const can = useCan()
  const { dark, toggle } = useTheme()
  const [drawer, setDrawer] = useState(false)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const client = useQueryClient()
  const logout = useAction(() => api.post('/auth/logout'), { onDone: () => { client.clear(); navigate('/login') } })
  useEffect(() => { document.title = `${NAV.find((n) => (n.to === '/' ? pathname === '/' : pathname === n.to || pathname.startsWith(`${n.to}/`)))?.label ?? 'Page'} | GTMFlow AI` }, [pathname])
  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only z-50 rounded bg-surface px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">Skip to content</a>
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 lg:block"><Sidebar /></aside>
      {drawer && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu" onKeyDown={(e) => e.key === 'Escape' && setDrawer(false)}>
          <button type="button" className="absolute inset-0 bg-slate-950/60" aria-label="Close menu" onClick={() => setDrawer(false)} />
          <div className="relative h-full w-64"><Sidebar onNavigate={() => setDrawer(false)} /><Button variant="ghost" size="iconSm" className="absolute top-3 right-2 text-white hover:bg-navy-2 hover:text-white" aria-label="Close menu" autoFocus onClick={() => setDrawer(false)}><X /></Button></div>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-surface px-4">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setDrawer(true)}><MenuIcon /></Button>
          <GlobalSearch />
          <div className="ml-auto flex items-center gap-1">
            {me?.mode === 'demo'
              ? <span className="hidden items-center gap-1.5 rounded-md bg-warn-soft px-2 py-1 text-xs font-medium text-warn sm:flex" title="AI answers, CRM syncs and Slack messages are simulated"><FlaskConical className="size-3.5" />Demo Mode</span>
              : <span className="hidden items-center gap-1.5 rounded-md bg-good-soft px-2 py-1 text-xs font-medium text-good sm:flex"><Zap className="size-3.5" />Live Mode</span>}
            <Menu trigger={<Button variant="soft" size="sm" className="ml-1"><Plus /><span className="hidden md:inline">Quick actions</span></Button>}>
              <MenuItem onSelect={() => navigate('/leads?new=1')}><UserPlus />Add lead</MenuItem>
              <MenuItem onSelect={() => navigate('/leads?import=1')}><Upload />Import leads</MenuItem>
              <MenuItem onSelect={() => navigate('/research')}><Bot />Run research agent</MenuItem>
              {can('automations:write') && <MenuItem onSelect={() => navigate('/automations?new=1')}><Workflow />New automation</MenuItem>}
            </Menu>
            <Button variant="ghost" size="icon" aria-label={dark ? 'Use light mode' : 'Use dark mode'} onClick={toggle}>{dark ? <Sun /> : <Moon />}</Button>
            <Notifications />
            <Menu trigger={<button type="button" aria-label="Your account" className="ml-1 grid size-8 place-items-center rounded-full bg-brand text-xs font-semibold text-white">{me?.user.full_name.split(' ').map((p) => p[0]).slice(0, 2).join('')}</button>}>
              <div className="px-2.5 py-1.5"><p className="font-medium">{me?.user.full_name}</p><p className="text-xs text-ink-2">{label(me?.role)}</p></div>
              <MenuSeparator /><MenuItem onSelect={() => navigate('/settings')}>Profile and settings</MenuItem><MenuItem onSelect={() => logout.mutate(undefined)}><LogOut />Sign out</MenuItem>
            </Menu>
          </div>
        </header>
        <main id="main" className="mx-auto w-full max-w-7xl min-w-0 flex-1 p-4 sm:p-6"><Suspense fallback={<div className="grid gap-3"><Skeleton className="h-8 w-48" /><Skeleton className="h-64" /></div>}><Outlet /></Suspense></main>
      </div>
    </div>
  )
}
