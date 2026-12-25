import type { FormField } from './RecordForm'
import { COUNTRIES, INDUSTRIES, REVENUES, SIZES, STATUSES } from '@/utils/options'

export const leadFields = (editing: boolean): FormField[] => [
  { name: 'first_name', label: 'First name', required: true, maxLength: 100 }, { name: 'last_name', label: 'Last name', maxLength: 100 },
  { name: 'email', label: 'Business email', type: 'email', required: true }, { name: 'phone', label: 'Phone', type: 'tel', maxLength: 40, hint: 'Include the country code' },
  { name: 'company_name', label: 'Company', required: true, maxLength: 200 }, { name: 'job_title', label: 'Job title', maxLength: 160 },
  { name: 'website', label: 'Company website', maxLength: 255, placeholder: 'example.com' }, { name: 'industry', label: 'Industry', suggestions: INDUSTRIES, maxLength: 80 },
  { name: 'company_size', label: 'Company size', options: SIZES, raw: true }, { name: 'location', label: 'Country', suggestions: COUNTRIES, maxLength: 120 },
  { name: 'annual_revenue_range', label: 'Annual revenue', options: REVENUES, raw: true },
  editing ? { name: 'status', label: 'Status', options: STATUSES, required: true }
    : { name: 'source', label: 'Source', options: ['manual', 'website', 'referral', 'linkedin', 'event', 'cold_outbound', 'content', 'partner'], required: true },
  { name: 'notes', label: 'Notes', type: 'textarea' },
]
