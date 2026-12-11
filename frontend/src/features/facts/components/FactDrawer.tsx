import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import type { ReactNode } from 'react'
import { factSnapshotUrl, getFact } from '../../../api/facts'
import type { Fact } from '../../../api/types'
import { usePermissions } from '../../../auth/usePermissions'
import { KeyValueList, TierBadge, tierExplanation, type KeyValueItem } from '../../../components/data'
import { buttonClass, CopyButton, Drawer, ErrorState, Skeleton, useLatestWhileOpen } from '../../../components/ui'
import { formatDate } from '../../../lib/format'
import { formatDay, formatPlain, formatUnitValue } from '../../estimates/components/valueFormat'

const isEmpty = (v: ReactNode) => v === null || v === undefined || v === false || v === ''

/** "Tier A: official statistics" -> "Official statistics": the badge beside it already says which tier. */
const tierMeaning = (tier: string) => {
  const t = tierExplanation(tier).replace(/^Tier \w+:\s*/, '')
  return t.charAt(0).toUpperCase() + t.slice(1)
}

/** "https://www.eurostat.europa.eu/databrowser/view/x" -> "eurostat.europa.eu/…"; the full link stays in the title and the copy button. */
function shortUrl(url: string): string {
  try {
    const u = new URL(url)
    const host = u.host.replace(/^www\./, '')
    return u.pathname.length > 1 || u.search ? `${host}/…` : host
  } catch {
    return url
  }
}

const citationText = (f: Fact) => f.citation?.text?.trim() ?? ''

function citationCoversAttribution(f: Fact): boolean {
  const notice = f.source?.attribution_text?.trim()
  return !!notice && citationText(f).includes(notice)
}

function factItems(f: Fact): KeyValueItem[] {
  const items: KeyValueItem[] = [
    {
      label: 'Value',
      value: (
        <span data-numeric title={`${formatPlain(f.value, 6)}${f.currency ? ` ${f.currency}` : ''}`} className="text-base font-semibold">
          {formatUnitValue(f.value, { unit: f.unit, currency: f.currency })}
        </span>
      ),
    },
    { label: 'Period', value: f.period?.label },
    { label: 'Geography', value: f.geography },
    {
      label: 'Reliability',
      value: (
        <span className="flex flex-wrap items-center gap-2">
          <TierBadge tier={f.tier} />
          <span aria-hidden>{tierMeaning(f.tier)}</span>
        </span>
      ),
    },
    { label: 'Source', value: f.source?.name },
    { label: 'Publisher', value: f.source?.publisher },
    { label: 'Licence', value: f.source?.licence_name },
    // The citation already carries the attribution notice; show the row only when it does not.
    { label: 'Attribution', value: citationCoversAttribution(f) ? null : f.source?.attribution_text },
    { label: 'Dataset', value: f.dataset ? `${f.dataset.title}${f.series_id ? ` (series ${f.series_id})` : ''}` : null },
    { label: 'Industry', value: f.industry_code ? `${f.industry_code.code} ${f.industry_code.title}` : null },
    {
      label: 'Extraction',
      value: f.extraction ? (
        <span className="flex flex-wrap items-center gap-2">
          <span>{f.extraction.method.replace(/_/g, ' ')}</span>
          {f.extraction.path && <code className="rounded-sm bg-surface-muted px-1.5 font-mono text-xs">{f.extraction.path}</code>}
          {f.extraction.page_ref && <span>{f.extraction.page_ref}</span>}
        </span>
      ) : null,
    },
    { label: 'Released', value: formatDay(f.release_date, '') },
    { label: 'Retrieved', value: f.retrieved_at ? formatDate(f.retrieved_at) : null },
    {
      label: 'Link',
      value:
        f.source_url && /^https?:\/\//i.test(f.source_url) ? (
          <span className="flex items-center gap-1">
            <a
              href={f.source_url}
              target="_blank"
              rel="noopener noreferrer"
              title={f.source_url}
              className="min-w-0 truncate text-link underline underline-offset-2 hover:text-link-hover"
            >
              {shortUrl(f.source_url)}
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
            <CopyButton value={f.source_url} label="Copy link" />
          </span>
        ) : null,
    },
    {
      label: 'Fact ID',
      value: (
        <span className="flex items-center gap-1">
          <code className="min-w-0 truncate font-mono text-xs" title={f.id}>
            {f.id}
          </code>
          <CopyButton value={f.id} label="Copy fact ID" />
        </span>
      ),
    },
  ]
  return items.filter((it) => !isEmpty(it.value))
}

export default function FactDrawer({ factId, onClose }: { factId: string | null; onClose: () => void }) {
  const { isAdmin, roles } = usePermissions()
  const canSnapshot = isAdmin || roles.includes('analyst')
  // Keep the last fact while the drawer closes, so it does not flash its loading state on the way out.
  const shownId = useLatestWhileOpen(factId)
  const q = useQuery({
    queryKey: ['fact', shownId],
    queryFn: ({ signal }) => getFact(shownId!, signal),
    enabled: !!shownId,
  })
  const f = q.data
  return (
    <Drawer
      open={!!factId}
      onOpenChange={(o) => !o && onClose()}
      title={f?.label ?? 'Source details'}
      description="Provenance of this figure"
    >
      {q.isPending ? (
        <div role="status" className="space-y-3">
          <span className="sr-only">Loading…</span>
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className={i % 2 ? 'h-4 w-2/3' : 'h-4 w-full'} />
          ))}
        </div>
      ) : q.isError || !f ? (
        <ErrorState title="Could not load this source" error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <div className="space-y-5">
          <KeyValueList items={factItems(f)} />
          {citationText(f) ? (
            <section aria-labelledby="fact-citation-h" className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h3 id="fact-citation-h" className="text-sm">
                  Citation
                </h3>
                <CopyButton value={citationText(f)} label="Copy citation" />
              </div>
              <p className="break-words rounded-md bg-surface-muted p-3 text-sm text-fg">{citationText(f)}</p>
              <p className="text-xs text-fg-muted">Keep any attribution notice and licence terms in this citation when you reuse the figure.</p>
            </section>
          ) : (
            <p className="text-xs text-fg-subtle">No citation is available for this figure.</p>
          )}
          {f.extraction?.quote && (
            <section aria-labelledby="fact-quote-h" className="space-y-2">
              <h3 id="fact-quote-h" className="text-sm">
                Extracted evidence
              </h3>
              <blockquote className="border-l-4 border-border-strong pl-3 text-sm text-fg">“{f.extraction.quote}”</blockquote>
            </section>
          )}
          {canSnapshot && f.snapshot && (
            <section aria-labelledby="fact-snap-h" className="space-y-2">
              <h3 id="fact-snap-h" className="text-sm">
                Raw snapshot
              </h3>
              <p className="text-xs text-fg-muted">
                The file as retrieved{f.snapshot.retrieved_at ? ` on ${formatDate(f.snapshot.retrieved_at)}` : ''}. The fingerprint proves it has not changed since.
              </p>
              <a href={factSnapshotUrl(f.id)} className={buttonClass({ variant: 'secondary', size: 'sm' })}>
                <Download aria-hidden />
                Download snapshot
              </a>
              <p className="flex min-w-0 items-center gap-2 text-xs text-fg-muted">
                <span className="shrink-0">SHA-256</span>
                <code title={f.snapshot.content_sha256} className="min-w-0 truncate font-mono text-fg">
                  {f.snapshot.content_sha256}
                </code>
                <CopyButton value={f.snapshot.content_sha256} label="Copy SHA-256" />
              </p>
            </section>
          )}
          {!canSnapshot && f.snapshot && (
            <p className="text-xs text-fg-subtle">The raw snapshot is available to analysts and administrators.</p>
          )}
        </div>
      )}
    </Drawer>
  )
}
