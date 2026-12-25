import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { Button, Field, Input } from '@/components/ui'
import { useAction, useMe } from '@/hooks'
import { api } from '@/services/api'
import type { Me } from '@/types'

const DEMO = { email: 'admin@northwind.example.com', password: 'GtmFlow-demo-2026' }

export default function Login() {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const { data: me } = useMe()
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/'
  const client = useQueryClient()
  const submit = useAction((v: Record<string, string>) => api.post<Me>(`/auth/${v.workspace_name ? 'register' : 'login'}`, v), {
    refresh: [], onDone: (data) => { client.clear(); client.setQueryData(['/auth/me'], data); navigate(from, { replace: true }) },
  })
  if (me) return <Navigate to={from} replace />
  const registering = mode === 'register'
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <main className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5"><img src="/favicon.svg" alt="" className="size-8" /><span className="text-base font-semibold">GTMFlow AI</span></div>
          <h1 className="text-xl font-semibold">{registering ? 'Create your workspace' : 'Sign in'}</h1>
          <p className="mt-1 mb-6 text-ink-2">{registering ? 'You become its administrator.' : 'Or open the sample workspace to look around.'}</p>
          <form key={mode} className="grid gap-4" onSubmit={(e) => { e.preventDefault(); submit.mutate(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>) }}>
            {registering && <><Field label="Full name" required>{(id) => <Input id={id} name="full_name" required maxLength={160} autoComplete="name" />}</Field>
              <Field label="Workspace name" required>{(id) => <Input id={id} name="workspace_name" required maxLength={160} autoComplete="organization" />}</Field></>}
            <Field label="Email" required>{(id) => <Input id={id} name="email" type="email" required autoComplete="email" />}</Field>
            <Field label="Password" required hint={registering ? 'At least 10 characters' : undefined}>{(id) => <Input id={id} name="password" type="password" required minLength={registering ? 10 : 1} maxLength={128} autoComplete={registering ? 'new-password' : 'current-password'} />}</Field>
            <Button type="submit" busy={submit.isPending}>{registering ? 'Create workspace' : 'Sign in'}</Button>
          </form>
          {!registering && <Button variant="outline" className="mt-3 w-full" disabled={submit.isPending} onClick={() => submit.mutate(DEMO)}>Explore the demo workspace</Button>}
          <p className="mt-6 text-center text-ink-2">{registering ? 'Already have an account?' : 'New here?'} <button type="button" className="font-medium text-brand-ink hover:underline" onClick={() => setMode(registering ? 'login' : 'register')}>{registering ? 'Sign in' : 'Create a workspace'}</button></p>
        </div>
      </main>
      <aside className="hidden flex-col justify-center gap-8 bg-navy p-14 text-slate-300 lg:flex">
        <h2 className="max-w-md text-2xl leading-snug font-semibold text-white">Clean lead data, sourced research and a clear next step for every rep</h2>
        <dl className="grid max-w-md gap-5">
          {[['Import once', 'Records are checked, standardised and matched, so repeated imports do not create duplicates.'], ['Score with reasons', 'Seven fixed factors explain every lead score and show what is missing.'], ['Approve before it leaves', 'AI drafts and CRM updates wait for a person. No email is ever sent automatically.']].map(([t, d]) => <div key={t}><dt className="font-medium text-white">{t}</dt><dd className="mt-1 text-slate-400">{d}</dd></div>)}
        </dl>
      </aside>
    </div>
  )
}
