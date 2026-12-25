import {
  Activity, Bot, Building2, ChartColumn, Contact, Gauge, GitMerge, KanbanSquare, LayoutDashboard, Mail, RefreshCw, Settings, Users, Workflow, type LucideIcon,
} from 'lucide-react'

export const NAV: { to: string; label: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard }, { to: '/leads', label: 'Leads', icon: Users }, { to: '/accounts', label: 'Accounts', icon: Building2 },
  { to: '/contacts', label: 'Contacts', icon: Contact }, { to: '/research', label: 'AI Research Agent', icon: Bot }, { to: '/scoring', label: 'Lead Scoring', icon: Gauge },
  { to: '/pipeline', label: 'Sales Pipeline', icon: KanbanSquare }, { to: '/outreach', label: 'Outreach', icon: Mail }, { to: '/pipelines', label: 'Data Pipelines', icon: GitMerge },
  { to: '/automations', label: 'Automations', icon: Workflow }, { to: '/crm', label: 'CRM Integration', icon: RefreshCw }, { to: '/analytics', label: 'Analytics', icon: ChartColumn },
  { to: '/monitoring', label: 'Monitoring', icon: Activity }, { to: '/settings', label: 'Settings', icon: Settings },
]
