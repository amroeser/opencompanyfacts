/**
 * One "unsaved changes" question per page.
 *
 *   useUnsavedGuard(dirty)          asks before leaving (in-app navigation or closing the tab) while `dirty`
 *   <UnsavedScope>…</UnsavedScope>  a page with several forms: one guard for all of them
 *   useDirty(dirty)                 a form inside an UnsavedScope reports its state to it
 *
 * Several independent guards on one page would ask once per dirty form, and a "Cancel" to the second after an "OK"
 * to the first would still block; the scope ORs the flags into one question.
 */
import { useBlocker } from '@tanstack/react-router'
import { createContext, type ReactNode, useCallback, useContext, useEffect, useId, useState } from 'react'

import { tr } from '#/lib/i18n'

const LEAVE = () => tr('You have changes that are not saved. Leave this page and lose them?', 'Es gibt nicht gespeicherte Änderungen. Diese Seite verlassen und die Änderungen verwerfen?')

export function useUnsavedGuard(dirty: boolean) {
  useBlocker({
    // a change of the search part only (a tab or filter in the URL) keeps the page and its forms: not asked
    shouldBlockFn: ({ current, next }) => dirty && current.pathname !== next.pathname && !window.confirm(LEAVE()),
    enableBeforeUnload: () => dirty,
  })
}

const Scope = createContext<((id: string, dirty: boolean) => void) | null>(null)

export function UnsavedScope({ children }: { children: ReactNode }) {
  const [flags, setFlags] = useState<Record<string, boolean>>({})
  const report = useCallback((id: string, dirty: boolean) => {
    setFlags((f) => (!!f[id] === dirty ? f : { ...f, [id]: dirty }))
  }, [])
  useUnsavedGuard(Object.values(flags).some(Boolean))
  return <Scope.Provider value={report}>{children}</Scope.Provider>
}

/** Reports a form's unsaved state to the page's UnsavedScope; leaving the page clears it. */
export function useDirty(dirty: boolean) {
  const report = useContext(Scope)
  if (!report) throw new Error('useDirty needs an <UnsavedScope> around the page')
  const id = useId()
  useEffect(() => {
    report(id, dirty)
  }, [report, id, dirty])
  useEffect(() => () => report(id, false), [report, id])
}
