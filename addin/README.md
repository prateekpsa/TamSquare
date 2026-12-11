# TamSquare Excel add-in

Phase 4 of `docs/build_plan.md`. This is an Office.js add-in with a **shared runtime**: the custom
functions and the React task pane run in one JavaScript runtime (`taskpane.html`), so they share the
in-memory sign-in. It provides:

| Function | Returns |
| --- | --- |
| `=TAM.ESTIMATE(question, [geography], [year])` | Streams `Calculating…`, then the status (`Calculating… (running)`, `Confirm codes in the TamSquare pane`), then the base TAM as a number |
| `=TAM.RANGE(estimate_id, [measure])` | A spilled 1×3 range: low, base, high (`measure` is `TAM` (default), `SAM` or `SOM`) |
| `=TAM.SOURCE(estimate_id)` | A spilled table: header `Label, Value, Tier, URL`, then up to 10 sources |

Failures show `#ERROR <code>: <message>` text using the API error code (for example
`#ERROR rate_limited: …`). When you are not signed in, cells show `Sign in via the TamSquare pane`.
`TAM.ESTIMATE` resumes by itself after sign-in. Use **Refresh TAM cells** (the circular-arrow button
in the pane header) to recalculate `TAM.RANGE` and `TAM.SOURCE`.

The task pane has the sign-in form, **Codes to confirm** (estimates that a `TAM.ESTIMATE` cell is
waiting on; the pane opens itself when one appears), code confirmation (proposed mappings, niche
toggle, code search, confirm), **Sources for the selected cell** (results, sources with tier badges
and links; an estimate that is still queued or running is checked again every 5 seconds, and a failed
one shows the reason), a link to the web app (`http://localhost:5173/estimates/{id}`), and sign-out.

### Look and feel

- One hand-written stylesheet, `src/taskpane/taskpane.css`, shared by the pane and `help.html`. No
  component library: Fluent UI v9 injects styles at runtime, which the CSP (`style-src 'self'`)
  blocks. The stylesheet avoids `color-mix()`, CSS nesting and container queries for older Excel
  WebViews; the brand tokens from `frontend/src/theme/theme.css` are precomputed as hex.
- Brand: navy header with the logomark, Josefin Sans headings (self-hosted from `assets/fonts/`,
  SIL Open Font License, see `OFL-josefin-sans.txt`), Segoe UI body text.
- Light and dark: `src/taskpane/theme.ts` sets `<html data-theme>` from Excel's theme
  (`Office.context.officeTheme`) when the host reports it, else from `prefers-color-scheme`.
  Windows high-contrast (`forced-colors`) and `prefers-reduced-motion` are handled in the stylesheet.
- The results table keeps table semantics but lays each measure out as a block, so nothing scrolls
  sideways in a 300px pane.
- Ribbon icons (`assets/icon-*.png`) are the brand logomark (`frontend/src/assets/brand/logomark-512.png`)
  resized with a high-quality downscale.

## Layout

```
addin/
├── manifest.xml              # Shared runtime, namespace TAM, task pane button, ReadWriteDocument
├── webpack.config.js         # ts-loader + custom-functions-metadata-plugin + dev certs
├── csp.js                    # CSP and security headers for the add-in host (meta tag, dev server)
├── tsconfig.json             # Type-check for src and tests
├── tsconfig.build.json       # Used by webpack (src only)
├── vitest.config.mts
├── assets/                   # Ribbon icons, logomark, help.html, fonts/ (Josefin Sans woff2 + licence)
├── src/
│   ├── config.ts             # API_BASE, web app base, poll interval
│   ├── api/                  # client.ts (bearer, refresh-on-401, envelopes), estimates.ts, errors.ts, types.ts
│   ├── auth/session.ts       # In-memory token store: signIn, refreshSession, signOut
│   ├── functions/            # functions.ts (TAM.*), idempotency.ts; functions.json is generated into dist/
│   ├── office/host.ts        # Office.js wrappers (show pane, open links, selected cell)
│   ├── shared/estimateRegistry.ts  # Cell → estimate id, estimates awaiting confirmation (memory only)
│   └── taskpane/             # taskpane.html/.css, index.tsx, App, SignIn, SourcesPane, CodeConfirmation,
│                             # format.ts (display helpers), errors.ts, icons.tsx, theme.ts (light/dark)
└── tests/                    # vitest: functions, session and task pane tests with a mocked API
```

The pane does not import `frontend/src/components/ui` yet; the frontend is being restructured.

## Scripts

| Script | What it does |
| --- | --- |
| `npm run build` | Production build to `dist/` (also generates `dist/functions.json`) |
| `npm run build:dev` | Development build |
| `npm run dev-server` | Serves `dist` content at **https://localhost:3000** with the dev certificate |
| `npm start` | Starts the dev server and sideloads into Excel desktop (`office-addin-debugging`) |
| `npm run start:web -- --document <workbook URL>` | Starts the dev server and sideloads into Excel on the web |
| `npm run stop` | Stops debugging and removes the sideloaded add-in |
| `npm test` | Unit tests (vitest) |
| `npm run typecheck` | `tsc --noEmit` over src and tests |
| `npm run validate` | `office-addin-manifest validate manifest.xml` (calls Microsoft's validation service, needs network) |
| `npm run certs:install` / `certs:verify` / `certs:uninstall` | Manage the localhost dev certificate |

## Configuration (build time)

| Variable | Default | Purpose |
| --- | --- | --- |
| `TAMSQUARE_API_BASE` | `http://127.0.0.1:8000` | API origin; calls go to `{API_BASE}/api/v1`. Also added to the page's CSP `connect-src`. |
| `TAMSQUARE_WEB_APP` | `http://localhost:5173` | Web app origin for "Open in the web app" links |
| `ADDIN_PUBLIC_URL` | `https://localhost:3000/` | Production host; replaces the localhost URLs in `dist/manifest.xml` |

PowerShell example: `$env:TAMSQUARE_API_BASE = "https://api.example.com"; npm run build`.

**HTTPS:** Office requires the add-in itself to be served over HTTPS, which is why the dev server is
https://localhost:3000 with a trusted dev certificate. The API does not need HTTPS on localhost:
Edge and Chrome (and the WebView2 runtime in Excel desktop) treat `http://127.0.0.1` and
`http://localhost` as trustworthy, so calls from the https page are not blocked as mixed content.
Any non-local API must use HTTPS.

## Authentication

Entra ID is not available yet (ADR AD-13), so the add-in signs in with local email and password:

- `POST /auth/addin/token {email, password}` → `{access, refresh, expires_in, user}` (401 = bad credentials)
- `POST /auth/addin/refresh {refresh}` → `{access, refresh, expires_in}`
- Every call sends `Authorization: Bearer <access>` with `credentials: "omit"`. On a 401 the client
  refreshes once (concurrent calls share one refresh) and retries; if that fails the session is
  cleared and the pane shows the sign-in form.

Tokens live only in module memory (`src/auth/session.ts`). They are never written to
`localStorage`, `sessionStorage`, Office settings, `OfficeRuntime.storage` or cookies; a test checks
this at runtime and scans the source. Closing the workbook signs you out. A commented
`WebApplicationInfo` block in `manifest.xml` is ready for Entra SSO later.

**Duplicate protection:** `TAM.ESTIMATE` sends an `Idempotency-Key` that is a SHA-256 of a random
per-session salt, the cell address and the normalised question (with geography and year), formatted
as a UUID. Recalculating the same cell reuses the estimate; the in-memory registry also skips the POST.

**Backend requirements:** CORS must allow the origin `https://localhost:3000` (and the production
add-in origin), with the `Authorization`, `Content-Type` and `Idempotency-Key` request headers and
`CORS_ALLOW_CREDENTIALS=False`.

## Security headers for the add-in host

Django does not serve the task pane; the add-in host does (`security.md` §8). `csp.js` builds the
policy: webpack puts it in a `<meta>` tag in `taskpane.html` and the dev server also sends it as
headers. A `<meta>` tag cannot carry `frame-ancestors`, so the production static host must send these
headers on every response (replace `API_ORIGIN`, which must equal the `TAMSQUARE_API_BASE` origin
used for the build):

```
Content-Security-Policy: default-src 'self'; script-src 'self' https://appsforoffice.microsoft.com; style-src 'self'; img-src 'self' data:; connect-src 'self' API_ORIGIN https://appsforoffice.microsoft.com; frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors https://*.officeapps.live.com https://*.office.com https://*.office365.com https://*.microsoft365.com https://*.sharepoint.com https://onedrive.live.com
Strict-Transport-Security: max-age=31536000; includeSubDomains
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
Cache-Control: no-cache            (taskpane.html, taskpane.js, functions.json, help.html: revalidate on each load)
Access-Control-Allow-Origin: *     (functions.json and taskpane.js only: Excel on the web fetches them cross-origin; public static files)
```

`taskpane.html` links the stylesheet as `taskpane.css?v=<content hash>` (computed at build time in
`webpack.config.js`), so a new stylesheet is fetched as soon as the no-cache `taskpane.html` is; the
fonts under `assets/fonts/` and the icons may be cached normally.

Do not send `X-Frame-Options` (it would block Office from framing the pane) and do not use `*` in
`frame-ancestors`. The API side needs `ADDIN_ALLOWED_ORIGINS` to hold this host's exact HTTPS origin.
`node -e "console.log(require('./csp').buildHeaderCsp('https://api.example.com', false))"` prints the
exact policy for a given API origin.

## Trust the dev certificate (once per machine)

```powershell
cd addin
npm install
npm run certs:install   # accept the Windows prompt to install "Developer CA for Microsoft Office Add-ins"
npm run certs:verify
```

The CA goes into the current user's Trusted Root store, and the certificate files are kept in
`%USERPROFILE%\.office-addin-dev-certs`. Close and reopen browsers and Excel afterwards. To check,
run `npm run dev-server` and open https://localhost:3000/taskpane.html in Edge: it must load with no
certificate warning. Remove the certificate later with `npm run certs:uninstall`.

## Sideload into Excel desktop (Windows)

Start the backend on `http://127.0.0.1:8000` first.

**Automatic:**

1. `npm start`. This builds, starts the dev server on https://localhost:3000, registers
   `manifest.xml` for the current user (under `HKCU\Software\Microsoft\Office\16.0\WEF\Developer`)
   and opens Excel.
2. In Excel, go to **Home → TamSquare** to open the pane, then sign in.
3. In a cell, type `=TAM.ESTIMATE("Veterinary practice-management software", "US", 2026)`.
4. When you are done, run `npm run stop`.

**Manual (shared-folder catalog), if `npm start` cannot open Excel:**

1. `npm run dev-server` (keep it running).
2. Share a folder that contains `manifest.xml`: right-click the folder → **Properties → Sharing →
   Share**, and note the network path, for example `\\MYPC\addin-manifests`.
3. In Excel, go to **File → Options → Trust Center → Trust Center Settings → Trusted Add-in
   Catalogs**. Add the network path, tick **Show in Menu**, click OK, then restart Excel.
4. Go to **Home → Add-ins → More Add-ins → SHARED FOLDER → TamSquare → Add**.

If Excel shows an old version, clear the Office add-in cache: close Excel, then delete the
contents of `%LOCALAPPDATA%\Microsoft\Office\16.0\Wef\`.

## Sideload into Excel on the web

1. Trust the dev certificate (above) and run `npm run dev-server`. Open
   https://localhost:3000/taskpane.html in the same browser once to confirm it is trusted.
2. Open a workbook in Excel on the web (OneDrive or SharePoint).
3. Go to **Home → Add-ins → More Add-ins → My Add-ins → Upload My Add-in** (on some tenants it is
   **Insert → Add-ins → Manage My Add-ins → Upload My Add-in**). Choose `addin/manifest.xml` and
   click **Upload**.
4. The **TamSquare** button appears on the Home tab. Open the pane and sign in.

Or run `npm run start:web -- --document "<workbook URL>"`, which starts the server and opens the
workbook with the add-in sideloaded. Uploaded add-ins stay only for that browser session; upload
again after clearing the browser cache. Use Edge or Chrome: other browsers may block calls from the
https page to `http://127.0.0.1` (build with an HTTPS `TAMSQUARE_API_BASE` in that case).

## Manual test script (desktop and web)

1. When signed out, `=TAM.ESTIMATE("…")` shows `Sign in via the TamSquare pane`. Sign in and the
   cell continues by itself.
2. When the estimate needs codes, the cell shows `Confirm codes in the TamSquare pane` and the pane
   opens with the estimate under **Codes to confirm**. Review the codes, toggle niche, search and
   add a code, then confirm. The cell then shows a number.
3. `=TAM.RANGE("<id>")` spills three numbers; `=TAM.SOURCE("<id>")` spills a header and rows.
4. Select each TAM cell: the pane shows the results and the sources, with links that open in the
   browser and a link to the web app.
5. Recalculating with Ctrl+Alt+F9 does not create a second estimate (check the web app list).
6. When the access token expires, calls refresh without a prompt. Stop the backend and the cell
   shows `#ERROR network_error: retrying`, then recovers when the backend is back.
7. Wrong password shows "Email or password is incorrect." Sign-out returns to the form.
8. Use the keyboard only (Tab, Shift+Tab, Enter, Space) to sign in, confirm codes and open links.

## Known gaps

- The manifest asks for `ReadWriteDocument`, which is wider than the add-in uses: it only reads cells
  and never writes to the workbook. With `ReadDocument` alone, Excel desktop could not start the custom
  functions in the shared runtime (the function stayed `#BUSY`, and Refresh TAM cells failed with
  "insufficient permissions"), so the wider permission is kept (tested 11 Dec 2026). Revisit if the
  runtime is split or Microsoft changes this. Excel's install prompt will say the add-in can change the
  workbook.
- Contract §12 mentions a cell note linking to the estimate. This is not done, because it needs
  ExcelApi 1.18. Instead, the pane finds the estimate for the selected cell.
- `POST /estimates` has no geography or year fields, so these are appended to the question text,
  for example `… (geography: US; year: 2026)`.
- A `TAM.RANGE` or `TAM.SOURCE` cell that refers to another cell for its id (`=TAM.RANGE(A1)`) is not
  traced in the pane. Select the cell that holds the id instead.
- The pane's CSP only allows `appsforoffice.microsoft.com` (office.js), the API origin and `'self'`.
  It has not been checked in a real Excel desktop or web sideload yet. If the console shows a CSP
  violation for an Office host, widen only that host in `csp.js`.
