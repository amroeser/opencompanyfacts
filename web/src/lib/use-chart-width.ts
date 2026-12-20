import { useCallback, useRef, useState } from 'react'

/** Width of an element in CSS px (charts draw at real size, so 11px labels stay 11px in narrow cards and wide pages).
 *  A callback ref: it also attaches when the element mounts after the first render (e.g. once data arrive). */
export function useChartWidth<T extends HTMLElement = HTMLDivElement>(fallback = 640, min = 240) {
  const [w, setW] = useState(fallback)
  const ro = useRef<ResizeObserver | null>(null)
  const ref = useCallback((el: T | null) => {
    ro.current?.disconnect()
    ro.current = null
    if (!el) return
    el.dataset.chartWidth = ''        // styles.css: an svg in here never widens its box before it is measured
    const o = new ResizeObserver(([e]) => setW(Math.max(min, Math.round(e.contentRect.width))))
    o.observe(el)
    ro.current = o
  }, [min])
  return [ref, w] as const
}
