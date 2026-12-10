# UI/UX reform: Preferred Square theme

How we move the TamSquare web app onto the Preferred Square brand. We rebuild it on one theme file and restructure the shell and pages for the work already built (build plan Phase 3) and the work coming next (Phase 4 onward).

**Status:** approved plan, not started. Work through the phases in order; each one ends green on `typecheck`, `lint` and `test`.

---

## 1. Why

The app works, but its styling can't be maintained and doesn't follow the brand:

| Problem | Where |
|---|---|
| 216 hardcoded Tailwind palette classes (slate, gray, blue, red and others) | Every feature component |
| 6 raw hex colours | `src/features/estimates/components/RangeChart.tsx` |
| Two "primary" colours: `slate-900` in the kit, `blue-700` in hand-written buttons | `components/ui/Button.tsx` vs `AuditPage`, `AssumptionEditor`, `SamSomSettings`, `PublishedFigureForm` |
| Two neutral scales: `slate-*` in some files, `gray-*` in others | Kit and list pages vs detail-page components |
| About 40 bare `border` classes, which Tailwind v4 draws in `currentColor`, so they come out dark | `AuditPage`, `SourcesPage`, `AssumptionEditor`, `SamSomSettings`, `PublishedFigureForm`, and others |
| Four hand-rolled Radix dialogs that bypass `ui/Dialog` and `ui/Drawer` | `SourcesPage`, `EstimateDetailPage`, `AssumptionEditor`, `FactDrawer` |
| Two different `GradeBadge` components | `StatusBadge.tsx`, `badges.tsx` |
| No shared Input, Select, Table or Tabs | Three different input styles across the forms |
| `prose` used, but the typography plugin isn't installed | `Narrative.tsx` |
| `cn()` can't resolve conflicting classes | `components/ui/cn.ts` |
| Inter declared but never loaded; stock Vite favicon; no manifest | `index.css`, `public/` |

**Goal:** every colour, font, size, radius, shadow, motion and z-index value lives in **one file**, `src/theme/theme.css`. Changing the theme later means editing that file only.

## 2. Decisions

- **Light theme only.** No dark mode. Tokens are still semantic, so a later theme change stays a one-file job.
- **Typography:** Josefin Sans for headings and navigation; a Helvetica stack for body text, data, tables and forms. Numbers use tabular figures.
- **App shell:** a collapsible left sidebar and a slim white top bar.
- **The stack doesn't change:** React 19, Vite 8, Tailwind v4.3 (configured in CSS with `@theme`), the unified `radix-ui` package, lucide-react, sonner, Recharts 3, React Hook Form + Zod, TanStack Query.

## 3. Constraints

### 3.1 Content Security Policy (`docs/security.md`)

The policy is `style-src 'self'; img-src 'self' data:; connect-src 'self'`. That means:
- no Google Fonts or other CDN; fonts are self-hosted through `@fontsource` and bundled by Vite;
- no inline `style={{}}`;
- images and logos are bundled assets.

### 3.2 Tests

Unit tests find elements by role, label and text, never by class name. Keep accessible names and visible copy exactly as they are. These strings are relied on:
- "Sign in to TamSquare"
- "TAM USD 158.6M", "Grade B"
- "No estimates yet", "Try again", "Load more"
- "Edit cloud adoption share", "Save", "Reload"
- the labels Low, Base, High, Rationale, Question and Confidentiality
- `role=status` while auth is loading

The 7 existing unit suites must pass **unmodified** after every phase.

### 3.3 Brand rules the UI must follow (from the Preferred Square brand guidelines)

- **Logo:** never recolour, stretch, rotate, flip, fade or add effects to it. Keep clear space around it. Never use it so small that "Preferred Square" can't be read. The horizontal logo is the primary version and the vertical one is secondary.
- **Headings:** sentence case. A short magenta rule sits under page titles; this is the brand's signature.
- **Tables:** header row filled `#266B78` with white bold text; body rows have no fill; rows are separated by 1px `#D9D9D9` lines.
- **Charts:**
  - keep only the horizontal axis;
  - no gridlines;
  - legend on the right;
  - data labels inside the bars;
  - series colours in the brand doughnut order: navy, petrol, teal, aqua, magenta, lemon.
- **Shapes:** no borders, minimal effects, and text sits inside the shape.
- **Icons:** line icons only, dark on light backgrounds and white on dark. Lucide fits.
- **Bullets and numbering:** round bullets for the first level, square for the second.

### 3.4 Contrast (WCAG AA: 4.5:1 for normal text, 3:1 for large text and graphics)

| Colour | Contrast on white | Allowed use |
|---|---|---|
| Green `#25635C` | 6.9:1 | Any |
| Petrol `#266B78` | 6.1:1 | Any |
| Navy `#05304D` | 13:1 or more | Any |
| Magenta `#F11576` | 4.1:1 | Accent rules and large text only, never small text |
| Aqua `#01C6B2` | 2.1:1 | Fills and decoration only |
| Teal `#2BB3A0` | 2.6:1 | Fills only; text on these fills must be dark |

---

## 4. Theme architecture

### 4.1 Files

```
src/theme/
  theme.css   ← the ONLY file containing colour, font, size, radius, shadow, motion or z-index values
  tokens.ts   ← typed token NAMES only (chart series order, grade/tier → token maps). No values.
  brand.ts    ← product name, tagline, logo asset imports. Swap logos here.
src/assets/brand/
  logo-horizontal.png  logo-vertical.png  logomark-512.png  logomark-192.png
  (+ SVG and reversed/white versions once the brand team supplies them)
```

`src/app/index.css` is reduced to:

```css
@import 'tailwindcss';
@import '../theme/theme.css';
```

### 4.2 The three layers of `theme.css`

**Layer 1: brand primitives.** These are plain `:root` variables. They are the only raw colour values in the codebase, and they don't generate utility classes, so nothing outside the theme can use them directly.

| Variable | Value | Brand role |
|---|---|---|
| `--ps-green` | `#25635C` | Primary colour, used in every application |
| `--ps-aqua` | `#01C6B2` | Primary |
| `--ps-mint` | `#D0F7F0` | Primary |
| `--ps-navy` | `#05304D` | Primary |
| `--ps-magenta` | `#F11576` | Primary (accent) |
| `--ps-lemon` | `#F9F5AA` | Primary |
| `--ps-petrol` | `#266B78` | Secondary (headings, table headers) |
| `--ps-teal` | `#2BB3A0` | Secondary |
| `--ps-mint-2` | `#BEF4EA` | Secondary |
| `--ps-grey` | `#CCCCCC` | Secondary |
| `--ps-hairline` | `#D9D9D9` | Table and divider lines |
| `--ps-white` / `--ps-black` | `#FFFFFF` / `#000000` | Secondary |
| `--fn-danger` | `#B42318` | **Functional, not brand.** Errors and destructive actions; magenta fails contrast for small text |
| `--fn-warning-fg` | `#6B5B00` | **Functional, not brand.** Text on lemon |

Hover and pressed shades are made with `color-mix(in oklab, …)` from these values, never as new hex values.

**Layer 2: semantic tokens.** These are defined in `@theme` and map to the primitives. They are the **only** utility classes the app uses.

| Group | Tokens (Tailwind class examples) | Maps to |
|---|---|---|
| Surfaces | `bg-surface`, `bg-surface-muted`, `bg-surface-brand`, `bg-surface-inverse` | white, a near-white tint, mint, navy |
| Text | `text-fg`, `text-fg-muted`, `text-fg-subtle`, `text-fg-inverse`, `text-fg-heading`, `text-link` | near-black, muted greys, white, petrol, petrol |
| Borders | `border-border`, `border-border-strong` | hairline, grey |
| Actions | `bg-primary`, `bg-primary-hover`, `text-on-primary`, `bg-accent`, `ring-focus` | green, darker green (`color-mix`), white, magenta, petrol |
| Status | `{success,warning,danger,info}-{bg,fg,border}` | mint/green, lemon/warning-fg, danger, mint-2/petrol |
| Grade (filled badges) | `grade-a` … `grade-d` | success, info, warning, danger |
| Tier (outline badges) | `tier-a` … `tier-d` | the same ramp, drawn as an outline so tier is never confused with grade |
| Charts | `chart-1` … `chart-6`, `chart-range`, `chart-base` | navy, petrol, teal, aqua, magenta, lemon; teal; navy |
| Tables | `table-header`, `table-header-fg` | petrol, white |

**Layer 3: other scales and base styles.**

- **Fonts:**
  - `--font-heading`: Josefin Sans, self-hosted at weights 300, 400 and 600 through `@fontsource/josefin-sans`, which `theme.css` imports.
  - `--font-sans`: `"Helvetica Neue", Helvetica, Arial, "Liberation Sans", sans-serif`. Helvetica is licensed and not bundled; on Windows this falls back to Arial.
  - `--font-mono`: a system monospace stack, used for industry codes and formulas.
- **Type scale and weights:** headings use weight 600 by default, because the brand guide's own slide titles are bold. Change it in one line.
- **Radius:**

  | Token | Size | Used for |
  |---|---|---|
  | `sm` | 4px | Inputs, badges |
  | `md` | 8px | Buttons |
  | `lg` | 12px | Cards |
  | `xl` | 16px | Feature tiles, which follow the guide's rounded value tiles |

- **Shadow:** keep it minimal, because the guide asks for minimal shape effects. Use `xs` for cards and `lg` for dialogs and drawers only.
- **Motion:** `fast` 120ms, `base` 200ms, and one easing curve. Everything collapses to 0 under `prefers-reduced-motion`.
- **z-index layers:** `dropdown`, `sticky`, `drawer`, `dialog`, `toast`.
- **Layout sizes:**

  | Token | Value |
  |---|---|
  | `--sidebar-w` | 248px |
  | `--sidebar-w-collapsed` | 64px |
  | `--topbar-h` | 56px |
  | `--content-max` | 1280px |

  Dialog and drawer widths are also tokens. They replace today's `w-[90vw]` and `w-[min(…)]` arbitrary values.
- **`@layer base`:**
  - `body` uses `font-sans`, `text-fg` and `bg-surface-muted`.
  - `h1` to `h4` use `font-heading` and `text-fg-heading`.
  - Links use `text-link` and are underlined on hover.
  - A global `:focus-visible` ring uses `ring-focus` with a 2px offset.
  - Also styled here: `::selection`, scrollbars, `tabular-nums` on data elements, and a `.narrative` prose block that replaces the `prose` class, which does nothing today.

**Phase 5 switch:** add `--color-*: initial;` at the top of `@theme`. This removes Tailwind's default palette, so any leftover `bg-blue-700` simply generates no CSS. The theme is then enforced by construction.

### 4.3 Sketch

```css
/* src/theme/theme.css – illustrative excerpt */
@import '@fontsource/josefin-sans/300.css';
@import '@fontsource/josefin-sans/400.css';
@import '@fontsource/josefin-sans/600.css';

:root {
  --ps-green: #25635c;
  --ps-petrol: #266b78;
  --ps-navy: #05304d;
  --ps-magenta: #f11576;
  --ps-mint: #d0f7f0;
  --ps-hairline: #d9d9d9;
  /* … */
}

@theme {
  /* --color-*: initial;   ← enabled in Phase 5 */
  --color-surface: var(--ps-white);
  --color-surface-brand: var(--ps-mint);
  --color-fg-heading: var(--ps-petrol);
  --color-border: var(--ps-hairline);
  --color-primary: var(--ps-green);
  --color-primary-hover: color-mix(in oklab, var(--ps-green) 82%, var(--ps-navy));
  --color-accent: var(--ps-magenta);
  --color-chart-1: var(--ps-navy);
  /* … */
  --font-heading: 'Josefin Sans', var(--font-sans-stack);
  --radius-lg: 0.75rem;
}

@layer base {
  h1, h2, h3, h4 { font-family: var(--font-heading); color: var(--color-fg-heading); }
}
```

### 4.4 Places outside CSS that need theme values

These still read from the single source:

- **Recharts:** pass colours as CSS variable strings, such as `` fill={`var(--color-${chartSeries[0]})`} ``. SVG presentation attributes resolve `var()`. `tokens.ts` holds only the names.
- **Sonner:** `<Toaster>` drops `richColors` and is styled with `toastOptions.classNames` using token classes.
- **`<meta name="theme-color">` and `manifest.webmanifest`:** a small Vite plugin, `vite/brand-meta.ts`, reads `--ps-navy` from `theme.css` at build time, injects the meta tag and writes the manifest. No colour is duplicated.

### 4.5 Enforcement

`scripts/check-theme.mjs` runs as `npm run lint:theme` and is chained into `npm run lint`. It fails on any of these outside `src/theme/`:

- hex colours, or `rgb(`, `hsl(` or `oklch(`;
- arbitrary colour or size classes such as `-[#…]` or `-[…px]`;
- `style={{`;
- Tailwind default palette classes, matched by `\b(bg|text|border|ring|fill|stroke|divide|outline|from|via|to)-(slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b`.

In Phase 1 the palette rule only reports, with a baseline count. It becomes blocking in Phase 5.

### 4.6 Class utilities

- Rewrite `cn()` as `clsx` plus `tailwind-merge`, using `extendTailwindMerge` registered with our custom token names, so that `text-fg` isn't treated as a font-size class.
- Use `class-variance-authority` (`cva`) for component variants.

---

## 5. Target folder structure

```
src/
  theme/            theme.css · tokens.ts · brand.ts
  assets/brand/     logo files
  components/
    ui/             Button, IconButton, Input, Textarea, Select, Checkbox, Switch,
                    Field (+ Label / Hint / Error), Badge, Card, Dialog, ConfirmDialog, Drawer,
                    Tabs, Table, Tooltip, DropdownMenu, Popover, Skeleton, Spinner,
                    EmptyState, ErrorState, Callout, Toaster, cn
    layout/         AppShell, Sidebar, TopBar, PageHeader, Breadcrumbs, Section
    brand/          Logo (horizontal | vertical | mark; enforces minimum size and clear space), AccentRule
    data/           Money, RangeValue, MetricCard, GradeBadge, TierBadge, StatusBadge,
                    KeyValueList, Stepper, charts/ (RangeChart + chart helpers)
  app/              index.css, App, providers, router, ErrorPage, NotFoundPage
  dev/              StyleguidePage   (route /_styleguide; dev builds and admins only)
  features/…        same feature folders as today; they use the kit and make no raw styling decisions
```

Domain badges (grade, tier, status) and data display components live in `components/data/`, so the Excel add-in task pane can reuse them.

**Rule for feature code:** features compose kit components and use semantic token classes for layout only, such as spacing, grid and flex. A feature that needs a new visual treatment adds a variant to the kit; it doesn't add classes locally.

---

## 6. Phases

### Phase 0: Baseline and assets (about 0.5 day)

- Add the supplied brand images to `src/assets/brand/`: the logomark at 512 and 192, the vertical logo and the horizontal logo. Ask the brand team for SVG and reversed (white-on-dark) versions.
- Add dependencies: `@fontsource/josefin-sans`, `clsx`, `tailwind-merge`, `class-variance-authority`, and `@axe-core/playwright` as a dev dependency.
- Add `playwright.config.ts`. The `test:e2e` script and Playwright dependency exist, but there is no config yet.
- Capture baseline screenshots and Lighthouse accessibility scores for login, the estimate list, new estimate, estimate detail, sources and audit.

**Status: done (2026-12-10).**

- **Logos** are in `src/assets/brand/`: `logomark-512.png`, `logomark-192.png`, `logo-vertical.png` and `logo-horizontal.png`. We still need SVG and reversed versions from the brand team.
- **Dependencies** are installed and `playwright.config.ts` is added.
- **Running the tests:**
  - `npm run test:e2e` runs the regular end-to-end tests, which are written from Phase 6.
  - `npm run test:e2e:baseline` re-captures the "before" pages.
  - Both mock `/api/v1` in the browser (`tests/e2e/fixtures/mockApi.ts`), so neither needs the Django backend.
- **Baseline captured** in `tests/e2e/baseline/`: screenshots of 8 pages, namely login, estimate list, new estimate, completed estimate, estimate awaiting code confirmation, sources, audit and not found.
- **Accessibility baseline:** axe (WCAG 2.1 A and AA) finds 5 failing elements, recorded in `a11y.json`:
  - The estimate awaiting code confirmation has 2 elements with too little colour contrast.
  - The sources page has 3 elements whose accessible name doesn't contain their visible label.

  Phases 4 and 6 must clear these.
- **Lighthouse is postponed to Phase 6.** It can't use the browser-side API mocks, so it has to run against the real backend. axe is the engine Lighthouse uses for its accessibility audit, so `a11y.json` is the accessibility baseline until then.

### Phase 1: Theme foundation (about 1 day)

- Write `src/theme/theme.css` (all three layers), `tokens.ts` and `brand.ts`, and reduce `index.css` to its two imports.
- Self-host Josefin Sans through fontsource, and remove the Inter reference that never loads.
- Add `scripts/check-theme.mjs`, with the palette rule in report-only mode.
- Add the `brand-meta` Vite plugin.
- Replace `public/favicon.svg` with icons made from the logomark: favicon, 192, 512 and apple-touch.
- Add `manifest.webmanifest` with the name "TamSquare · Preferred Square".
- **Done when:** the app renders as before apart from fonts and page colours, and `typecheck`, `lint` and `test` pass.

### Phase 2: Component kit on tokens (about 2–3 days)

- Rebuild every `components/ui` primitive on semantic tokens with `cva` variants:
  - **Button:** `primary` (green), `secondary` (petrol outline), `ghost`, `danger` and `link`; sizes `sm` and `md`; a `loading` state.
  - **Badge:** tones `neutral`, `info`, `success`, `warning`, `danger` and `brand`.
- Add the missing primitives:
  - **Form controls:** Input, Textarea, Select, Checkbox, Switch, Field.
  - **Structure:** Tabs; Table, with the brand header row and hairlines.
  - **Overlays:** Tooltip, Popover, DropdownMenu, ConfirmDialog.
  - **Feedback:** Skeleton, Callout.

  Every interactive primitive wraps Radix, which gives keyboard support and focus management.
- Build `components/data`:
  - **`Money` and `RangeValue`:** use decimal.js and tabular figures, and take a currency, so the INR view is ready.
  - **`MetricCard`:** a large base value, the low–high range, grade, data period, release date, a SOM horizon slot, and a divergence callout that names the driving input.
  - **`GradeBadge`:** one component, replacing both current versions.
  - **`TierBadge`, `StatusBadge` and `KeyValueList`.**
  - **`Stepper`.**
  - **`RangeChart`:** follows the brand chart rules and takes its colours from tokens.
- Build `components/brand`: `Logo` and `AccentRule`.
- Add the **`/_styleguide`** page. It shows every token swatch with its contrast ratio, the type scale, and every component in each state: default, hover, focus, disabled, loading and error. This page is the visual contract and stands in for Storybook.
- Add unit tests for the kit: roles, keyboard behaviour and variant rendering.

### Phase 3: App shell, brand surfaces and global states (about 1.5 days)

**AppShell:**
- **Top bar:** white, `--topbar-h` high. It shows:
  - the full-colour horizontal logo, at no less than the minimum legible size and with its clear space;
  - a divider, then the product name "TamSquare" in Josefin;
  - on the right, the user menu (DropdownMenu with display name, roles and Sign out).
- **Sidebar:**
  - White, collapsible; the collapsed state is saved in `localStorage`.
  - Items: Estimates, New estimate (only with `estimate.create`), Sources, and an Admin group containing Audit (Templates comes later).
  - The active item gets a mint background and a magenta left bar. Icons are line icons in `fg`.
  - Below the `lg` breakpoint the sidebar becomes a Radix Dialog sheet.
- A skip-to-content link.

**PageHeader:** breadcrumbs, a sentence-case H1 with the magenta accent rule, an optional description, and an actions slot.

**Login:**
- Two panels: a navy brand panel (`surface-inverse`) with the logomark and the tagline "Every decision better informed", and the form on white.
- Keep the heading "Sign in to TamSquare".
- Reserve a slot for the future "Sign in with Microsoft" button (Entra SSO).

**Global states:**
- `ErrorPage` as the router's `errorElement`.
- A branded `NotFoundPage`, replacing the bare paragraph.
- The Suspense fallback becomes a skeleton.
- The `ProtectedRoute` loading state keeps `role=status`.

**Toasts:** restyle Sonner with tokens.

### Phase 4: Feature migration and page restructure (about 4–5 days)

Each workstream below is independent and can run in parallel. In every one, remove all palette classes, bare borders and hand-rolled dialogs, and use only kit components.

1. **Estimate list** (`EstimateListPage`)
   - PageHeader with a primary "New estimate" action.
   - Filter bar: search Input, status Select, and a "Mine only" Switch.
   - A responsive table with columns for the question, headline TAM (`Money` and `GradeBadge`), status, owner and created date.
   - Skeleton rows while loading; branded EmptyState and ErrorState; keep "Load more".

2. **New estimate** (`NewEstimatePage`, `QuestionForm`)
   - A centred composer card with the tagline.
   - Example-question chips.
   - The confidentiality Select, with a hint that confidential estimates run on the local model and take longer.
   - The character counter.
   - Enter sends and Shift+Enter adds a new line, as today; accessible names stay the same.

3. **Estimate detail** (`EstimateDetailPage`), restructured.
   - **Sticky header:** breadcrumbs, the question as the H1, StatusBadge, a confidentiality badge, and a meta line (owner, created date, revision). Actions are ExportMenu and Cancel, which goes through ConfirmDialog.
   - **The body depends on the estimate's status:**

     | Status | What the page shows |
     |---|---|
     | `queued`, `parsing`, `running` | **ProgressTimeline**, rebuilt on Stepper: the 10 pipeline steps, a one-line summary of each step's SSE `detail`, an elapsed timer, a note that runs can take several minutes, and a connection indicator (Live, Reconnecting or Polling). The SSE logic in `useEstimateEvents.ts` is unchanged. |
     | `awaiting_confirmation` | **CodeConfirmation**, on the kit Table. Confidence shows as a bar with a label; "niche" is a Switch; code search is a Popover combobox; the confirm bar is sticky. |
     | `failed`, `cancelled` | A **Callout** that maps `error_code` to a plain-language message, plus a "Start a new estimate" action. |
     | `completed` | **Tabs**, with the selected tab kept in `?tab=`, so the MCP server and the Excel add-in can deep-link to it (see below). |

   - **Tabs on a completed estimate:**
     - **Overview:** TAM, SAM and SOM `MetricCard`s; RangeChart; Narrative (`.narrative` style; `data-ref` figures styled as links with a TierBadge beside them); PublishedComparison, where tier D figures are labelled "cross-check only".
     - **Calculation:** MethodTree as an accessible tree with indentation guides; method cards show weight, grade and status; formulas sit in a monospace chip.
     - **Assumptions:** AssumptionEditor (inline Field editing; the 412 version conflict moves to ConfirmDialog) and SamSomSettings, both for editors only. A toast confirms each recalculation, and a "narrative is out of date" Callout appears while the narrative is stale.
     - **Sources (new):** a source ledger table built from the fact inputs in the method tree. Columns: figure, value, tier, period, release date, source and licence. Each row opens the FactDrawer. This makes every figure traceable to its source with no new endpoint.
     - **Activity:** the log of completed steps, with timestamps and details.
   - **FactDrawer:** moves onto `ui/Drawer`. It shows a KeyValueList, a quote block for extracted evidence, and the snapshot download with its SHA-256.

4. **Exports** (`ExportMenu`): a DropdownMenu with Excel, PDF and Provenance JSON. Each job gets a status row (Badge, a spinner while polling, then a Download button). When the PDF export returns 503, show a Callout saying PDF isn't available yet.

5. **Published figures** (`PublishedFigureForm`): a two-column Field grid inside a Dialog. Keep the existing mapping of server 400 errors onto fields.

6. **Sources** (`SourcesPage`): the kit Table. Show health as a dot and a label (ok, degraded or down), so colour is never the only signal. Admins get an enable Switch; disabling goes through ConfirmDialog.

7. **Audit** (`AuditPage`): a filter bar, the kit Table, an expandable JSON diff in a monospace code block, and cursor pagination.

### Phase 5: Enforcement and cleanup (about 0.5 day)

- Enable `--color-*: initial` and the equivalent font reset in `theme.css`.
- Make `lint:theme` blocking: zero palette classes, hex values, inline styles or arbitrary size values outside `src/theme/`. Add it to CI.
- Delete dead code: the duplicate `GradeBadge` and `badges.tsx`, the hand-rolled dialogs, and the old `cn.ts`.
- Document the theme architecture in `docs/architecture.md` §6 and `docs/file_structure.md`, and add a "UI reform" line under Phase 3 in `docs/build_plan.md`.

### Phase 6: Accessibility and visual QA (about 1.5 days)

This phase meets the Phase 3 gate.

- Playwright end-to-end tests for the build-plan flows: sign in, create an estimate, confirm codes, edit an assumption, export to Excel, and open a fact's source.
- `@axe-core/playwright` checks on every main page.
- Playwright `toHaveScreenshot` baselines for every page and for the styleguide.
- Lighthouse accessibility of **90 or more** on login, the estimate list, new estimate, estimate detail and sources.
- A manual keyboard pass through dialogs, the drawer, tabs, the method tree, the sidebar and menus.
- Check the contrast table on the styleguide page.

### Phase 7: Readiness for upcoming features (built alongside later build-plan phases)

- **Excel add-in (build-plan Phase 4):**
  - The task pane imports `src/theme/theme.css` and `src/components/{ui,data}` through a path alias. Promote them to a `packages/ui` workspace only if a second bundle needs them.
  - Add a `[data-density="compact"]` override in `theme.css` for the roughly 320px pane. It changes spacing and type size only, not colours.
- **Templates admin page** under Admin in the sidebar.
- **Published-figures library page**, using the existing `GET published-figures`.
- **INR view:** a currency toggle in the PageHeader actions, backed by `Money`.
- **Entra SSO:** fill the reserved slot on the login page.
- **MCP deep links:** stable `/estimates/:id?tab=…` URLs, which Phase 4 already provides.
- **Evaluation report page,** once the API exposes `/evaluation/runs`.

---

## 7. Files affected

| Action | Files |
|---|---|
| New | `src/theme/{theme.css,tokens.ts,brand.ts}`, `src/assets/brand/*`, `src/components/{layout,brand,data}/*`, the new `src/components/ui/*` primitives, `src/dev/StyleguidePage.tsx`, `scripts/check-theme.mjs`, `vite/brand-meta.ts`, `playwright.config.ts`, `tests/e2e/*` |
| Rewritten | `src/app/index.css`; `src/app/Layout.tsx`, which becomes `components/layout/AppShell`; `src/app/router.tsx` (errorElement, styleguide route, `?tab=`); `src/app/providers.tsx` (Toaster); `src/components/ui/*`; `index.html`; the icons in `public/` |
| Migrated in Phase 4 | Every file in `src/features/**/components` and `src/features/**/pages`. The heaviest are `CodeConfirmation`, `MethodTree`, `AssumptionEditor`, `EstimateDetailPage`, `FactDrawer` and `RangeChart`. |
| Reused unchanged | `src/api/*`, `src/auth/*`, `src/lib/{decimal,format}.ts`, `useEstimateEvents.ts`, `useUpdateAssumption.ts`, `schemas.ts`, `queryKeys.ts` |

## 8. Verification

Run only what each phase touches.

- `npm run typecheck`, `npm run lint` (which includes `lint:theme`), `npm test` and `npm run build`. The existing unit suites must pass unmodified; that shows copy and accessible names were kept.
- **From Phase 2:** open `/_styleguide` under `npm run dev` and check the tokens and component states by eye.
- **Phase 4:** walk through every page against the Django backend (`127.0.0.1:8000`, through the Vite proxy) using a seeded, completed estimate.
- **Phase 6:** `npm run test:e2e` (with axe and screenshots), plus Lighthouse against `npm run preview`.

## 9. Changing the theme later

| To change | Edit |
|---|---|
| Any colour | One primitive or semantic token in `src/theme/theme.css` |
| Fonts, type scale or heading weight | `src/theme/theme.css` |
| Corner radius, shadows, motion, layout widths | `src/theme/theme.css` |
| Logo, product name or tagline | `src/theme/brand.ts` and `src/assets/brand/` |
| Chart series order | `src/theme/tokens.ts` (names only) |

Nothing else in `src/` contains a visual value. The `lint:theme` check and the Phase 5 palette reset keep it that way.
