import { Link } from '@tanstack/react-router'
import { FileQuestion } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { useT } from '#/lib/i18n'
import { EmptyState } from './data'
import { Page } from './shell'

export function NotFound() {
  const t = useT()
  return (
    <Page>
      <Card className="p-0">
        <EmptyState
          icon={<FileQuestion className="size-5" aria-hidden="true" />}
          title={t('This page does not exist', 'Diese Seite gibt es nicht')}
          body={t('The address may be mistyped or the page was moved. Start again from the search.', 'Die Adresse ist vielleicht falsch geschrieben oder die Seite wurde verschoben. Beginnen Sie erneut mit der Suche.')}
          action={<Link to="/" className="text-link hover:underline">{t('Go to search', 'Zur Suche')}</Link>}
        />
      </Card>
    </Page>
  )
}
