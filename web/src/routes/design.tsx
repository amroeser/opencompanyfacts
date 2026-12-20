import { createFileRoute } from '@tanstack/react-router'
import { Download, FileText, FilterX, Plus, ShieldCheck, Star, TriangleAlert } from 'lucide-react'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '#/components/ui/alert'
import { Badge } from '#/components/ui/badge'
import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '#/components/ui/tabs'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { CompanySearch, type CompanyHit } from '#/components/of/company-search'
import { CodeBlock } from '#/components/of/code-block'
import {
  CitationChip, EmptyState, FilterChip, IdentifierChip, KeyValueList, PageHeader, QCFlag, StatTile, StatusPill,
} from '#/components/of/data'
import { FilingRow } from '#/components/of/filing-row'
import { Breadcrumbs, Page } from '#/components/of/shell'
import { tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/design')({
  head: () => ({ meta: [{ title: tr('Design system · Open Company Facts', 'Designsystem · Open Company Facts') }] }),
  component: DesignPage,
})

const HITS: CompanyHit[] = [
  { id: '1', slug: 'siemens-ag', name: 'Siemens AG', ticker: 'SIE', mic: 'XETR', meta: 'Germany · Industrial machinery' },
  { id: '2', slug: 'siemens-energy-ag', name: 'Siemens Energy AG', ticker: 'ENR', mic: 'XETR', meta: 'Germany · Electrical equipment' },
  { id: '3', slug: 'siemens-healthineers-ag', name: 'Siemens Healthineers AG', ticker: 'SHL', mic: 'XETR', meta: 'Germany · Medical devices' },
]

const ROLES = ['bg', 'surface', 'surface-inverse', 'code-bg', 'border', 'border-input', 'text', 'text-muted', 'text-subtle', 'accent', 'accent-soft',
  'success', 'warning', 'danger', 'info', 'cite-mark', 'chart-1', 'chart-2', 'chart-neg']

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-12 space-y-4">
      <h2 id={id} className="text-lg font-semibold">{title}</h2>
      {children}
    </section>
  )
}

function DesignPage() {
  const t = useT()
  const [q, setQ] = useState('Siemens')
  const [chips, setChips] = useState<Record<string, boolean>>({ All: true })
  const [selected, setSelected] = useState(true)

  return (
    <Page>
      <PageHeader
        title={t('Design system', 'Designsystem')}
        lede={<>{t('Every component in its states. Tokens from', 'Jede Komponente in ihren Zuständen. Tokens aus')} <code className="font-mono">design/tokens.dtcg.json</code>. {t('Sample data only.', 'Nur Beispieldaten.')}</>}
      />

      <Section id="h-colour" title={t('Colour roles', 'Farbrollen')}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
          {ROLES.map((r) => (
            <div key={r}>
              <div className="h-12 rounded-md border" style={{ background: `var(--of-${r})` }} />
              <p className="mt-1 font-mono text-xs text-muted-foreground">{r}</p>
            </div>
          ))}
        </div>
      </Section>

      <Section id="h-type" title={t('Type', 'Schrift')}>
        <Card className="gap-3 p-6">
          <p className="text-display font-semibold">{t('Read what companies file.', 'Lesen, was Unternehmen veröffentlichen.')}</p>
          <p className="text-xl font-semibold">Siemens AG</p>
          <p className="text-lg font-semibold">{t('Recent filings', 'Neueste Veröffentlichungen')}</p>
          <p>{t('Body text for descriptions and Markdown, sixteen pixels on a twenty-four pixel line.', 'Fließtext für Beschreibungen und Markdown, sechzehn Pixel auf vierundzwanzig Pixel Zeilenhöhe.')}</p>
          <p className="text-sm text-muted-foreground">{t('Secondary text, table cells and buttons.', 'Sekundärtext, Tabellenzellen und Schaltflächen.')}</p>
          <p className="text-xs text-muted-foreground">{t('Meta and hints: twelve pixels, regular weight.', 'Metadaten und Hinweise: zwölf Pixel, normale Stärke.')}</p>
          <p className="font-mono text-mono-sm">DE0007236101 · 2025-12-05 · 78,914</p>
          <p className="font-mono text-2xs text-muted-foreground">{t('Chart axis · 11 px · 2021 2022 2023', 'Diagrammachse · 11 px · 2021 2022 2023')}</p>
          <p className="caps">{t('Caps: table column headers only', 'Versalien: nur Spaltenköpfe von Tabellen')}</p>
        </Card>
      </Section>

      <Section id="h-buttons" title={t('Buttons', 'Schaltflächen')}>
        <Card className="flex-row flex-wrap items-center gap-3 p-6">
          <Button>{t('Primary', 'Primär')}</Button>
          <Button variant="outline">{t('Secondary', 'Sekundär')}</Button>
          <Button variant="ghost">{t('Ghost', 'Ghost')}</Button>
          <Button variant="destructive">{t('Revoke key', 'Schlüssel widerrufen')}</Button>
          <Button variant="outline"><Download aria-hidden="true" />{t('Download Excel', 'Excel herunterladen')}</Button>
          <Button disabled aria-busy="true"><span className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden="true" />{t('Loading', 'Wird geladen')}</Button>
          <Button disabled>{t('Disabled', 'Deaktiviert')}</Button>
          <Button size="sm">{t('Small', 'Klein')}</Button>
          <Button size="lg">{t('Large', 'Groß')}</Button>
          <Button variant="link">{t('Link', 'Link')}</Button>
        </Card>
      </Section>

      <Section id="h-search" title={t('Search and autocomplete', 'Suche und Autovervollständigung')}>
        <div className="grid gap-6 lg:grid-cols-2 [&>*]:min-w-0">
          <div className="min-h-[24rem]">
            <CompanySearch hits={HITS} value={q} onValueChange={setQ} defaultOpen />
          </div>
          <div className="flex min-h-[24rem] flex-col gap-4">
            <div className="min-h-[12rem]"><CompanySearch hits={[]} value="zyzqq" defaultOpen /></div>
            <CompanySearch hits={[]} size="compact" loading />
          </div>
        </div>
      </Section>

      <Section id="h-company" title={t('Company header, tabs, stats, identity', 'Unternehmenskopf, Tabs, Kennzahlen, Identität')}>
        <Card className="gap-0 p-6">
          <Breadcrumbs items={[{ label: t('Companies', 'Unternehmen'), to: '/companies' }, { label: t('Germany', 'Deutschland') }, { label: 'Siemens AG' }]} />
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-3"><h3 className="font-display text-xl">Siemens AG</h3><StatusPill kind="listed">{t('Listed', 'Börsennotiert')}</StatusPill></div>
              <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
                <IdentifierChip scheme="Ticker" value="SIE·XETR" />
                <IdentifierChip scheme="ISIN" value="DE0007236101" />
                <IdentifierChip scheme="LEI" value="W38RGI023J3WT1HWRP32" />
              </div>
            </div>
            <Button variant="outline"><Star aria-hidden="true" />{t('Follow', 'Folgen')}</Button>
          </div>
          <Tabs defaultValue="filings" className="mt-6">
            <TabsList variant="line" className="max-w-full justify-start overflow-x-auto">
              <TabsTrigger value="overview">{t('Overview', 'Überblick')}</TabsTrigger>
              <TabsTrigger value="filings">{t('Filings', 'Veröffentlichungen')} <span className="ml-1 rounded-sm bg-muted px-1.5 font-mono text-xs text-muted-foreground">1,675</span></TabsTrigger>
              <TabsTrigger value="financials">{t('Financials', 'Finanzzahlen')}</TabsTrigger>
              <TabsTrigger value="peers">{t('Peers', 'Vergleichsunternehmen')}</TabsTrigger>
              <TabsTrigger value="api">API</TabsTrigger>
            </TabsList>
            {['overview', 'filings', 'financials', 'peers', 'api'].map((v) => (
              <TabsContent key={v} value={v} className="sr-only">{t(`${v} panel`, `Bereich ${v}`)}</TabsContent>
            ))}
          </Tabs>
          <div className="mt-6 grid items-start gap-6 lg:grid-cols-[1fr_var(--width-sidebar)] [&>*]:min-w-0">
            <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 2xl:grid-cols-4">
              <StatTile size="md" label={t('Filings', 'Veröffentlichungen')} value="1,675" sub={t('all types', 'alle Arten')} />
              <StatTile size="md" label={t('Latest', 'Neueste')} value="2026-11-02" sub={t('Own-share transactions', 'Geschäfte in eigenen Aktien')} />
              <StatTile size="md" label={t('Country', 'Land')} value="DE" sub={t('Germany', 'Deutschland')} />
              <StatTile size="md" label={t('Listings', 'Notierungen')} value="19" sub={t('venues', 'Handelsplätze')} />
            </Card>
            <Card className="gap-0 p-5">
              <p className="caps mb-2">{t('Identity', 'Identität')}</p>
              <KeyValueList rows={[
                { label: t('Legal name', 'Firma'), value: 'Siemens AG' },
                { label: t('Founded', 'Gegründet'), value: '1847' },
                { label: t('HQ', 'Sitz'), value: 'Munich, DE' },
                { label: 'ISIN', value: 'DE0007236101 +4', link: true },
                { label: t('Industry', 'Branche'), value: 'Industrial machinery', link: true },
              ]} />
            </Card>
          </div>
        </Card>
      </Section>

      <Section id="h-filters" title={t('Filters', 'Filter')}>
        <Card className="gap-5 p-6">
          <div className="flex flex-wrap gap-2" role="group" aria-label={t('Filter by category', 'Nach Kategorie filtern')}>
            {[['All', '1,675'], ['Financial reports', '167'], ['General meetings', '247'], ['Equity', '623'], ['ESG', '20'], ['Investment vehicles', '0']].map(([l, c]) => (
              <FilterChip key={l} label={l} count={c} pressed={!!chips[l]} onPressedChange={(v) => setChips((s) => ({ ...s, [l]: v }))} />
            ))}
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 [&>*]:min-w-0">
            <div className="space-y-1"><Label htmlFor="f-from">{t('From', 'Von')}</Label><Input id="f-from" type="date" defaultValue="2025-01-01" /></div>
            <div className="space-y-1">
              <Label htmlFor="f-to">{t('To', 'Bis')}</Label>
              <Input id="f-to" type="date" defaultValue="2024-01-01" aria-invalid="true" aria-describedby="f-to-err" />
              <p id="f-to-err" className="text-xs text-danger">{t('End date is before start date.', 'Das Enddatum liegt vor dem Startdatum.')}</p>
            </div>
            <div className="space-y-1"><Label htmlFor="f-q">{t('Title contains', 'Titel enthält')}</Label><Input id="f-q" placeholder={t('e.g. buyback', 'z. B. Aktienrückkauf')} /></div>
            <div className="space-y-1"><Label htmlFor="f-dis">{t('Disabled', 'Deaktiviert')}</Label><Input id="f-dis" disabled placeholder={t('Not available', 'Nicht verfügbar')} /></div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <ToggleGroup type="single" defaultValue="is" variant="outline" aria-label={t('Statement', 'Abschluss')}>
              <ToggleGroupItem value="is">{t('Income', 'GuV')}</ToggleGroupItem>
              <ToggleGroupItem value="bs">{t('Balance', 'Bilanz')}</ToggleGroupItem>
              <ToggleGroupItem value="cf">{t('Cash flow', 'Kapitalfluss')}</ToggleGroupItem>
            </ToggleGroup>
            <ToggleGroup type="single" defaultValue="a" variant="outline" aria-label={t('Period', 'Zeitraum')}>
              <ToggleGroupItem value="a">{t('Annual', 'Jährlich')}</ToggleGroupItem>
              <ToggleGroupItem value="i">{t('Interim', 'Unterjährig')}</ToggleGroupItem>
            </ToggleGroup>
          </div>
        </Card>
      </Section>

      <Section id="h-rows" title={t('Filing rows', 'Zeilen für Veröffentlichungen')}>
        <Card className="gap-0 overflow-hidden p-0">
          <div className="flex items-center justify-between border-b bg-muted px-4 py-2"><span className="font-mono text-sm">2026</span><span className="font-mono text-xs text-muted-foreground">{t('73 filings', '73 Veröffentlichungen')}</span></div>
          <ul className="divide-y">
            <FilingRow id="a" title="Annual Financial Report 2025" typeName="Annual report" typeDefinition="Audited yearly report with financial statements, management report and auditor's opinion." period="FY2025" date="2025-12-05" language="DE" selectable />
            <FilingRow id="b" title="Q3 statement 2025/2026" typeName="Earnings release" period="Q3 2026" date="2026-08-06" selectable selected={selected} onSelectedChange={setSelected} />
            <FilingRow id="c" title="Share buyback: interim report 18" typeName="Own-share transactions" date="2026-11-02" state="processing" selectable />
            <FilingRow id="d" title="Annual Report 2019" typeName="Annual report" period="FY2019" date="2019-12-04" state="flagged" selectable />
            <FilingRow id="e" title="Voting rights notification" typeName="Major holdings" date="2026-03-11" state="withdrawn" selectable />
          </ul>
        </Card>
      </Section>

      <Section id="h-fin" title={t('Financial table with citations and QC', 'Finanztabelle mit Belegen und Qualitätsprüfung')}>
        <Card className="relative gap-0 overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-sm">
            <caption className="sr-only">{t('Income statement, sample data, millions', 'Gewinn- und Verlustrechnung, Beispieldaten, Millionen')}</caption>
            <thead className="bg-muted">
              <tr>
                <th scope="col" className="caps sticky left-0 bg-muted px-4 py-3 text-left font-medium">{t('Line item', 'Posten')}</th>
                {['FY2021', 'FY2020', 'FY2019', 'FY2018', 'FY2017'].map((y) => <th key={y} scope="col" className="caps px-4 py-3 text-right font-medium">{y}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y">
              <tr>
                <th scope="row" className="sticky left-0 bg-card px-4 py-3 text-left font-semibold">{t('Revenue', 'Umsatzerlöse')}</th>
                <td className="px-4 py-3 text-right font-mono">62,265</td>
                <td className="px-4 py-3 text-right font-mono">57,139</td>
                <td className="bg-warning-soft px-4 py-3 text-right font-mono"><span className="sr-only">{t('Flagged: ', 'Markiert: ')}</span><span className="inline-flex items-center gap-1"><TriangleAlert className="size-3 text-warning" aria-hidden="true" />22,104</span></td>
                <td className="bg-warning-soft px-4 py-3 text-right font-mono"><span className="sr-only">{t('Flagged: ', 'Markiert: ')}</span><span className="inline-flex items-center gap-1"><TriangleAlert className="size-3 text-warning" aria-hidden="true" />28,185</span></td>
                <td className="px-4 py-3 text-right font-mono">83,049</td>
              </tr>
              <tr>
                <th scope="row" className="sticky left-0 bg-card py-3 pl-8 pr-4 text-left font-normal text-muted-foreground">{t('Net interest', 'Zinsergebnis')}</th>
                <td className="px-4 py-3 text-right font-mono">839</td><td className="px-4 py-3 text-right font-mono">815</td>
                <td className="px-4 py-3 text-right font-mono">(227)</td><td className="px-4 py-3 text-right font-mono">(263)</td>
                <td className="px-4 py-3 text-right font-mono" aria-label={t('not reported', 'nicht berichtet')}>—</td>
              </tr>
            </tbody>
          </table>
          <div className="flex flex-wrap items-center gap-3 border-t px-4 py-3">
            <QCFlag>{t('FY2018–2019 revenue falls 64% year over year; source page 6 differs from pages 58–90', 'FY2018–2019 sinken die Umsatzerlöse um 64 % gegenüber dem Vorjahr; Quellseite 6 weicht von den Seiten 58–90 ab')}</QCFlag>
            <CitationChip n={1} label="Annual Report 2021" page={90} />
            <CitationChip n={2} label="Annual Report 2019" page={6} />
          </div>
        </Card>
      </Section>

      <Section id="h-result" title={t('Search result with passage', 'Suchtreffer mit Textstelle')}>
        <Card className="gap-0 p-5">
          <p className="text-sm text-muted-foreground">Apple Inc. · Annual report · FY2026 · <span className="font-mono">2026-11-03</span></p>
          <p className="mt-1 text-xs text-subtle">Item 7 › Segment information · p. 41</p>
          <p className="mt-3">… in 2026, <mark className="rounded-sm bg-cite-mark px-0.5 text-foreground">Services revenue</mark> represented a moderately lower proportion of net sales in Greater China …</p>
          <div className="mt-4 flex gap-2">
            <Button variant="outline" size="sm"><FileText aria-hidden="true" />{t('Open passage', 'Textstelle öffnen')}</Button>
            <Button variant="ghost" size="sm"><Plus aria-hidden="true" />{t('Add to comparison', 'Zum Vergleich hinzufügen')}</Button>
          </div>
        </Card>
      </Section>

      <Section id="h-feedback" title={t('Feedback', 'Rückmeldungen')}>
        <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
          <Alert className="border-info/30 bg-info-soft"><AlertTitle>{t('Text extraction is running', 'Textextraktion läuft')}</AlertTitle><AlertDescription>{t('The original document is already available.', 'Das Originaldokument ist bereits verfügbar.')}</AlertDescription></Alert>
          <Alert className="border-success/30 bg-success-soft"><AlertTitle>{t('Key created', 'Schlüssel erstellt')}</AlertTitle><AlertDescription>{t('Copy it now. It will not be shown again.', 'Jetzt kopieren. Er wird nicht noch einmal angezeigt.')}</AlertDescription></Alert>
          <Alert className="border-warning/30 bg-warning-soft"><AlertTitle>{t('Values flagged', 'Werte markiert')}</AlertTitle><AlertDescription>{t('Two values failed plausibility checks.', 'Zwei Werte haben die Plausibilitätsprüfung nicht bestanden.')}</AlertDescription></Alert>
          <Alert variant="destructive" className="border-danger/30 bg-danger-soft"><AlertTitle>{t('Conversion failed', 'Umwandlung fehlgeschlagen')}</AlertTitle><AlertDescription>{t('Open the source document instead.', 'Stattdessen das Quelldokument öffnen.')}</AlertDescription></Alert>
          <Card className="p-0 lg:col-span-2">
            <EmptyState icon={<FilterX className="size-5" aria-hidden="true" />} title={t('No filings match these filters', 'Keine Veröffentlichungen passen zu diesen Filtern')} body={t('Widen the date range or clear the category filter.', 'Zeitraum erweitern oder Kategoriefilter zurücksetzen.')} action={<Button variant="outline">{t('Clear filters', 'Filter zurücksetzen')}</Button>} />
          </Card>
          <Card className="p-0 lg:col-span-2">
            <EmptyState size="compact" icon={<ShieldCheck aria-hidden="true" />} title={t('No red flags from our checks', 'Keine Warnsignale aus unseren Prüfungen')} body={t('Compact variant: a positive or neutral result inside a card.', 'Kompakte Variante: ein positives oder neutrales Ergebnis in einer Karte.')} />
          </Card>
          <Card className="gap-3 p-6 lg:col-span-2" role="status" aria-label={t('Loading', 'Wird geladen')}>
            <Skeleton className="h-5 w-1/3" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" />
          </Card>
        </div>
      </Section>

      <Section id="h-badges" title={t('Pills and badges', 'Pillen und Badges')}>
        <Card className="flex-row flex-wrap gap-2 p-6">
          <StatusPill kind="listed">{t('Listed', 'Börsennotiert')}</StatusPill>
          <StatusPill kind="delisted">{t('Delisted', 'Delistet')}</StatusPill>
          <StatusPill kind="suspended">{t('Suspended', 'Ausgesetzt')}</StatusPill>
          <StatusPill kind="merged">{t('Merged into Siemens Energy', 'Verschmolzen auf Siemens Energy')}</StatusPill>
          <StatusPill kind="failed">{t('Failed', 'Fehlgeschlagen')}</StatusPill>
          <Badge>{t('Default', 'Standard')}</Badge>
          <Badge variant="secondary">ESEF</Badge>
          <Badge variant="outline">{t('Draft', 'Entwurf')}</Badge>
          <Badge className="bg-warning-soft text-warning">{t('Experimental', 'Experimentell')}</Badge>
          <Badge className="bg-success-soft text-success">{t('Active', 'Aktiv')}</Badge>
        </Card>
      </Section>

      <Section id="h-selection" title={t('Selection: one style per level', 'Auswahl: ein Stil je Ebene')}>
        <Card className="gap-5 p-6">
          <div className="flex gap-6 border-b text-sm font-medium">
            <span className="border-b-2 border-brand py-2.5">{t('Sections (underline)', 'Bereiche (Unterstrich)')}</span>
            <span className="border-b-2 border-transparent py-2.5 text-muted-foreground">{t('Financials', 'Finanzzahlen')}</span>
          </div>
          <div className="flex gap-1 text-sm">
            <span className="inline-flex h-9 items-center rounded-full bg-brand-soft px-4 font-medium">{t('Pages (soft pill)', 'Seiten (weiche Pille)')}</span>
            <span className="inline-flex h-9 items-center rounded-full px-4 text-muted-foreground">{t('KPIs', 'Kennzahlen')}</span>
          </div>
          <ToggleGroup type="single" defaultValue="a" variant="outline" aria-label={t('Options example', 'Beispiel für Optionen')}>
            <ToggleGroupItem value="a">{t('Options (segmented)', 'Optionen (segmentiert)')}</ToggleGroupItem>
            <ToggleGroupItem value="b">{t('Interim', 'Unterjährig')}</ToggleGroupItem>
          </ToggleGroup>
        </Card>
      </Section>

      <Section id="h-code" title={t('Code', 'Code')}>
        <p className="text-sm text-muted-foreground">{t('Code blocks stay dark in both themes', 'Codeblöcke bleiben in beiden Farbschemata dunkel')} (<code className="font-mono">code-bg</code>), {t('never the inverse surface.', 'nie die invertierte Fläche.')}</p>
        <CodeBlock lang="shell" label={t('Command to add the MCP server', 'Befehl zum Hinzufügen des MCP-Servers')} code="claude mcp add --transport http opencompanyfacts https://opencompanyfacts.example.edu/mcp" wrap />
      </Section>
    </Page>
  )
}
