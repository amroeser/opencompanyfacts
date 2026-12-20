import { createFileRoute } from '@tanstack/react-router'
import { Check, Copy, ExternalLink } from 'lucide-react'
import { useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { useCompany } from '#/components/of/company-sections'
import { KeyValueList } from '#/components/of/data'
import { API_URL } from '#/lib/api'
import { useT } from '#/lib/i18n'

export const Route = createFileRoute('/companies/$slug/api')({
  component: ApiTab,
})

function CodeLine({ label, code }: { label: string; code: string }) {
  const t = useT()
  const [copied, setCopied] = useState(false)
  return (
    <div className="space-y-1">
      <p className="text-xs text-muted-foreground">{label}</p>
      <div className="flex items-stretch gap-2">
        <pre tabIndex={0} role="region" aria-label={label} className="min-w-0 flex-1 overflow-x-auto rounded-md bg-code px-3 py-2.5 font-mono text-xs text-code-foreground"><code>{code}</code></pre>
        <Button
          variant="outline"
          size="icon"
          aria-label={copied ? t('Copied', 'Kopiert') : t(`Copy: ${label}`, `Kopieren: ${label}`)}
          onClick={async () => {
            try { await navigator.clipboard.writeText(code); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { /* clipboard blocked: text stays selectable */ }
          }}
        >
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        </Button>
      </div>
    </div>
  )
}

/** S03e: developer hand-off for this company. No key needed for reading. */
function ApiTab() {
  const t = useT()
  const { company: c } = useCompany()
  if (!c) return null
  return (
    <div className="grid items-start gap-8 lg:grid-cols-[1fr_var(--width-sidebar)] [&>*]:min-w-0">
      <section aria-labelledby="h-api" className="space-y-5">
        <div>
          <h2 id="h-api" className="text-base font-semibold tracking-tight">{t(`${c.name} via the API`, `${c.name} über die API`)}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{t('Reading is open and needs no key. Responses are JSON; filing text comes as Markdown in windows of up to 200,000 characters.', 'Lesen ist frei und braucht keinen Schlüssel. Antworten kommen als JSON; Dokumenttexte als Markdown in Abschnitten von bis zu 200.000 Zeichen.')}</p>
        </div>
        <CodeLine label={t('Company record', 'Unternehmensdatensatz')} code={`curl ${API_URL}/v1/companies/${c.slug}`} />
        <CodeLine label={t('Filings, newest first', 'Dokumente, neueste zuerst')} code={`curl "${API_URL}/v1/companies/${c.id}/filings?limit=50"`} />
        <CodeLine label={t('Standardised financials', 'Standardisierte Finanzdaten')} code={`curl ${API_URL}/v1/companies/${c.id}/financials`} />
        <CodeLine label={t("Search inside this company's filings", 'In den Dokumenten dieses Unternehmens suchen')} code={`curl "${API_URL}/v1/search?q=revenue&company=${c.id}"`} />
        <Button variant="outline" asChild>
          <a href={`${API_URL}/v1/docs`} target="_blank" rel="noreferrer noopener"><ExternalLink aria-hidden="true" />{t('Open the API reference', 'API-Referenz öffnen')}</a>
        </Button>
      </section>
      <Card className="gap-0 p-5 shadow-none">
        <h2 className="caps mb-2">{t('Identifiers', 'Kennungen')}</h2>
        <KeyValueList rows={[
          { label: t('Base URL', 'Basis-URL'), value: <span className="break-all">{API_URL}</span> },
          { label: t('Company ID', 'Unternehmens-ID'), value: <span className="break-all">{c.id}</span> },
          { label: 'Slug', value: <span className="break-all">{c.slug}</span> },
          { label: 'LEI', value: c.lei ?? '—' },
        ]} />
      </Card>
    </div>
  )
}
