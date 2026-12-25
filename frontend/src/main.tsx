import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Component, lazy, StrictMode, useEffect, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router'
import { Toaster } from 'sonner'
import { Empty } from '@/components/common'
import { Button } from '@/components/ui'
import { useMe } from '@/hooks'
import AppLayout from '@/layouts/AppLayout'
import Login from '@/pages/Login'
import { ApiError, sessionEnded } from '@/services/api'
import './index.css'

const page = {
  Dashboard: lazy(() => import('@/pages/Dashboard')), Leads: lazy(() => import('@/pages/Leads')), LeadDetail: lazy(() => import('@/pages/LeadDetail')),
  Accounts: lazy(() => import('@/pages/Accounts')), AccountDetail: lazy(() => import('@/pages/AccountDetail')), Contacts: lazy(() => import('@/pages/Contacts')),
  Research: lazy(() => import('@/pages/Research')), Scoring: lazy(() => import('@/pages/Scoring')), Pipeline: lazy(() => import('@/pages/Pipeline')),
  Outreach: lazy(() => import('@/pages/Outreach')), Pipelines: lazy(() => import('@/pages/DataPipelines')), Automations: lazy(() => import('@/pages/Automations')),
  Crm: lazy(() => import('@/pages/Crm')), Analytics: lazy(() => import('@/pages/Analytics')), Monitoring: lazy(() => import('@/pages/Monitoring')), Settings: lazy(() => import('@/pages/Settings')),
}

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 10_000, retry: (count, error) => count < 2 && (!(error instanceof ApiError) || error.status === 0 || error.status >= 500) } },
})

class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError = () => ({ failed: true })
  render() {
    if (!this.state.failed) return this.props.children
    return <div className="grid min-h-dvh place-items-center"><Empty title="This page stopped working" text="Reload the page to continue."><Button onClick={() => location.reload()}>Reload page</Button></Empty></div>
  }
}

function Protected() {
  const { data, isPending, error, refetch } = useMe()
  const location = useLocation()
  const navigate = useNavigate()
  useEffect(() => {
    const ended = () => { client.clear(); navigate('/login') }
    sessionEnded.addEventListener('ended', ended)
    return () => sessionEnded.removeEventListener('ended', ended)
  }, [navigate])
  if (isPending) return <div className="grid min-h-dvh place-items-center text-ink-2" role="status">Loading...</div>
  if (data) return <AppLayout />
  if (error instanceof ApiError && error.status === 401) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return <div className="grid min-h-dvh place-items-center"><Empty title="The server is not responding" text={error?.message}><Button onClick={() => refetch()}>Try again</Button></Empty></div>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Boundary>
      <QueryClientProvider client={client}>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route element={<Protected />}>
              <Route index element={<page.Dashboard />} />
              <Route path="leads" element={<page.Leads />} />
              <Route path="leads/:id" element={<page.LeadDetail />} />
              <Route path="accounts" element={<page.Accounts />} />
              <Route path="accounts/:id" element={<page.AccountDetail />} />
              <Route path="contacts" element={<page.Contacts />} />
              <Route path="research" element={<page.Research />} />
              <Route path="scoring" element={<page.Scoring />} />
              <Route path="pipeline" element={<page.Pipeline />} />
              <Route path="outreach" element={<page.Outreach />} />
              <Route path="pipelines" element={<page.Pipelines />} />
              <Route path="automations" element={<page.Automations />} />
              <Route path="crm" element={<page.Crm />} />
              <Route path="analytics" element={<page.Analytics />} />
              <Route path="monitoring" element={<page.Monitoring />} />
              <Route path="settings" element={<page.Settings />} />
              <Route path="*" element={<Empty title="Page not found" text="The address may be wrong, or the page was moved." />} />
            </Route>
          </Routes>
        </BrowserRouter>
        <Toaster position="bottom-right" richColors closeButton />
      </QueryClientProvider>
    </Boundary>
  </StrictMode>,
)
