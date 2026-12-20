/* Index filter select, used by the companies directory and the screener. */
import { useQuery } from '@tanstack/react-query'

import { Label } from '#/components/ui/label'
import { qIdx } from '#/lib/indices-api'
import { cn } from '#/lib/utils'
import { useT } from '#/lib/i18n'

/** `labelClassName` lets a filter row with small field labels (the screener) keep one label style. */
export function IndexSelect({ id, value, onChange, labelClassName, className }: { id: string; value?: string; onChange: (v: string | undefined) => void; labelClassName?: string; className?: string }) {
  const t = useT()
  const list = useQuery(qIdx.list())
  return (
    <div className={cn('space-y-1', className)}>
      <Label htmlFor={id} className={labelClassName}>Index</Label>
      <select id={id} name="index" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={value ?? ''}
        onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">{t('Any index', 'Alle Indizes')}</option>
        {list.data?.map((i) => <option key={i.code} value={i.code}>{i.name} ({i.members})</option>)}
        {value && !list.data?.some((i) => i.code === value) && <option value={value}>{value}</option>}
      </select>
    </div>
  )
}
