import { Callout } from '../../../components/ui'

/** The report text lags the figures after an edit. One component and one wording wherever it is shown. */
export default function StaleReportNotice({ gaveUp }: { gaveUp: boolean }) {
  return gaveUp ? (
    <Callout role="status" tone="warning">
      The report is out of date and has not been regenerated yet. The figures are current; the text describes an earlier revision.
      Reload the page to check again.
    </Callout>
  ) : (
    <Callout role="status" tone="info">
      The report is out of date and is being regenerated for the latest revision. Until it is ready, the text describes an earlier
      revision and may not match the figures.
    </Callout>
  )
}
