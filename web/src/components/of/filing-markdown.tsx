/* Markdown renderer of the filing text, split out so react-markdown + remark-gfm (~130 KB) load only when a text is shown. */
import { memo } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface HastNode {
  type: string
  value?: string
  tagName?: string
  properties?: Record<string, unknown>
  children?: HastNode[]
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** rehype plugin: wraps every case-insensitive match of the terms in <mark data-hit>. */
function rehypeHighlight(terms: string[]) {
  const words = terms.map((t) => t.trim()).filter((t) => t.length > 1)
  return () => (tree: HastNode) => {
    if (!words.length) return
    const re = new RegExp(`(${words.map(escapeRe).join('|')})`, 'gi')
    const walk = (node: HastNode) => {
      if (!node.children) return
      if (node.tagName === 'mark' || node.tagName === 'code' || node.tagName === 'pre') return
      const next: HastNode[] = []
      for (const child of node.children) {
        if (child.type === 'text' && child.value && re.test(child.value)) {
          re.lastIndex = 0
          for (const part of child.value.split(re)) {
            if (!part) continue
            if (words.some((w) => w.toLowerCase() === part.toLowerCase())) {
              next.push({ type: 'element', tagName: 'mark', properties: { dataHit: '' }, children: [{ type: 'text', value: part }] })
            } else next.push({ type: 'text', value: part })
          }
        } else {
          walk(child)
          next.push(child)
        }
      }
      node.children = next
    }
    walk(tree)
  }
}

const Window = memo(function Window({ text, terms }: { text: string; terms: string[] }) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight(terms)]} skipHtml>
      {text}
    </ReactMarkdown>
  )
})

export default Window
