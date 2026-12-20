import { Check, Copy } from 'lucide-react'
import { useState } from 'react'

import { Button } from '#/components/ui/button'
import { useT } from '#/lib/i18n'

/** Dark code block with a copy button. The text stays selectable if the clipboard is blocked. */
/** `wrap`: one-line commands wrap instead of scrolling out of view. Lines break after URL separators (/ ? & =) first;
 *  only a part without one breaks inside a word. */
/** break opportunities (<wbr>) after the separators of a URL or query; the copied text is unchanged */
function breakable(code: string) {
  // biome-ignore lint/suspicious/noArrayIndexKey: the parts of a fixed string, never reordered
  return code.split(/(?<=[/?&=])/).flatMap((part, i) => (i ? [<wbr key={i} />, part] : [part]))
}

export function CodeBlock({ code, label, lang, wrap = false }: { code: string; label: string; lang?: string; wrap?: boolean }) {
  const t = useT()
  const [copied, setCopied] = useState(false)
  return (
    <div className="relative min-w-0">
      {lang && <span className="absolute top-2 left-4 font-mono text-2xs uppercase tracking-wide text-code-muted" translate="no">{lang}</span>}
      {/* code surface stays dark in both themes; the hairline separates it from the dark page in dark mode */}
      <pre tabIndex={0} role="region" aria-label={label} translate="no" className={`overflow-x-auto overscroll-x-contain rounded-md border border-white/10 bg-code px-4 pb-4 font-mono text-sm text-code-foreground ${lang ? 'pt-8' : 'pt-4'} pr-24 ${wrap ? 'whitespace-pre-wrap [overflow-wrap:anywhere]' : ''}`}>
        <code>{wrap ? breakable(code) : code}</code>
      </pre>
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="absolute top-2 right-2 h-8 border-code-muted/40 bg-transparent text-code-foreground hover:bg-code-muted/20 hover:text-code-foreground dark:border-code-muted/40 dark:bg-transparent dark:hover:bg-code-muted/20"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(code)
            setCopied(true)
            setTimeout(() => setCopied(false), 2000)
          } catch {
            /* clipboard blocked */
          }
        }}
        aria-label={t(`Copy: ${label}`, `Kopieren: ${label}`)}
      >
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        <span aria-live="polite">{copied ? t('Copied', 'Kopiert') : t('Copy', 'Kopieren')}</span>
      </Button>
    </div>
  )
}
