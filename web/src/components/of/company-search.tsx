import { Loader2, Search, X } from 'lucide-react'
import { useId, useState } from 'react'

import { useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { CompanyLogo, CompanyLogoById } from './company-logo'
import { Button } from '#/components/ui/button'
import {
  Command,
  CommandGroup,
  CommandItem,
  CommandList,
} from '#/components/ui/command'
import { Command as CommandPrimitive } from 'cmdk'

export interface CompanyHit {
  id: string
  slug: string
  name: string
  ticker?: string | null
  mic?: string | null
  meta: string
  logo_url?: string | null
}

interface Props {
  hits: CompanyHit[]
  loading?: boolean
  size?: 'hero' | 'compact'
  value?: string
  onValueChange?: (v: string) => void
  onSelect?: (hit: CompanyHit) => void
  onSubmit?: (q: string) => void
  defaultOpen?: boolean
}

/**
 * Company autocomplete (WAI-ARIA combobox via cmdk). Filtering happens on the server,
 * so cmdk's own filter is off (shouldFilter={false}).
 */
export function CompanySearch({ hits, loading, size = 'hero', value, onValueChange, onSelect, onSubmit, defaultOpen }: Props) {
  const t = useT()
  const [inner, setInner] = useState('')
  const q = value ?? inner
  const setQ = onValueChange ?? setInner
  const [focused, setFocused] = useState(!!defaultOpen)
  // opened without focus (the design page's demos): cmdk would select the first item and scroll it into view on mount,
  // scrolling the whole page; no item is selected until the reader enters the field
  const [engaged, setEngaged] = useState(!defaultOpen)
  const open = focused && q.trim().length > 0
  const id = useId()

  return (
    <Command shouldFilter={false} className="relative h-auto overflow-visible bg-transparent" label={t('Search companies', 'Unternehmen suchen')}
      {...(engaged ? {} : { value: '', onValueChange: () => {} })}>
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          onSubmit?.(q)
        }}
        className={cn(
          'flex items-center gap-2 rounded-lg border border-input bg-background focus-within:border-brand focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring',
          size === 'hero' ? 'h-14 pl-4 pr-2' : 'h-10 pl-3 pr-1',
        )}
      >
        {loading ? <Loader2 className="size-5 animate-spin text-muted-foreground" aria-hidden="true" /> : <Search className="size-5 text-muted-foreground" aria-hidden="true" />}
        <label htmlFor={id} className="sr-only">{t('Search companies', 'Unternehmen suchen')}</label>
        <CommandPrimitive.Input
          id={id}
          value={q}
          onValueChange={setQ}
          onFocus={() => { setFocused(true); setEngaged(true) }}
          onBlur={() => setTimeout(() => setFocused(false), 120)}
          name="company"
          autoComplete="off"
          spellCheck={false}
          placeholder={t('Company, ticker, ISIN or LEI…', 'Unternehmen, Ticker, ISIN oder LEI…')}
          className="h-full min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-subtle"
        />
        {q && (
          <button type="button" onClick={() => setQ('')} className="text-muted-foreground hover:text-foreground" aria-label={t('Clear search', 'Suche leeren')}>
            <X className="size-4.5" aria-hidden="true" />
          </button>
        )}
        {size === 'hero' && <Button type="submit">{t('Search', 'Suchen')}</Button>}
      </form>
      {/* list stays mounted (hidden when closed) so the input's aria-controls always points at a real element */}
      <div hidden={!open} className="absolute inset-x-0 top-full z-20 mt-2 overflow-hidden rounded-lg border bg-popover shadow-pop">
        {!loading && hits.length === 0 && (
          <p className="p-4 text-left text-sm" role="status">
            {t(`No company matches “${q}”. Try a ticker with exchange, e.g.`, `Kein Unternehmen passt zu „${q}“. Versuchen Sie einen Ticker mit Börse, z. B.`)} <span className="font-mono" translate="no">SIE.DE</span>.
          </p>
        )}
        {/* the listbox is hidden (not removed) when empty: an empty role=listbox is invalid, a missing aria-controls target too */}
        <CommandList className="max-h-80 overscroll-contain" hidden={hits.length === 0}>
          {hits.length > 0 && (
            <CommandGroup>
              {hits.map((h) => (
                <CommandItem key={h.id} value={h.id} onSelect={() => onSelect?.(h)} className="gap-3 px-3 py-2.5">
                  {h.logo_url ? <CompanyLogo name={h.name} logoUrl={h.logo_url} /> : <CompanyLogoById id={h.id} name={h.name} size="md" />}
                  <span className="min-w-0">
                    <span className="block truncate">
                      <span className="font-medium">{h.name}</span>{' '}
                      {h.ticker && <span className="font-mono text-sm text-muted-foreground" translate="no">{h.ticker}{h.mic ? `·${h.mic}` : ''}</span>}
                    </span>
                    <span className="block truncate text-sm text-muted-foreground">{h.meta}</span>
                  </span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
        </CommandList>
        <div className="border-t px-4 py-3 text-center text-sm">
          <button type="button" className="text-link hover:underline" onMouseDown={(e) => e.preventDefault()} onClick={() => onSubmit?.(q)}>
            {t(`Search filings for “${q}”`, `In Berichten nach „${q}“ suchen`)}
          </button>
        </div>
      </div>
    </Command>
  )
}
