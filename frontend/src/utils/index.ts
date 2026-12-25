import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs))

const LABELS: Record<string, string> = {
  bdr: 'BDR', csv: 'CSV', json: 'JSON', rest_api: 'REST API', csv_import: 'CSV import', json_import: 'JSON import', hubspot: 'HubSpot',
  crm_note: 'CRM note', sync_crm: 'Sync to CRM', crm_change: 'CRM change', crm_record_changed: 'CRM record changed', linkedin: 'LinkedIn',
  linkedin_message: 'LinkedIn message', gt: 'is greater than', gte: 'is at least', lt: 'is less than', lte: 'is at most', eq: 'is',
  neq: 'is not', in: 'is one of', run_research: 'Run AI research', email_sent: 'Email sent', crm_sync: 'CRM sync', crm_update: 'CRM update',
}
export const label = (key: string | null | undefined) =>
  !key ? '' : (LABELS[key] ?? (key.charAt(0).toUpperCase() + key.slice(1)).replaceAll('_', ' '))

export const number = (n: number | null | undefined) => (n == null ? 'n/a' : n.toLocaleString('en-US'))
export const money = (n: number, currency = 'USD', compact = false) =>
  new Intl.NumberFormat('en-US', {
    style: 'currency', currency, maximumFractionDigits: compact ? 1 : 0, notation: compact ? 'compact' : 'standard',
  }).format(n)
export const compact = (n: number) => new Intl.NumberFormat('en-US', { notation: n >= 10000 ? 'compact' : 'standard', maximumFractionDigits: 1 }).format(n)

export const date = (value: string | null | undefined) =>
  value ? new Date(value.length === 10 ? `${value}T00:00:00` : value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : 'n/a'
export const dateTime = (value: string | null | undefined) =>
  value ? new Date(value).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'n/a'
export const shortDay = (value: string) => new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

export function ago(value: string | null | undefined) {
  if (!value) return 'Never'
  const seconds = (Date.now() - new Date(value).getTime()) / 1000
  if (Math.abs(seconds) < 60) return 'Just now'
  const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
  for (const [unit, size] of [['day', 86400], ['hour', 3600], ['minute', 60]] as const)
    if (Math.abs(seconds) >= size) return rtf.format(-Math.trunc(seconds / size), unit)
  return 'Just now'
}
export const duration = (ms: number | null | undefined) =>
  ms == null ? 'n/a' : ms < 1000 ? `${ms} ms` : ms < 60000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 60000)} min`

export const every = (minutes: number) => {
  for (const [name, size] of [['day', 1440], ['hour', 60]] as const)
    if (minutes % size === 0) return minutes === size ? `every ${name}` : `every ${minutes / size} ${name}s`
  return `every ${minutes} minutes`
}

export async function copyText(text: string) {
  await navigator.clipboard.writeText(text)
}
export function download(name: string, content: BlobPart, type = 'text/plain') {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = Object.assign(document.createElement('a'), { href: url, download: name })
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
