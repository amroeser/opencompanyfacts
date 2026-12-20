import { Star } from 'lucide-react'

import { Button } from '#/components/ui/button'
import { useT } from '#/lib/i18n'
import { useWatchlist } from '#/lib/watchlist'

/** Follow = add to the watchlist stored in this browser (no account). */
export function FollowButton({ slug, name }: { slug: string; name: string }) {
  const t = useT()
  const { has, toggle, available } = useWatchlist()
  const on = has(slug)
  return (
    <Button
      variant="outline"
      aria-pressed={on}
      onClick={() => toggle(slug, name)}
      disabled={!available}
      title={available ? t('Saved only in this browser', 'Nur in diesem Browser gespeichert') : t('Browser storage is blocked, so the watchlist cannot be saved', 'Der Browserspeicher ist blockiert, die Merkliste kann nicht gespeichert werden')}
    >
      <Star aria-hidden="true" className={on ? 'fill-current text-brand' : undefined} />
      {on ? t('Following', 'Gemerkt') : t('Follow', 'Merken')}
    </Button>
  )
}
