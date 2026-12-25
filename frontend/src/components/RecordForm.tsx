import { useId, type ReactNode } from 'react'
import { Button, Field, Input, Modal, Select, Textarea } from './ui'
import { label as pretty } from '@/utils'

export interface FormField {
  name: string; label: string; type?: 'text' | 'email' | 'tel' | 'number' | 'date' | 'datetime-local' | 'password' | 'textarea'; options?: (string | { value: string; label: string })[]
  required?: boolean; wide?: boolean; hint?: string; suggestions?: string[]; maxLength?: number; min?: number; max?: number; step?: string; placeholder?: string; raw?: boolean
}
export type Values = Record<string, string | null>

/** A modal form for one record. Empty optional fields are sent as null. */
export function RecordForm({ title, description, fields, initial, submitLabel, busy, onClose, onSubmit, children, open = true }: {
  title: string; description?: string; fields: FormField[]; initial?: Record<string, unknown>; submitLabel: string; busy: boolean
  onClose: () => void; onSubmit: (values: Values) => void; children?: ReactNode; open?: boolean
}) {
  const formId = useId()
  return (
    <Modal open={open} onClose={onClose} title={title} description={description} wide
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form={formId} busy={busy}>{submitLabel}</Button></>}>
      <form id={formId} className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => {
        e.preventDefault()
        const data = new FormData(e.currentTarget)
        onSubmit(Object.fromEntries(fields.map((f) => [f.name, String(data.get(f.name) ?? '').trim() || null])))
      }}>
        {children}
        {fields.map((f) => {
          const value = initial?.[f.name]
          const shared = { name: f.name, required: f.required, defaultValue: value == null ? '' : String(value) }
          return (
            <Field key={f.name} label={f.label} required={f.required} hint={f.hint} className={f.wide || f.type === 'textarea' ? 'sm:col-span-2' : undefined}>
              {(id) => f.options ? (
                <Select id={id} {...shared}>
                  {!f.required && <option value="">Not set</option>}
                  {f.options.map((o) => (typeof o === 'string' ? <option key={o} value={o}>{f.raw ? o : pretty(o)}</option> : <option key={o.value} value={o.value}>{o.label}</option>))}
                </Select>
              ) : f.type === 'textarea' ? <Textarea id={id} {...shared} maxLength={f.maxLength ?? 5000} placeholder={f.placeholder} /> : (
                <>
                  <Input id={id} {...shared} type={f.type ?? 'text'} maxLength={f.maxLength} min={f.min} max={f.max} step={f.step} placeholder={f.placeholder} list={f.suggestions ? `${id}-list` : undefined} autoComplete={f.type === 'password' ? 'new-password' : 'off'} minLength={f.type === 'password' ? 10 : undefined} />
                  {f.suggestions && <datalist id={`${id}-list`}>{f.suggestions.map((s) => <option key={s} value={s} />)}</datalist>}
                </>
              )}
            </Field>
          )
        })}
      </form>
    </Modal>
  )
}
