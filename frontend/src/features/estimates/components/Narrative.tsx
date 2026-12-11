import { Fragment, type ReactNode } from 'react'
import type { Tier } from '../../../api/types'
import { TierBadge } from '../../../components/data'
import { Badge, Callout, cn } from '../../../components/ui'

// Server sanitises too (security.md §8); this renderer never injects HTML.
const ALLOWED = new Set([
  'p', 'br', 'strong', 'em', 'b', 'i', 'u', 'ul', 'ol', 'li', 'span', 'h3', 'h4', 'sup', 'sub',
  'table', 'thead', 'tbody', 'tr', 'th', 'td', 'a', 'blockquote', 'small',
])
const DROP = new Set(['script', 'style', 'iframe', 'object', 'embed', 'template', 'noscript', 'svg', 'math', 'form', 'input', 'button', 'textarea', 'select', 'img', 'link', 'meta'])

/** What activating a reference does, for the hover hint (the visible text stays the button's name). */
const REF_HINT: Record<string, string> = {
  fact: 'Show the source behind this figure',
  assumption: 'Go to this assumption',
  result: 'Go to this result',
}

type Ctx = { onRef: (ref: string) => void; factTiers?: Record<string, Tier> }

function convert(node: Node, ctx: Ctx, key: string): ReactNode {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent
  if (node.nodeType !== Node.ELEMENT_NODE) return null
  const el = node as Element
  const tag = el.tagName.toLowerCase()
  if (DROP.has(tag)) return null
  const children = Array.from(el.childNodes).map((c, i) => convert(c, ctx, `${key}.${i}`))
  if (!ALLOWED.has(tag)) return <Fragment key={key}>{children}</Fragment>
  if (tag === 'span') {
    const ref = el.getAttribute('data-ref')
    if (ref) {
      const [kind, id = ''] = ref.split(':', 2)
      const tier = kind === 'fact' ? ctx.factTiers?.[id] : undefined
      const button = (
        <button
          type="button"
          data-ref={ref}
          title={REF_HINT[kind]}
          onClick={() => ctx.onRef(ref)}
          className="cursor-pointer rounded-sm bg-surface-brand/60 px-0.5 font-medium text-link underline decoration-dotted underline-offset-2 transition-colors duration-(--motion-fast) hover:bg-surface-brand hover:text-link-hover hover:decoration-solid"
        >
          {children}
        </button>
      )
      if (!tier) return <Fragment key={key}>{button}</Fragment>
      return (
        <Fragment key={key}>
          {button} <TierBadge tier={tier} className="align-baseline" />
        </Fragment>
      )
    }
    return <span key={key}>{children}</span>
  }
  if (tag === 'a') {
    const href = el.getAttribute('href') ?? ''
    if (!/^https:\/\//i.test(href)) return <Fragment key={key}>{children}</Fragment>
    return (
      <a key={key} href={href} target="_blank" rel="noopener noreferrer" className="text-link underline hover:text-link-hover">
        {children}
      </a>
    )
  }
  if (tag === 'br') return <br key={key} />
  const Tag = tag as 'p'
  return <Tag key={key}>{children}</Tag>
}

function renderSafeHtml(html: string, ctx: Ctx): ReactNode[] {
  const doc = new DOMParser().parseFromString(html, 'text/html')
  return Array.from(doc.body.childNodes).map((n, i) => convert(n, ctx, String(i)))
}

type Props = {
  html: string | null | undefined
  stale?: boolean
  /** The narrative stayed stale past the polling limit; stop saying it is being regenerated. */
  gaveUp?: boolean
  onRef: (ref: string) => void
  /** Tier of each fact id, to show a TierBadge beside fact figures. */
  factTiers?: Record<string, Tier>
}

/** The written report. `data-ref` figures become link-styled buttons that jump to their source. */
export default function Narrative({ html, stale, gaveUp, onRef, factTiers }: Props) {
  return (
    <section aria-labelledby="narrative-h" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="narrative-h" className="text-lg">
          Report
        </h2>
        {html && stale && <Badge tone="warning">Out of date</Badge>}
      </div>
      {!html ? (
        <p className="text-sm text-fg-muted">No report yet.</p>
      ) : (
        <>
          {stale && (
            gaveUp ? (
              <Callout role="status" tone="warning">
                The report has not caught up with the latest revision yet. The figures above are current and the text below
                describes an earlier revision. Reload the page to check again.
              </Callout>
            ) : (
              <Callout role="status" tone="info">
                The report is being regenerated for the latest revision. Until it is ready, the text below describes an earlier
                revision and may not match the figures above.
              </Callout>
            )
          )}
          <div
            aria-busy={stale && !gaveUp ? true : undefined}
            className={cn('narrative max-w-prose rounded-lg border border-border bg-surface p-4 shadow-xs', stale && 'border-dashed')}
          >
            {renderSafeHtml(html, { onRef, factTiers })}
          </div>
          {html.includes('data-ref') && (
            <p className="max-w-prose text-xs text-fg-muted">
              Highlighted figures are linked: select one to see its source, assumption or result.
            </p>
          )}
        </>
      )}
    </section>
  )
}
