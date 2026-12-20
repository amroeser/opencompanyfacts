import { Download, Eye, TriangleAlert } from 'lucide-react'

import { useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { Button } from '#/components/ui/button'
import { Checkbox } from '#/components/ui/checkbox'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'
import { Definition, FileBadge, StatusPill } from './data'

export type FilingRowState = 'default' | 'processing' | 'flagged' | 'withdrawn'

export interface FilingRowProps {
  id: string
  title: string
  typeName: string
  typeDefinition?: string
  period?: string | null
  date: string
  language?: string
  state?: FilingRowState
  selectable?: boolean
  selected?: boolean
  onSelectedChange?: (v: boolean) => void
  href?: string
  downloadHref?: string
  fileFormat?: string | null
  fileSize?: number | null
}

/** One filing in a list. The title is the link; the row itself is not clickable (a11y). */
/** A title that is only a form code ("25-NSE", "8-K") reads as its type name, with the code kept in brackets. */
const readableTitle = (title: string, typeName: string) =>
  /^[A-Z0-9][A-Z0-9/.-]{0,15}$/.test(title.trim()) && typeName && typeName !== 'Unclassified' && !typeName.includes(title.trim())
    ? `${typeName} (${title.trim()})`
    : title

export function FilingRow({
  title: rawTitle, typeName, typeDefinition, period, date, language = 'EN', state = 'default',
  selectable, selected, onSelectedChange, href = '#', downloadHref = '#', fileFormat, fileSize,
}: FilingRowProps) {
  const t = useT()
  const title = readableTitle(rawTitle, typeName)
  const processing = state === 'processing'
  // A period given as a bare date (period end) reads like a second release date next to `date`: show only labels like FY2025.
  const periodLabel = period && !/^\d{4}-\d{2}-\d{2}/.test(period) ? period : null
  return (
    <li className={cn('grid items-start gap-4 px-4 py-3', selectable ? 'grid-cols-[auto_1fr_auto]' : 'grid-cols-[1fr_auto]', selected ? 'bg-brand-soft' : 'hover:bg-muted/60')}>
      {selectable && (
        <Checkbox className="mt-1" checked={selected} onCheckedChange={(v) => onSelectedChange?.(v === true)} aria-label={t(`Select ${title}`, `${title} auswählen`)} />
      )}
      <div className="min-w-0">
        <a href={href} className={cn('font-medium hover:text-link', state === 'withdrawn' && 'text-muted-foreground line-through')}>
          {title}
        </a>
        {/* one 24px line for type, period and file badge, whichever of them a filing has */}
        <div className="mt-0.5 flex min-h-6 flex-wrap items-center gap-2 text-sm text-muted-foreground">
          {typeDefinition ? <Definition term={typeName}>{typeDefinition}</Definition> : <span>{typeName}</span>}
          {periodLabel && <span className="inline-flex h-5 items-center rounded-sm bg-muted px-1.5 font-mono text-xs">{periodLabel}</span>}
          <FileBadge format={fileFormat} size={fileSize} />
          {processing && <StatusPill kind="processing">{t('Text extraction running', 'Textauslesung läuft')}</StatusPill>}
          {state === 'flagged' && (
            <span className="inline-flex items-center gap-1 rounded-sm bg-warning-soft px-1.5 text-xs text-warning">
              <TriangleAlert className="size-3" aria-hidden="true" /> {t('Values flagged', 'Werte markiert')}
            </span>
          )}
          {state === 'withdrawn' && <span className="text-xs">{t('Withdrawn by issuer', 'Vom Emittenten zurückgezogen')}</span>}
        </div>
      </div>
      <div className="flex items-center gap-1 sm:gap-3">
        <span className="hidden font-mono text-sm whitespace-nowrap text-muted-foreground tabular-nums sm:inline">{date}</span>
        <span className="hidden text-xs text-muted-foreground md:inline">{language}</span>
        <Tooltip>
          <TooltipTrigger asChild>
            <span>
              <Button variant="ghost" size="icon" asChild={!processing} disabled={processing} aria-label={t(`Read ${title}`, `${title} lesen`)}>
                {processing ? <Eye aria-hidden="true" /> : <a href={href}><Eye aria-hidden="true" /></a>}
              </Button>
            </span>
          </TooltipTrigger>
          <TooltipContent>{processing ? t('Text not ready yet', 'Text noch nicht bereit') : t('Read', 'Lesen')}</TooltipContent>
        </Tooltip>
        <Button variant="ghost" size="icon" asChild aria-label={t(`Download original of ${title}`, `Original von ${title} herunterladen`)}>
          <a href={downloadHref}><Download aria-hidden="true" /></a>
        </Button>
      </div>
    </li>
  )
}
