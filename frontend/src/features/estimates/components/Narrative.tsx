import { Fragment, type ReactNode } from 'react'

// Server sanitises too (security.md §8); this renderer never injects HTML.
const ALLOWED = new Set([
  'p', 'br', 'strong', 'em', 'b', 'i', 'u', 'ul', 'ol', 'li', 'span', 'h3', 'h4', 'sup', 'sub',
  'table', 'thead', 'tbody', 'tr', 'th', 'td', 'a', 'blockquote', 'small',
])
const DROP = new Set(['script', 'style', 'iframe', 'object', 'embed', 'template', 'noscript', 'svg', 'math', 'form', 'input', 'button', 'textarea', 'select', 'img', 'link', 'meta'])

function convert(node: Node, onRef: (ref: string) => void, key: string): ReactNode {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent
  if (node.nodeType !== Node.ELEMENT_NODE) return null
  const el = node as Element
  const tag = el.tagName.toLowerCase()
  if (DROP.has(tag)) return null
  const children = Array.from(el.childNodes).map((c, i) => convert(c, onRef, `${key}.${i}`))
  if (!ALLOWED.has(tag)) return <Fragment key={key}>{children}</Fragment>
  if (tag === 'span') {
    const ref = el.getAttribute('data-ref')
    if (ref)
      return (
        <button
          key={key}
          type="button"
          data-ref={ref}
          onClick={() => onRef(ref)}
          className="rounded px-0.5 font-medium text-blue-800 underline decoration-dotted underline-offset-2 hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-blue-700"
        >
          {children}
        </button>
      )
    return <span key={key}>{children}</span>
  }
  if (tag === 'a') {
    const href = el.getAttribute('href') ?? ''
    if (!/^https:\/\//i.test(href)) return <Fragment key={key}>{children}</Fragment>
    return (
      <a key={key} href={href} target="_blank" rel="noopener noreferrer" className="text-blue-800 underline">
        {children}
      </a>
    )
  }
  if (tag === 'br') return <br key={key} />
  const Tag = tag as 'p'
  return <Tag key={key}>{children}</Tag>
}

function renderSafeHtml(html: string, onRef: (ref: string) => void): ReactNode[] {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  return Array.from(doc.body.childNodes).map((n, i) => convert(n, onRef, String(i)))
}

type Props = { html: string | null | undefined; stale?: boolean; onRef: (ref: string) => void }

export default function Narrative({ html, stale, onRef }: Props) {
  if (!html) return <p className="text-sm text-gray-600">No narrative yet.</p>
  return (
    <section aria-labelledby="narrative-h" className="space-y-2">
      <h2 id="narrative-h" className="text-lg font-semibold">Summary</h2>
      {stale && (
        <p role="status" className="text-sm text-amber-800">
          The summary is being regenerated for the latest revision.
        </p>
      )}
      <div className="prose max-w-none space-y-2 text-gray-900 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5">
        {renderSafeHtml(html, onRef)}
      </div>
    </section>
  )
}
