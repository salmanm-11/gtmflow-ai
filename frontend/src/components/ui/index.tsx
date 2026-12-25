import { cva, type VariantProps } from 'class-variance-authority'
import { LoaderCircle, X } from 'lucide-react'
import { Dialog as D, DropdownMenu as M, Label as L, Switch as S, Tabs as T } from 'radix-ui'
import { useId, type ComponentProps, type ReactNode } from 'react'
import { cn } from '@/utils'

const button = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition-colors disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-brand text-white hover:bg-brand-strong', outline: 'border bg-surface text-ink hover:bg-muted', ghost: 'text-ink-2 hover:bg-muted hover:text-ink',
        danger: 'bg-rose-700 text-white hover:bg-rose-800', soft: 'bg-brand-soft text-brand-ink hover:opacity-85',
      },
      size: { md: 'h-9 px-3.5 text-sm', sm: 'h-8 px-2.5 text-xs', icon: 'size-9', iconSm: 'size-8' },
    },
    defaultVariants: { variant: 'primary', size: 'md' },
  },
)
export function Button({ variant, size, busy, className, children, disabled, ...props }: ComponentProps<'button'> & VariantProps<typeof button> & { busy?: boolean }) {
  return (
    <button type="button" className={cn(button({ variant, size }), className)} disabled={disabled || busy} aria-busy={busy || undefined} {...props}>
      {busy && <LoaderCircle className="animate-spin" />}
      {children}
    </button>
  )
}

const control = 'w-full rounded-lg border bg-surface px-3 text-sm text-ink transition-colors placeholder:text-ink-2/70 hover:border-ink-2/40 disabled:opacity-60 aria-invalid:border-bad'
export const Input = ({ className, ...props }: ComponentProps<'input'>) => <input className={cn(control, 'h-9', className)} {...props} />
export const Textarea = ({ className, ...props }: ComponentProps<'textarea'>) => <textarea className={cn(control, 'min-h-20 py-2 leading-relaxed', className)} {...props} />
export const Select = ({ className, ...props }: ComponentProps<'select'>) => <select className={cn(control, 'h-9 pr-8', className)} {...props} />

/** Label, control and hint, connected for screen readers. */
export function Field({ label, hint, required, className, children }: { label: string; hint?: string; required?: boolean; className?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className={cn('grid content-start gap-1.5', className)}>
      <L.Root htmlFor={id} className="text-xs font-medium text-ink-2">
        {label}{required && <span className="text-bad"> *</span>}
      </L.Root>
      {children(id)}
      {hint && <p className="text-xs text-ink-2">{hint}</p>}
    </div>
  )
}

export const Card = ({ className, ...props }: ComponentProps<'section'>) => <section className={cn('min-w-0 rounded-xl border bg-surface shadow-xs', className)} {...props} />
export function CardHeader({ title, description, children }: { title: ReactNode; description?: ReactNode; children?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-2 px-4 pt-4 pb-3">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold">{title}</h2>
        {description && <p className="mt-0.5 text-xs text-ink-2">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  )
}

export type Tone = 'neutral' | 'brand' | 'good' | 'warn' | 'bad'
const tones: Record<Tone, string> = {
  neutral: 'bg-muted text-ink-2', brand: 'bg-brand-soft text-brand-ink', good: 'bg-good-soft text-good', warn: 'bg-warn-soft text-warn', bad: 'bg-bad-soft text-bad',
}
export const Badge = ({ tone = 'neutral', className, ...props }: ComponentProps<'span'> & { tone?: Tone }) => (
  <span className={cn('inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium whitespace-nowrap [&_svg]:size-3', tones[tone], className)} {...props} />
)

export const Skeleton = ({ className }: { className?: string }) => <div className={cn('animate-pulse rounded-md bg-muted', className)} aria-hidden />

export function Modal({ open, onClose, title, description, children, wide, footer }: {
  open: boolean; onClose: () => void; title: string; description?: string; children?: ReactNode; wide?: boolean; footer?: ReactNode
}) {
  return (
    <D.Root open={open} onOpenChange={(value) => !value && onClose()}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 bg-slate-950/50" />
        <D.Content
          {...(description ? {} : { 'aria-describedby': undefined })}
          onOpenAutoFocus={(e) => {
            const first = (e.currentTarget as HTMLElement).querySelector<HTMLElement>('input:not([type=hidden]):not([role=combobox]):not([readonly]), textarea, select')
            if (first) { e.preventDefault(); first.focus() }
          }}
          className={cn('fixed top-1/2 left-1/2 z-50 flex max-h-[90dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-xl border bg-surface shadow-xl', wide ? 'max-w-3xl' : 'max-w-lg')}
        >
          <div className="flex items-start justify-between gap-4 border-b px-5 py-4">
            <div>
              <D.Title className="font-semibold">{title}</D.Title>
              {description && <D.Description className="mt-1 text-sm text-ink-2">{description}</D.Description>}
            </div>
            <D.Close asChild><Button variant="ghost" size="iconSm" aria-label="Close"><X /></Button></D.Close>
          </div>
          {children && <div className="overflow-y-auto px-5 py-4">{children}</div>}
          {footer && <div className="flex flex-wrap justify-end gap-2 border-t px-5 py-3">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}

export function Confirm({ open, onClose, onConfirm, title, text, action = 'Delete', busy }: {
  open: boolean; onClose: () => void; onConfirm: () => void; title: string; text: string; action?: string; busy?: boolean
}) {
  return (
    <Modal open={open} onClose={onClose} title={title} description={text}
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button variant="danger" busy={busy} onClick={onConfirm}>{action}</Button></>} />
  )
}

export function Menu({ trigger, children, align = 'end' }: { trigger: ReactNode; children: ReactNode; align?: 'start' | 'end' }) {
  return (
    <M.Root>
      <M.Trigger asChild>{trigger}</M.Trigger>
      <M.Portal>
        <M.Content align={align} sideOffset={6} className="z-50 max-h-96 min-w-44 overflow-y-auto rounded-lg border bg-surface p-1 text-ink shadow-lg">{children}</M.Content>
      </M.Portal>
    </M.Root>
  )
}
export const MenuItem = ({ className, danger, ...props }: ComponentProps<typeof M.Item> & { danger?: boolean }) => (
  <M.Item className={cn('flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-1.5 text-sm outline-none select-none data-disabled:opacity-50 data-highlighted:bg-muted [&_svg]:size-4 [&_svg]:text-ink-2', danger && 'text-bad [&_svg]:text-bad', className)} {...props} />
)
export const MenuLabel = ({ children }: { children: ReactNode }) => <M.Label className="px-2.5 py-1.5 text-xs font-medium text-ink-2">{children}</M.Label>
export const MenuSeparator = () => <M.Separator className="my-1 h-px bg-line" />

export const Switch = ({ className, ...props }: ComponentProps<typeof S.Root>) => (
  <S.Root className={cn('inline-flex h-5 w-9 shrink-0 items-center rounded-full bg-slate-400 p-0.5 transition-colors data-[state=checked]:bg-brand disabled:opacity-50 dark:bg-slate-600', className)} {...props}>
    <S.Thumb className="block size-4 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-4" />
  </S.Root>
)

export function Tabs({ tabs, value, onChange, children }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void; children: ReactNode }) {
  return (
    <T.Root value={value} onValueChange={onChange}>
      <T.List className="mb-4 flex gap-1 overflow-x-auto border-b">
        {tabs.map((tab) => (
          <T.Trigger key={tab.id} value={tab.id} className="-mb-px border-b-2 border-transparent px-3 py-2 text-sm font-medium whitespace-nowrap text-ink-2 -outline-offset-2 hover:text-ink data-[state=active]:border-brand data-[state=active]:text-ink">
            {tab.label}
          </T.Trigger>
        ))}
      </T.List>
      {children}
    </T.Root>
  )
}
export const TabPanel = T.Content
