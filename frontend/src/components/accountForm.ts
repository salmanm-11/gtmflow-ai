import type { FormField } from './RecordForm'
import type { Member } from '@/types'
import { COUNTRIES, INDUSTRIES, REVENUES, SIZES } from '@/utils/options'

export const accountFields = (members: Member[]): FormField[] => [
  { name: 'name', label: 'Company name', required: true, maxLength: 160 }, { name: 'domain', label: 'Website domain', placeholder: 'example.com', maxLength: 253, hint: 'Used to match duplicates' },
  { name: 'industry', label: 'Industry', suggestions: INDUSTRIES, maxLength: 80 }, { name: 'company_size', label: 'Company size', options: SIZES, raw: true },
  { name: 'annual_revenue_range', label: 'Annual revenue', options: REVENUES, raw: true }, { name: 'country', label: 'Country', suggestions: COUNTRIES, maxLength: 80 },
  { name: 'owner_id', label: 'Owner', options: members.map((m) => ({ value: m.user.id, label: m.user.full_name })) }, { name: 'notes', label: 'Notes', type: 'textarea' },
]
export const contactFields: FormField[] = [
  { name: 'first_name', label: 'First name', required: true, maxLength: 100 }, { name: 'last_name', label: 'Last name', maxLength: 100 },
  { name: 'email', label: 'Email', type: 'email', required: true }, { name: 'phone', label: 'Phone', type: 'tel', maxLength: 40, hint: 'Include the country code' }, { name: 'job_title', label: 'Job title', maxLength: 160, wide: true },
]
export const dealFields = (members: Member[], stages: string[], currencies: string[]): FormField[] => [
  { name: 'name', label: 'Opportunity name', required: true, maxLength: 160, wide: true }, { name: 'amount', label: 'Deal value', type: 'number', min: 0, step: '0.01', required: true }, { name: 'currency', label: 'Currency', options: currencies, raw: true, required: true },
  { name: 'stage', label: 'Stage', options: stages, required: true }, { name: 'probability', label: 'Probability (%)', type: 'number', min: 0, max: 100, hint: 'Uses the stage default if empty' },
  { name: 'expected_close_date', label: 'Expected close date', type: 'date' }, { name: 'owner_id', label: 'Owner', options: members.map((m) => ({ value: m.user.id, label: m.user.full_name })) },
  { name: 'next_action', label: 'Next action', maxLength: 300, wide: true },
]
