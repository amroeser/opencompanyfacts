/* The command palette itself: loaded on first use (see command-palette.tsx), so cmdk is not in every page's bundle. */
import { useQuery } from '@tanstack/react-query'
import { useRouter } from '@tanstack/react-router'
import { Command as CommandPrimitive } from 'cmdk'
import { Building2, Clock, CornerDownLeft, FileText, Moon, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type * as React from 'react'

import { Dialog, DialogContent, DialogDescription, DialogTitle } from '#/components/ui/dialog'
import { q } from '#/lib/api'
import { useDebounced } from '#/lib/use-debounced'
import { useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { useTheme } from '#/lib/theme'
import { pushRecent, readRecent, type Recent, useShortcutLabel } from './command-palette'
import { CompanyLogo } from './company-logo'
import { useAvailableNav } from './nav-config'

export function Palette({ open, onOpenChange, instant }: { open: boolean; onOpenChange: (v: boolean) => void; instant: boolean }) {
  const t = useT()
  const router = useRouter()
  const nav = useAvailableNav()
  const { resolved, setTheme } = useTheme()
  const [term, setTerm] = useState('')
  // one request when typing pauses, not one per key
  const deferred = useDebounced(term.trim(), 150)
  const companies = useQuery({ ...q.autocomplete(deferred), enabled: open && deferred.length > 0 })
  const [recent, setRecent] = useState<Recent[]>([])
  const shortcut = useShortcutLabel()
  useEffect(() => {
    if (open) {
      setRecent(readRecent())
      setTerm('')
    }
  }, [open])

  const go = useCallback(
    (to: string, label: string, kind: Recent['kind']) => {
      pushRecent({ to, label, kind })
      onOpenChange(false)
      router.navigate({ to: to as '/' })
    },
    [onOpenChange, router],
  )

  const needle = term.trim().toLowerCase()
  const pages = nav.flatMap((g) => g.items.map((i) => ({ ...i, group: g.label })))
  const matchedPages = needle
    ? pages.filter((p) => `${p.label} ${p.description} ${p.keywords ?? ''} ${p.group}`.toLowerCase().includes(needle))
    : pages
  const showRecent = !needle && recent.length > 0
  const shownCompanies = needle ? (companies.data ?? []) : []
  const showTheme = !needle || 'theme dark light colour color thema dunkel hell farbe'.includes(needle)

  // Selection is controlled: when results arrive (companies load above "Pages" and "Search"), the first item is
  // selected again, so Enter opens what is at the top and never an item that happened to be selected before.
  const firstValue =
    (showRecent && `recent:${recent[0].to}`) ||
    (shownCompanies[0] && `company:${shownCompanies[0].slug}`) ||
    (matchedPages[0] && `page:${matchedPages[0].to}`) ||
    (showTheme && 'action:theme') ||
    (needle && 'action:search') ||
    ''
  const resultKey = `${needle}|${showRecent ? recent.length : 0}|${shownCompanies.map((c) => c.id).join(',')}|${matchedPages.length}`
  const [selected, setSelected] = useState('')
  const firstRef = useRef(firstValue)
  firstRef.current = firstValue
  // biome-ignore lint/correctness/useExhaustiveDependencies: reset only when the result set changes, not on every move
  useEffect(() => { setSelected(firstRef.current) }, [resultKey])

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className={cn('top-[12vh] max-w-xl translate-y-0 gap-0 overflow-hidden p-0', instant ? 'data-[state=closed]:animate-none data-[state=open]:animate-none' : 'duration-100 data-[state=closed]:[--tw-exit-scale:1]! data-[state=open]:[--tw-enter-scale:1]!')}
        overlayClassName={instant ? 'data-[state=closed]:animate-none data-[state=open]:animate-none' : 'duration-100'}
        showCloseButton={false}
      >
        <DialogTitle className="sr-only">{t('Go to a company or page', 'Zu einem Unternehmen oder einer Seite')}</DialogTitle>
        <DialogDescription className="sr-only">{t('Type a company name, ticker, LEI or a page name. Use the arrow keys and Enter.', 'Unternehmensname, Ticker, LEI oder Seitenname eingeben. Pfeiltasten und Eingabetaste verwenden.')}</DialogDescription>
        <CommandPrimitive shouldFilter={false} label={t('Command palette', 'Befehlspalette')} value={selected} onValueChange={setSelected} className="flex flex-col">
          {/* the input has no outline of its own; the brand rule under the field marks focus */}
          <div className="flex items-center gap-2 border-b px-4 focus-within:shadow-[inset_0_-2px_0_var(--ring)]">
            <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <CommandPrimitive.Input
              value={term}
              onValueChange={setTerm}
              name="palette-query"
              autoComplete="off"
              spellCheck={false}
              placeholder={t('Company, ticker, LEI or page…', 'Unternehmen, Ticker, LEI oder Seite…')}
              className="h-12 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-subtle"
            />
            <kbd className="hidden rounded-sm border px-1.5 font-mono text-xs text-muted-foreground sm:inline">Esc</kbd>
          </div>
          <CommandPrimitive.List className="max-h-[60vh] overflow-y-auto overscroll-contain p-2">
            <CommandPrimitive.Empty className="px-3 py-8 text-center text-sm text-muted-foreground">
              {companies.isFetching ? t('Searching companies…', 'Unternehmen werden gesucht…') : t(`Nothing matches “${term}”. Try a ticker such as SAP or an LEI.`, `Keine Treffer für „${term}“. Versuchen Sie einen Ticker wie SAP oder eine LEI.`)}
            </CommandPrimitive.Empty>

            {showRecent && (
              <PaletteGroup heading={t('Recent', 'Zuletzt')}>
                {recent.map((r) => (
                  <PaletteItem key={r.to} value={`recent:${r.to}`} onSelect={() => go(r.to, r.label, r.kind)} icon={<Clock aria-hidden="true" />} label={r.label} hint={r.kind === 'company' ? t('company', 'Unternehmen') : r.kind === 'page' ? t('page', 'Seite') : t('filing', 'Bericht')} />
                ))}
              </PaletteGroup>
            )}

            {shownCompanies.length > 0 && (
              <PaletteGroup heading={t('Companies', 'Unternehmen')}>
                {shownCompanies.map((c) => (
                  <PaletteItem
                    key={c.id}
                    value={`company:${c.slug}`}
                    onSelect={() => go(`/companies/${c.slug}`, c.name, 'company')}
                    icon={<CompanyLogo name={c.name} logoUrl={c.logo_url} size="sm" />}
                    label={c.name}
                    hint={c.meta}
                  />
                ))}
              </PaletteGroup>
            )}

            {matchedPages.length > 0 && (
              <PaletteGroup heading={t('Pages', 'Seiten')}>
                {matchedPages.map((p) => (
                  <PaletteItem key={p.to} value={`page:${p.to}`} onSelect={() => go(p.to, p.label, 'page')} icon={<FileText aria-hidden="true" />} label={p.label} hint={p.description} />
                ))}
              </PaletteGroup>
            )}

            {showTheme && (
              <PaletteGroup heading={t('Actions', 'Aktionen')}>
                <PaletteItem
                  value="action:theme"
                  onSelect={() => { setTheme(resolved === 'dark' ? 'light' : 'dark'); onOpenChange(false) }}
                  icon={<Moon aria-hidden="true" />}
                  label={resolved === 'dark' ? t('Switch to light theme', 'Helles Design') : t('Switch to dark theme', 'Dunkles Design')}
                />
              </PaletteGroup>
            )}
            {needle && (
              <PaletteGroup heading={t('Search', 'Suche')}>
                <PaletteItem
                  value="action:search"
                  onSelect={() => { onOpenChange(false); router.navigate({ to: '/search', search: { q: term.trim() } }) }}
                  icon={<Building2 aria-hidden="true" />}
                  label={t(`Search filings for “${term.trim()}”`, `In Berichten nach „${term.trim()}“ suchen`)}
                />
              </PaletteGroup>
            )}
          </CommandPrimitive.List>
          <div className="hidden items-center gap-4 border-t px-4 py-2 text-xs text-muted-foreground sm:flex">
            <span className="inline-flex items-center gap-1"><kbd className="rounded-sm border px-1 font-mono">↑</kbd><kbd className="rounded-sm border px-1 font-mono">↓</kbd> {t('move', 'bewegen')}</span>
            <span className="inline-flex items-center gap-1"><CornerDownLeft className="size-3" aria-hidden="true" /> {t('open', 'öffnen')}</span>
            <span className="ml-auto">{t('Open anywhere with', 'Überall öffnen mit')} <kbd className="rounded-sm border px-1 font-mono">{shortcut}</kbd> {t('or', 'oder')} <kbd className="rounded-sm border px-1 font-mono">/</kbd></span>
          </div>
        </CommandPrimitive>
      </DialogContent>
    </Dialog>
  )
}

function PaletteGroup({ heading, children }: { heading: string; children: React.ReactNode }) {
  return (
    <CommandPrimitive.Group
      heading={heading}
      className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-muted-foreground"
    >
      {children}
    </CommandPrimitive.Group>
  )
}

function PaletteItem({ value, onSelect, icon, label, hint }: { value: string; onSelect: () => void; icon: React.ReactNode; label: string; hint?: string }) {
  return (
    <CommandPrimitive.Item
      value={value}
      onSelect={onSelect}
      className="flex min-h-11 cursor-pointer items-center gap-3 rounded-md px-2 py-2 text-sm data-[selected=true]:bg-muted [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted-foreground"
    >
      <span className="grid size-7 shrink-0 place-items-center">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{label}</span>
        {hint && <span className="block truncate text-xs text-muted-foreground">{hint}</span>}
      </span>
    </CommandPrimitive.Item>
  )
}
