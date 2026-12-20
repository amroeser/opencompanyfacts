import type * as React from 'react'

import { Card } from '#/components/ui/card'
import { useT } from '#/lib/i18n'
import { Page } from './shell'

/** Honest placeholder for screens that are planned but not built in the slice. */
export function StubPage({ title, lead, children }: { title: string; lead: string; children?: React.ReactNode }) {
  const t = useT()
  return (
    <Page>
      <p className="caps">{t('Not built yet', 'Noch nicht gebaut')}</p>
      <h1 className="mt-2 text-xl font-semibold">{title}</h1>
      <p className="mt-2 max-w-2xl text-muted-foreground">{lead}</p>
      {children && <Card className="mt-6 gap-3 p-6">{children}</Card>}
    </Page>
  )
}
