/* Open Company Facts data-display primitives. */
import { Copy, FileText, Info, TriangleAlert } from 'lucide-react'
import type * as React from 'react'
import { toast } from 'sonner'

import { fixed } from '#/lib/format'
import { useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'

type PillKind = 'listed' | 'delisted' | 'suspended' | 'merged' | 'processing' | 'failed'
const DOT: Record<PillKind, string> = {
  listed: 'bg-success',
  delisted: 'bg-subtle',
  suspended: 'bg-warning',
  merged: 'bg-info',
  processing: 'bg-info',
  failed: 'bg-danger',
}

/** Status with a text label; colour is never the only signal. */
export function StatusPill({ kind, children }: { kind: PillKind; children: React.ReactNode }) {
  return (
    <span className="inline-flex h-6 items-center gap-1.5 rounded-full border px-2 text-xs">
      <span className={cn('size-1.5 rounded-full', DOT[kind])} aria-hidden="true" />
      {children}
    </span>
  )
}

/** Scheme + value, copies on click (ISIN, LEI, CIK, ticker·MIC). */
export function IdentifierChip({ scheme, value }: { scheme: string; value: string }) {
  const t = useT()
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      toast.success(t(`${scheme} copied`, `${scheme} kopiert`))
    } catch {
      toast.error(t('Clipboard blocked. Select the value and copy it manually.', 'Zwischenablage gesperrt. Bitte den Wert markieren und von Hand kopieren.'))
    }
  }
  return (
    <button
      type="button"
      onClick={copy}
      className="group inline-flex min-h-6 items-center gap-1.5 rounded-sm px-1 hover:bg-muted"
      title={t(`Copy ${scheme}`, `${scheme} kopieren`)}
    >
      <span className="text-xs text-subtle">{scheme}</span>{' '}
      <span className="font-mono text-sm" translate="no">{value}</span>
      <Copy className="size-3 self-center text-subtle opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden="true" />
    </button>
  )
}

/** One figure of a row of tiles. `size` is chosen per card, the same for every tile in it, so the figures of one row
 *  line up: "md" for cards whose values can be long (ISO dates, ranges, host names), else the default "lg". Values
 *  wrap instead of hiding text behind a title tooltip. */
export function StatTile({ label, value, sub, mono = true, size = 'lg' }: { label: string; value: string; sub?: string; mono?: boolean; size?: 'md' | 'lg' }) {
  return (
    <div className="min-w-0 p-4 sm:p-5">
      <div className="caps">{label}</div>
      <div className={cn('mt-2 break-words', size === 'md' ? 'text-base sm:text-lg' : 'text-lg sm:text-xl', mono && 'font-mono')}>{value}</div>
      {sub && <div className="mt-1 text-sm break-words text-muted-foreground">{sub}</div>}
    </div>
  )
}

export function KeyValueList({ rows }: { rows: { label: string; value: React.ReactNode; link?: boolean }[] }) {
  return (
    <dl className="divide-y">
      {rows.map((r) => (
        <div key={r.label} className="flex items-baseline justify-between gap-4 py-2.5">
          <dt className="text-sm text-muted-foreground">{r.label}</dt>
          <dd className={cn('min-w-0 text-right font-mono text-sm', r.link && 'text-link')}>{r.value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Toggle chip with a count (filing categories). */
export function FilterChip({ label, count, pressed, onPressedChange }: { label: string; count: string; pressed?: boolean; onPressedChange?: (v: boolean) => void }) {
  return (
    <button
      type="button"
      aria-pressed={!!pressed}
      onClick={() => onPressedChange?.(!pressed)}
      className={cn(
        'inline-flex h-8 items-center gap-2 rounded-full border px-3 text-sm whitespace-nowrap transition-colors',
        pressed ? 'border-brand bg-brand-soft text-brand' : 'bg-background hover:border-border-strong',
      )}
    >
      <span>{label}</span>
      <span className={cn('font-mono text-xs', pressed ? 'text-brand' : 'text-muted-foreground')}>{count}</span>
    </button>
  )
}

/** Inline source reference used in search results, AI answers and table popovers. */
export function CitationChip({ n, label, page, href = '#' }: { n: number; label: string; page: number; href?: string }) {
  const t = useT()
  return (
    <a
      href={href}
      className="inline-flex min-h-6 items-center gap-1 rounded-sm border px-1.5 py-0.5 font-mono text-xs hover:border-brand hover:text-brand"
    >
      {/* visible text stays part of the accessible name (WCAG 2.5.3); the prefix is for screen readers */}
      <span className="sr-only">{t('Source ', 'Quelle ')}</span>[{n}] {label} · {t('p.', 'S.')} {page}
    </a>
  )
}

export function QCFlag({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-start gap-1 rounded-sm bg-warning-soft px-2 py-1 text-xs text-warning">
      <TriangleAlert className="mt-px size-3 shrink-0" aria-hidden="true" />
      <span>{children}</span>
    </span>
  )
}

export function Definition({ term, children }: { term: string; children: React.ReactNode }) {
  const t = useT()
  return (
    <span className="inline-flex items-center gap-1">
      {term}
      <Tooltip>
        <TooltipTrigger asChild>
          <button type="button" className="text-subtle hover:text-foreground" aria-label={t(`What is ${term}?`, `Was bedeutet ${term}?`)}>
            <Info className="size-3.5" aria-hidden="true" />
          </button>
        </TooltipTrigger>
        <TooltipContent className="max-w-xs">{children}</TooltipContent>
      </Tooltip>
    </span>
  )
}

/**
 * Empty or neutral result. `page` (default) for a page or a whole panel with nothing in it; `compact` for a
 * positive or neutral result inside a card ("No red flags"), so it does not outweigh the cards with data around it.
 */
export function EmptyState({ icon, title, body, action, size = 'page' }: { icon: React.ReactNode; title: string; body: string; action?: React.ReactNode; size?: 'page' | 'compact' }) {
  if (size === 'compact') {
    return (
      <div className="flex items-start gap-3 px-4 py-4">
        <span className="mt-0.5 shrink-0 text-muted-foreground [&_svg]:size-4">{icon}</span>
        <div className="min-w-0">
          <p className="text-sm font-medium">{title}</p>
          <p className="mt-0.5 text-sm text-muted-foreground">{body}</p>
          {action && <div className="mt-3">{action}</div>}
        </div>
      </div>
    )
  }
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <span className="grid size-12 place-items-center rounded-full bg-muted text-muted-foreground">{icon}</span>
      <p className="mt-4 text-base font-medium text-balance">{title}</p>
      <p className="mt-1 max-w-md text-sm text-muted-foreground">{body}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

/**
 * The one page title for list and tool pages: h1 on the headline scale, a lede capped at 70ch, actions on the right.
 * `source` is the small label above the title. Pass it only when it carries information the navigation and the
 * breadcrumb do not (a data source such as "SEC Form N-PORT"); never the section name ("Explore", "Analyse").
 */
export function PageHeader({ title, lede, source, actions, className }: { title: React.ReactNode; lede?: React.ReactNode; source?: React.ReactNode; actions?: React.ReactNode; className?: string }) {
  return (
    <header className={cn('flex flex-wrap items-end justify-between gap-x-6 gap-y-4', className)}>
      <div className="min-w-0 max-w-[70ch]">
        {source && <p className="caps">{source}</p>}
        <h1 className={cn('font-display text-headline text-balance', source && 'mt-2')}>{title}</h1>
        {lede && <p className="mt-3 text-base text-pretty text-muted-foreground">{lede}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

export function formatBytes(n?: number | null): string | null {
  if (!n || n <= 0) return null
  const units = ['B', 'KB', 'MB', 'GB']
  let v = n
  let i = 0
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++ }
  return `${fixed(v, v >= 10 || i === 0 ? 0 : 1)} ${units[i]}`
}

/** File format of the original document (+ size when we hold it). Text label, never colour only. */
export function FileBadge({ format, size }: { format?: string | null; size?: number | null }) {
  const t = useT()
  if (!format) return null
  const bytes = formatBytes(size)
  return (
    <span className="inline-flex h-5 shrink-0 items-center gap-1 rounded-sm border px-1.5 font-mono text-xs text-muted-foreground" title={t(`Original file: ${format}${bytes ? `, ${bytes}` : ''}`, `Originaldatei: ${format}${bytes ? `, ${bytes}` : ''}`)}>
      <FileText className="size-3" aria-hidden="true" />
      <span className="sr-only">{t('File format ', 'Dateiformat ')}</span>{format}{bytes ? <span className="text-subtle"> · {bytes}</span> : null}
    </span>
  )
}
