// Living style guide: every token and kit component in each state. Dev builds only
// (see app/router.tsx). This page is the visual contract for the theme; it replaces
// Storybook. Contrast ratios are measured in the browser from the live tokens, so they
// always match theme.css.
import { Download, FileJson, FileSpreadsheet, Info, Inbox, MoreHorizontal, Plus, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { ApiError } from '../api/client'
import type { EstimateResult, EstimateStatus } from '../api/types'
import { AccentRule, Logo } from '../components/brand'
import { GradeBadge, KeyValueList, MetricCard, Money, RangeValue, StatusBadge, Stepper, TierBadge } from '../components/data'
import RangeChart from '../components/data/charts/RangeChart'
import {
  Badge,
  Button,
  Callout,
  Card,
  Checkbox,
  ConfirmDialog,
  Dialog,
  Drawer,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  Input,
  Popover,
  PopoverContent,
  PopoverTrigger,
  Select,
  Skeleton,
  Spinner,
  Switch,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tr,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
  Tooltip,
  type BadgeTone,
} from '../components/ui'
import { colorTokens, cssColor, type ColorToken } from '../theme/tokens'

/* ───────────── colour measurement ───────────── */

type Rgb = [number, number, number]

/** Resolve every colour token to sRGB by painting it on a 1×1 canvas. */
function useTokenColours(root: React.RefObject<HTMLElement | null>) {
  const [colours, setColours] = useState<Partial<Record<ColorToken, Rgb>>>({})
  useEffect(() => {
    const ctx = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
    if (!ctx || !root.current) return
    const out: Partial<Record<ColorToken, Rgb>> = {}
    root.current.querySelectorAll<SVGRectElement>('rect[data-token]').forEach((rect) => {
      const token = rect.dataset.token as ColorToken
      ctx.clearRect(0, 0, 1, 1)
      ctx.fillStyle = getComputedStyle(rect).fill
      ctx.fillRect(0, 0, 1, 1)
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data
      if (a === 255) out[token] = [r, g, b]
    })
    // Measuring painted colours is a read from the DOM, which only exists after render.
    // oxlint-disable-next-line react/set-state-in-effect
    setColours(out)
  }, [root])
  return colours
}

const lum = ([r, g, b]: Rgb) => {
  const c = (v: number) => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b)
}
const contrast = (a?: Rgb, b?: Rgb) => {
  if (!a || !b) return null
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}
const hex = (c?: Rgb) => (c ? '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('') : '…')

const GROUPS: [string, ColorToken[]][] = [
  ['Surfaces', ['surface', 'surface-muted', 'surface-brand', 'surface-inverse', 'overlay']],
  ['Text', ['fg', 'fg-muted', 'fg-subtle', 'fg-inverse', 'fg-heading', 'link', 'link-hover']],
  ['Borders and focus', ['border', 'border-strong', 'focus', 'selection']],
  ['Actions', ['primary', 'primary-hover', 'on-primary', 'secondary', 'secondary-hover', 'accent', 'danger', 'danger-hover']],
  ['Status', colorTokens.filter((t) => /^(success|warning|danger|info|neutral)-/.test(t))],
  ['Grades and tiers', colorTokens.filter((t) => /^(grade|tier)-/.test(t))],
  ['Charts and tables', colorTokens.filter((t) => /^(chart|table)-/.test(t))],
]

/** [foreground, background, minimum ratio, what it is used for] */
const PAIRS: [ColorToken, ColorToken, number, string][] = [
  ['fg', 'surface', 4.5, 'Body text'],
  ['fg', 'surface-muted', 4.5, 'Body text on page background'],
  ['fg-muted', 'surface', 4.5, 'Secondary text'],
  ['fg-subtle', 'surface', 4.5, 'Hints, captions'],
  ['fg-subtle', 'surface-muted', 4.5, 'Hints on page background'],
  ['fg-heading', 'surface', 4.5, 'Headings'],
  ['link', 'surface', 4.5, 'Links'],
  ['on-primary', 'primary', 4.5, 'Primary button'],
  ['on-primary', 'primary-hover', 4.5, 'Primary button, hover'],
  ['secondary', 'surface', 4.5, 'Secondary button'],
  ['secondary', 'secondary-hover', 4.5, 'Secondary button, hover'],
  ['on-primary', 'danger', 4.5, 'Danger button'],
  ['fg-inverse', 'surface-inverse', 4.5, 'Text on navy'],
  ['success-fg', 'success-bg', 4.5, 'Success badge / callout'],
  ['warning-fg', 'warning-bg', 4.5, 'Warning badge / callout'],
  ['danger-fg', 'danger-bg', 4.5, 'Danger badge / callout'],
  ['info-fg', 'info-bg', 4.5, 'Info badge / callout'],
  ['neutral-fg', 'neutral-bg', 4.5, 'Neutral badge'],
  ['grade-e-fg', 'grade-e', 4.5, 'Grade E'],
  ['tier-a', 'surface', 4.5, 'Tier A'],
  ['tier-b', 'surface', 4.5, 'Tier B'],
  ['tier-c', 'surface', 4.5, 'Tier C'],
  ['tier-d', 'surface', 4.5, 'Tier D'],
  ['table-header-fg', 'table-header', 4.5, 'Table header'],
  ['accent', 'surface', 3, 'Accent rule, large text only'],
  ['border-strong', 'surface', 3, 'Input borders (non-text)'],
  ['focus', 'surface', 3, 'Focus ring (non-text)'],
]

/* ───────────── sample data ───────────── */

const RESULTS: EstimateResult[] = [
  { measure: 'TAM', range: { low: '118000000', base: '158600000', high: '201000000' }, currency: 'USD', grade: 'B' },
  { measure: 'SAM', range: { low: '41000000', base: '57200000', high: '76000000' }, currency: 'USD', grade: 'C', divergence_flag: true, divergence_driver: 'cloud adoption share' },
  { measure: 'SOM', range: { low: '3100000', base: '5400000', high: '8800000' }, currency: 'USD', grade: 'D', horizon_years: 5 },
]
const STATUSES: EstimateStatus[] = ['queued', 'parsing', 'awaiting_confirmation', 'running', 'completed', 'failed', 'cancelled']
const TONES: BadgeTone[] = ['neutral', 'info', 'success', 'warning', 'danger', 'brand']

/* ───────────── layout helpers ───────────── */

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-4 border-t border-border pt-8">
      <h2 id={id} className="text-xl">
        {title}
      </h2>
      {children}
    </section>
  )
}
const Row = ({ label, children }: { label?: string; children: ReactNode }) => (
  <div className="space-y-2">
    {label && <p className="text-xs font-semibold tracking-wide text-fg-subtle uppercase">{label}</p>}
    <div className="flex flex-wrap items-center gap-3">{children}</div>
  </div>
)

function Swatch({ token, rgb }: { token: ColorToken; rgb?: Rgb }) {
  const onWhite = contrast(rgb, [255, 255, 255])
  return (
    <li className="w-40 overflow-hidden rounded-md border border-border bg-surface">
      <svg aria-hidden viewBox="0 0 160 56" className="block h-14 w-full">
        <rect data-token={token} width="160" height="56" fill={cssColor(token)} />
      </svg>
      <div className="p-2 text-xs">
        <p className="font-mono font-semibold text-fg">{token}</p>
        <p className="font-mono text-fg-subtle">{hex(rgb)}</p>
        <p className="text-fg-muted">{onWhite ? `${onWhite.toFixed(1)}:1 on white` : 'translucent'}</p>
      </div>
    </li>
  )
}

/* ───────────── page ───────────── */

export default function StyleguidePage() {
  const root = useRef<HTMLDivElement>(null)
  const colours = useTokenColours(root)
  const [dialog, setDialog] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [checked, setChecked] = useState<boolean | 'indeterminate'>(true)
  const [on, setOn] = useState(true)
  const [tab, setTab] = useState('overview')

  return (
    <div ref={root} className="mx-auto max-w-content space-y-10 bg-surface-muted px-6 py-10">
      <header className="space-y-3">
        <Logo variant="horizontal" size="md" />
        <h1 className="text-3xl">Style guide</h1>
        <AccentRule />
        <p className="max-w-prose text-fg-muted">
          Every token and kit component, rendered from <code>src/theme/theme.css</code>. Hover and Tab through the
          components to see hover and focus states. Development builds only.
        </p>
      </header>

      <Section id="sg-colours" title="Colour tokens">
        {GROUPS.map(([name, tokens]) => (
          <Row key={name} label={name}>
            <ul className="flex flex-wrap gap-3">
              {tokens.map((t) => (
                <Swatch key={t} token={t} rgb={colours[t]} />
              ))}
            </ul>
          </Row>
        ))}
      </Section>

      <Section id="sg-contrast" title="Contrast pairs">
        <Table caption="WCAG 2.x contrast for every text and non-text pair the kit uses" captionHidden>
          <THead>
            <tr>
              <Th>Use</Th>
              <Th>Foreground</Th>
              <Th>Background</Th>
              <Th numeric>Ratio</Th>
              <Th numeric>Needed</Th>
              <Th>Result</Th>
            </tr>
          </THead>
          <TBody>
            {PAIRS.map(([fg, bg, min, use]) => {
              const r = contrast(colours[fg], colours[bg])
              return (
                <Tr key={`${fg}/${bg}`}>
                  <Td>{use}</Td>
                  <Td className="font-mono text-xs">{fg}</Td>
                  <Td className="font-mono text-xs">{bg}</Td>
                  <Td numeric>{r ? `${r.toFixed(2)}:1` : '…'}</Td>
                  <Td numeric>{min}:1</Td>
                  <Td>{r === null ? <Badge>Measuring</Badge> : r >= min ? <Badge tone="success">Pass</Badge> : <Badge tone="danger">Fail</Badge>}</Td>
                </Tr>
              )
            })}
          </TBody>
        </Table>
      </Section>

      <Section id="sg-type" title="Typography">
        <div className="space-y-3 rounded-lg border border-border bg-surface p-6">
          <p className="text-4xl font-heading font-semibold text-fg-heading">Heading 4xl: every decision better informed</p>
          <p className="text-3xl font-heading font-semibold text-fg-heading">Heading 3xl: page title</p>
          <p className="text-xl font-heading font-semibold text-fg-heading">Heading xl: section title</p>
          <p className="text-base font-heading font-semibold text-fg-heading">Heading base: card title</p>
          <p className="font-heading font-light text-fg">Josefin Sans light, for large display text</p>
          <p className="text-base text-fg">Body base. The market for cloud accounting software among small firms in India.</p>
          <p className="text-sm text-fg-muted">Body sm, muted. Secondary text and table cells.</p>
          <p className="text-xs text-fg-subtle">Body xs, subtle. Hints and captions.</p>
          <p className="text-sm">
            <a href="#sg-type">A text link</a> · <code>mono: TAM = firms × adoption × price</code> ·{' '}
            <span data-numeric>Tabular 1,234,567.89</span>
          </p>
          <div className="narrative max-w-prose">
            <p>
              <strong>Narrative block.</strong> Report text uses the <code>.narrative</code> class.
            </p>
            <ul>
              <li>
                Round bullets at level one
                <ul>
                  <li>Square bullets at level two</li>
                </ul>
              </li>
            </ul>
          </div>
        </div>
      </Section>

      <Section id="sg-buttons" title="Buttons">
        {(['primary', 'secondary', 'ghost', 'danger', 'link'] as const).map((v) => (
          <Row key={v} label={v}>
            <Button variant={v}>Default</Button>
            <Button variant={v} size="sm">
              Small
            </Button>
            <Button variant={v}>
              <Plus aria-hidden /> With icon
            </Button>
            <Button variant={v} disabled>
              Disabled
            </Button>
            <Button variant={v} loading>
              Loading
            </Button>
          </Row>
        ))}
        <Row label="Icon buttons">
          <IconButton label="More actions" icon={<MoreHorizontal />} />
          <IconButton label="Delete" icon={<Trash2 />} variant="secondary" />
          <IconButton label="Add" icon={<Plus />} variant="primary" size="sm" />
          <IconButton label="Disabled" icon={<Plus />} disabled />
        </Row>
      </Section>

      <Section id="sg-badges" title="Badges">
        <Row label="Tones">
          {TONES.map((t) => (
            <Badge key={t} tone={t}>
              {t}
            </Badge>
          ))}
        </Row>
        <Row label="Run status">
          {STATUSES.map((s) => (
            <StatusBadge key={s} status={s} />
          ))}
        </Row>
        <Row label="Evidence grade (filled) and source tier (outlined)">
          {['A', 'B', 'C', 'D', 'E'].map((g) => (
            <GradeBadge key={g} grade={g} />
          ))}
          {['A', 'B', 'C', 'D'].map((t) => (
            <TierBadge key={t} tier={t} />
          ))}
        </Row>
      </Section>

      <Section id="sg-forms" title="Form controls">
        <div className="grid gap-6 rounded-lg border border-border bg-surface p-6 md:grid-cols-2">
          <Field label="Question" hint="Ask in plain language." required aside="0 / 500">
            <Input placeholder="e.g. Cloud accounting software for small firms in India" />
          </Field>
          <Field label="Confidentiality" hint="Confidential runs use the local model and are slower.">
            <Select defaultValue="internal">
              <option value="public">Public</option>
              <option value="internal">Internal</option>
              <option value="confidential">Confidential</option>
            </Select>
          </Field>
          <Field label="Low" error="Base must be at least the low value.">
            <Input defaultValue="40" inputMode="decimal" />
          </Field>
          <Field label="Disabled">
            <Input defaultValue="Read only for viewers" disabled />
          </Field>
          <Field label="Rationale" hint="At least 10 characters." className="md:col-span-2">
            <Textarea defaultValue="Vendor survey reports 31% current cloud use." />
          </Field>
          <Row label="Choices">
            <Checkbox checked={checked} onCheckedChange={setChecked} label="Include niche codes" />
            <Checkbox checked="indeterminate" onCheckedChange={() => {}} label="Indeterminate" />
            <Checkbox checked={false} onCheckedChange={() => {}} label="Disabled" disabled />
            <Switch checked={on} onCheckedChange={setOn} label="Source enabled" />
            <Switch checked={false} onCheckedChange={() => {}} label="Disabled" disabled />
          </Row>
        </div>
      </Section>

      <Section id="sg-structure" title="Tabs, cards and tables">
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList aria-label="Estimate sections">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="calculation">Calculation</TabsTrigger>
            <TabsTrigger value="sources">Sources</TabsTrigger>
            <TabsTrigger value="activity" disabled>
              Activity
            </TabsTrigger>
          </TabsList>
          <TabsContent value="overview">
            <Card title="Card title" description="Optional description line" actions={<Button size="sm" variant="secondary">Action</Button>}>
              <p className="text-sm text-fg-muted">Card body. Cards use the hairline border and the smallest shadow.</p>
            </Card>
          </TabsContent>
          <TabsContent value="calculation">
            <p className="text-sm">Calculation panel.</p>
          </TabsContent>
          <TabsContent value="sources">
            <p className="text-sm">Sources panel.</p>
          </TabsContent>
        </Tabs>
        <Table caption="Source ledger (sample)">
          <THead>
            <tr>
              <Th>Figure</Th>
              <Th numeric>Value</Th>
              <Th>Tier</Th>
              <Th>Period</Th>
              <Th>Source</Th>
            </tr>
          </THead>
          <TBody>
            <Tr interactive>
              <Td>Firms with 10–49 employees</Td>
              <Td numeric>34,512</Td>
              <Td>
                <TierBadge tier="A" />
              </Td>
              <Td>2024</Td>
              <Td>MCA company register</Td>
            </Tr>
            <Tr interactive>
              <Td>Cloud adoption share</Td>
              <Td numeric>31%</Td>
              <Td>
                <TierBadge tier="C" />
              </Td>
              <Td>2025</Td>
              <Td>Vendor survey</Td>
            </Tr>
          </TBody>
        </Table>
      </Section>

      <Section id="sg-feedback" title="Feedback">
        <div className="grid gap-3 md:grid-cols-2">
          <Callout tone="info" title="Narrative is being regenerated">
            The figures above are current; the text will catch up.
          </Callout>
          <Callout tone="success" title="Assumption saved">
            Results were recalculated.
          </Callout>
          <Callout tone="warning" title="Methods disagree" action={<Button size="sm" variant="secondary">See inputs</Button>}>
            Mainly because of cloud adoption share.
          </Callout>
          <Callout tone="danger" title="Estimate failed">
            The official statistics source did not respond (<code>source_unavailable</code>).
          </Callout>
        </div>
        <Row label="Loading">
          <Spinner />
          <div className="w-64 space-y-2">
            <Skeleton />
            <Skeleton className="w-2/3" />
          </div>
        </Row>
        <div className="grid gap-3 md:grid-cols-2">
          <EmptyState icon={<Inbox />} title="No estimates yet" description="Ask a market question to get your first estimate." action={<Button>New estimate</Button>} />
          <ErrorState error={new ApiError(500, 'server_error', 'The server could not complete the request.', 'r-1234')} onRetry={() => {}} />
        </div>
      </Section>

      <Section id="sg-overlays" title="Overlays">
        <Row>
          <Button variant="secondary" onClick={() => setDialog(true)}>
            Open dialog
          </Button>
          <Button variant="secondary" onClick={() => setDrawer(true)}>
            Open drawer
          </Button>
          <Button variant="danger" onClick={() => setConfirm(true)}>
            Cancel estimate
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary">
                <Download aria-hidden /> Export
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuLabel>Download as</DropdownMenuLabel>
              <DropdownMenuItem>
                <FileSpreadsheet /> Excel workbook
              </DropdownMenuItem>
              <DropdownMenuItem disabled>
                <Download /> PDF report
              </DropdownMenuItem>
              <DropdownMenuItem>
                <FileJson /> Provenance JSON
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem tone="danger">
                <Trash2 /> Delete
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Popover>
            <PopoverTrigger asChild>
              <Button variant="ghost">Open popover</Button>
            </PopoverTrigger>
            <PopoverContent>
              <p className="font-semibold">Popover</p>
              <p className="text-fg-muted">For code search and other small panels.</p>
            </PopoverContent>
          </Popover>
          <Button variant="secondary" onClick={() => toast.success('Assumption saved', { description: 'Results were recalculated.' })}>
            Success toast
          </Button>
          <Button variant="secondary" onClick={() => toast.error('Export failed', { description: 'The PDF service is unavailable.', action: { label: 'Retry', onClick: () => {} } })}>
            Error toast
          </Button>
          <Tooltip content="Tooltips repeat information; never the only copy.">
            <IconButton label="About tooltips" icon={<Info />} />
          </Tooltip>
        </Row>
        <Dialog
          open={dialog}
          onOpenChange={setDialog}
          title="Add published figure"
          description="Record a figure from a published report to compare against."
          footer={
            <>
              <Button variant="secondary" onClick={() => setDialog(false)}>
                Cancel
              </Button>
              <Button onClick={() => setDialog(false)}>Save</Button>
            </>
          }
        >
          <Field label="Publisher">
            <Input />
          </Field>
        </Dialog>
        <Drawer open={drawer} onOpenChange={setDrawer} title="Fact details" description="Where this figure comes from.">
          <KeyValueList
            items={[
              { label: 'Value', value: <span data-numeric>34,512</span> },
              { label: 'Tier', value: <TierBadge tier="A" /> },
              { label: 'Period', value: '2024' },
              { label: 'Source', value: 'MCA company register' },
            ]}
          />
        </Drawer>
        <ConfirmDialog
          open={confirm}
          onOpenChange={setConfirm}
          title="Cancel this estimate?"
          description="The run stops and cannot be resumed. Results so far are discarded."
          confirmLabel="Cancel estimate"
          cancelLabel="Keep running"
          tone="danger"
          onConfirm={() => setConfirm(false)}
        />
      </Section>

      <Section id="sg-data" title="Data display">
        <Row label="Money">
          <Money value="158600000" currency="USD" />
          <Money value="1320000000" currency="INR" />
          <RangeValue range={RESULTS[0].range} currency="USD" />
        </Row>
        <ul className="grid gap-4 md:grid-cols-3" aria-label="Sample metric cards">
          {RESULTS.map((r) => (
            <li key={r.measure}>
              <MetricCard
                title={r.measure}
                range={r.range}
                currency={r.currency}
                grade={r.grade}
                period="2025"
                releaseDate="12 Mar 2026"
                horizon={r.horizon_years ? `${r.horizon_years}-year horizon` : undefined}
                divergence={r.divergence_flag ? { driver: r.divergence_driver } : null}
              />
            </li>
          ))}
        </ul>
        <RangeChart results={RESULTS} />
        <div className="grid gap-6 md:grid-cols-2">
          <Card title="Stepper">
            <Stepper
              aria-label="Progress"
              steps={[
                { id: '1', label: 'Understand the question', status: 'succeeded', detail: 'geographies: 1 · 09:05' },
                { id: '2', label: 'Propose industry codes', status: 'succeeded' },
                { id: '3', label: 'Gather evidence', status: 'running', detail: 'facts: 12' },
                { id: '4', label: 'Fetch official statistics', status: 'failed', detail: 'source_unavailable' },
                { id: '5', label: 'Plan methods', status: 'skipped' },
                { id: '6', label: 'Write report', status: 'pending' },
              ]}
            />
          </Card>
          <Card title="Key–value list">
            <KeyValueList
              items={[
                { label: 'Owner', value: 'Analyst' },
                { label: 'Created', value: '10 Dec 2026, 09:05' },
                { label: 'Revision', value: '3' },
                { label: 'Confidentiality', value: <Badge tone="warning">Confidential</Badge> },
              ]}
            />
          </Card>
        </div>
      </Section>

      <Section id="sg-brand" title="Brand">
        <Row label="Horizontal lockup: sm (minimum), md, lg">
          <Logo variant="horizontal" size="sm" />
          <Logo variant="horizontal" size="md" />
          <Logo variant="horizontal" size="lg" />
        </Row>
        <Row label="Vertical lockup and mark">
          <Logo variant="vertical" size="sm" />
          <Logo variant="mark" size="sm" />
          <Logo variant="mark" size="md" />
          <Logo variant="mark" size="lg" />
        </Row>
        <Row label="Accent rule">
          <AccentRule />
        </Row>
        <div className="rounded-lg bg-surface-inverse p-6 text-fg-inverse">
          <p className="font-heading text-2xl font-light">Every decision better informed</p>
          <p className="text-sm">Inverse surface (navy) with inverse text.</p>
        </div>
      </Section>
    </div>
  )
}
