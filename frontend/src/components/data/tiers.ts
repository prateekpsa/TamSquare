const TIER_TEXT: Record<string, string> = {
  A: 'Tier A: official statistics',
  B: 'Tier B: regulatory filings',
  C: 'Tier C: company or vendor pages, or large-firm reports with a disclosed method',
  D: 'Tier D: press, analyst summaries, or large-firm figures without a traceable method',
}
export const tierExplanation = (t: string) => TIER_TEXT[t] ?? `Tier ${t}`
