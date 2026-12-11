# TamSquare Excel add-in: manual test script

Covers sideloading and testing on **Excel desktop (Windows)** and **Excel on the web**. Run the whole
script once per host. Everything described here is what `addin/src` implements today; if you see
something different, record it as a failure.

Related: `addin/README.md` (setup), `docs/build_plan.md` Phase 4, `docs/security.md` §4.3 and §4.4.

## 0. Before you start

| Item | Detail |
| --- | --- |
| Tester | Name, date, add-in commit, Excel build number (File > Account > About Excel) or browser and version |
| Backend | Running at `http://127.0.0.1:8000` with CORS allowing `https://localhost:3000` (`ADDIN_ALLOWED_ORIGINS`) |
| Web app | Running at `http://localhost:5173` (needed for the "Open in the web app" links and for reading estimate ids) |
| Account | A local analyst account (email and password) |
| Node | `cd addin` then `npm install` once |
| Optional backend settings | For faster tests: `THROTTLE_AUTH=3/minute` (step 9.3), `MAX_ACTIVE_ESTIMATES_PER_USER=1` (step 9.2), a short `ACCESS_TOKEN_LIFETIME` in `backend/config/settings/base.py` (step 7.2). Restore them afterwards. |

Facts used below (from the code and `docs/security.md` §4.3):

- Access token lifetime is 10 minutes; refresh token lifetime is 8 hours. Tokens live in memory only.
- The add-in refreshes only after a call returns 401. There is no timer.
- `TAM.ESTIMATE` polls `/summary` every 5 seconds.
- Cell error text has the form `#ERROR <code>: <message>`.

## 1. Trust the dev certificate (once per machine)

| # | Step | Expected result |
| --- | --- | --- |
| 1.1 | In PowerShell: `cd addin` then `npm run certs:install`. Accept the Windows prompt. | The "Developer CA for Microsoft Office Add-ins" is installed in the current user's Trusted Root store |
| 1.2 | `npm run certs:verify` | Reports the certificate is valid and trusted |
| 1.3 | Close and reopen Edge/Chrome and Excel. Run `npm run dev-server`, open https://localhost:3000/taskpane.html in Edge. | Page loads with no certificate warning (a blank pane outside Office is fine). Stop the server with Ctrl+C. |

## 2. Sideload

### 2A. Excel desktop (Windows)

| # | Step | Expected result |
| --- | --- | --- |
| 2A.1 | Start the backend. In `addin/`, run `npm start`. | Webpack builds, the dev server runs on https://localhost:3000, the manifest is registered and Excel opens with a workbook |
| 2A.2 | In Excel, Home tab, group **TamSquare**, click the **TamSquare** button. | The task pane opens with the heading "TamSquare" and the form "Sign in to TamSquare" |
| 2A.3 | In a cell, type `=TAM.` | Excel autocomplete offers `TAM.ESTIMATE`, `TAM.RANGE` and `TAM.SOURCE` |
| 2A.4 | If Excel shows an old version, close Excel, delete the contents of `%LOCALAPPDATA%\Microsoft\Office\16.0\Wef\`, run `npm start` again. | New build loads |
| 2A.5 | Fallback if `npm start` cannot open Excel: follow "Manual (shared-folder catalog)" in `addin/README.md`. | Add-in appears under SHARED FOLDER |

At the end of the session run `npm run stop`.

### 2B. Excel on the web

| # | Step | Expected result |
| --- | --- | --- |
| 2B.1 | Use Edge or Chrome. Run `npm run dev-server` (keep it running). Open https://localhost:3000/taskpane.html once in the same browser. | No certificate warning |
| 2B.2 | Open a workbook in Excel on the web. Home > Add-ins > More Add-ins > My Add-ins > Upload My Add-in (or Insert > Add-ins > Manage My Add-ins > Upload My Add-in). Choose `addin/manifest.xml`, click Upload. | The **TamSquare** button appears on the Home tab |
| 2B.3 | Alternative to 2B.1 and 2B.2: `npm run start:web -- --document "<workbook URL>"` | Server starts, the workbook opens with the add-in sideloaded |
| 2B.4 | Click **TamSquare**. | Task pane opens with the sign-in form |
| 2B.5 | Open the browser dev tools Network tab and sign in later (section 3). | Calls to `http://127.0.0.1:8000/api/v1/...` succeed (not blocked as mixed content). If blocked, record the browser and build with an HTTPS `TAMSQUARE_API_BASE` (see README). |

Uploaded add-ins last only for that browser session; upload again after clearing the cache. Stop with
`npm run stop` if you used `start:web`.

## 3. Sign-in

| # | Step | Expected result |
| --- | --- | --- |
| 3.1 | In a cell enter `=TAM.ESTIMATE("Veterinary practice-management software", "US", 2026)` while signed out. | The cell shows `Calculating…` then `Sign in via the TamSquare pane` |
| 3.2 | Look at the pane. | The Email field has keyboard focus. Fields are labelled "Email" and "Password" |
| 3.3 | Click Sign in with both fields empty. | Alert "Enter your email and password."; no request in the Network tab (web) |
| 3.4 | Enter the correct email and a wrong password, click Sign in. | While waiting, the button reads "Signing in…" and is disabled. Then alert "Email or password is incorrect." and focus returns to the Email field. Typed values stay. |
| 3.5 | Enter the correct password and press Enter (do not click). | Pane header shows "Signed in as <display name>" with a **Sign out** button and a **Refresh TAM cells** icon button; focus moves to the **Sources for the selected cell** heading |
| 3.6 | Look at the cell from 3.1 without touching it. | The cell resumes by itself and moves on to `Calculating…` (see section 4) |
| 3.7 | Web only: dev tools, Application tab. | No token in Local Storage, Session Storage or Cookies for https://localhost:3000 |

## 4. TAM.ESTIMATE: streaming and status messages

Use the cell from step 3.1, or enter a new question.

| # | Step | Expected result |
| --- | --- | --- |
| 4.1 | Enter `=TAM.ESTIMATE("Veterinary practice-management software", "US", 2026)` and press Enter. | The cell shows `Calculating…` straight away, then status text that follows the backend status: `Calculating… (queued)`, `Calculating… (parsing question)`, `Calculating… (running)`. You may not see every one. |
| 4.2 | If the estimate asks for codes (see section 5): | Cell shows `Confirm codes in the TamSquare pane` and the pane opens by itself with **Codes to confirm** |
| 4.3 | Wait for completion. | The cell becomes a plain number (the base TAM). Select it: the pane's table shows the same base value in the TAM row, formatted with thousands separators |
| 4.4 | Enter `=TAM.ESTIMATE("short")`. | `#ERROR validation_error: question must be at least 10 characters` |
| 4.5 | Enter `=TAM.ESTIMATE("Veterinary practice-management software", "USA1")`. | `#ERROR validation_error: geography must be an ISO country code` |
| 4.6 | Enter `=TAM.ESTIMATE("Veterinary practice-management software", "US", 1999)`. | `#ERROR validation_error: year must be between 2000 and 2100` |
| 4.7 | Select the 4.3 cell and press Ctrl+Alt+F9. Then open the web app estimates list. | No new estimate is created (same estimate reused). The cell returns to the same number. |
| 4.8 | If the backend reports a failed or cancelled estimate: | `#ERROR <error code or estimate_failed>: see the estimate in the web app`, or `#ERROR cancelled: the estimate was cancelled` |
| 4.9 | Delete the cell while it is calculating. | No errors in the pane; nothing further is written |

## 5. Code confirmation

Needs an estimate whose status is `awaiting_confirmation`.

| # | Step | Expected result |
| --- | --- | --- |
| 5.1 | Pane, section **Codes to confirm**. | Lists the question and the cell address, for example `Sheet1!B2`, with a **Review codes** button |
| 5.2 | Click **Review codes**. | "Loading proposed codes…", then heading "Confirm industry codes" (focused), the question, **Open in the web app**, "Proposed mappings" listing each code and title with `GEO · system name · NN% confidence` (for example `US · NAICS 2022 · 91% confidence`), and a footer with **Back** and **Confirm N mappings** that stays at the bottom while you scroll |
| 5.3 | Tick and untick **Niche code** on a mapping using the mouse, then Tab to it and press Space. | Checkbox toggles both ways |
| 5.4 | Click **Remove** on one mapping. | It disappears; the button count drops, for example "Confirm 2 mappings" to "Confirm 1 mapping". Remove all: "No mappings..." text and Confirm is disabled |
| 5.5 | Under "Add a code", type a search term, press Enter (or click Search). | Button shows "Searching…" then a "Search results" list with **Add** buttons. Zero hits show "No codes found." |
| 5.6 | Change **System** and search again. | Results come from the chosen system |
| 5.7 | Clear **Geography** and click **Add** on a hit. | The Geography field turns red and shows "Enter the geography (ISO country code) the code applies to." under it |
| 5.8 | Enter `US` (lower case is accepted) and click **Add**. | The code joins the mappings as non-niche and its button changes to **Added**. Adding the same code and geography twice does not duplicate it |
| 5.9 | Click **Confirm N mappings**. | Button shows "Confirming…" and is disabled, then a green "Codes confirmed" box (focused) with **Back to sources** |
| 5.10 | Click **Back to sources**. | The estimate is gone from **Codes to confirm** (the heading disappears if it was the only one) |
| 5.11 | Watch the cell. | It returns to `Calculating… (running)` and finishes with a number |
| 5.12 | Error handling: confirm with the estimate already confirmed elsewhere (for example confirm in the web app first, then confirm in the pane). | Alert above the footer shows the API message (no error code); the form stays so you can go Back |
| 5.13 | Keyboard only: Tab through the confirmation view. | Every control is reachable and shows a focus indicator; Enter on Back, Add, Remove, Confirm works; each button has a clear name (for example "Remove US NAICS 2022 541940"). **Back** returns focus to the button that opened the view |
| 5.14 | Select the waiting cell instead of using the list. | The pane's **Sources for the selected cell** shows the status badge "Awaiting confirmation" and a **Confirm industry codes** button that opens the same view |

## 6. TAM.RANGE and TAM.SOURCE

Get the estimate id: select the completed TAM.ESTIMATE cell, click **Open in the TamSquare web app**
in the pane and copy the id from the URL (`.../estimates/<id>`). The pane does not show the id as text.

| # | Step | Expected result |
| --- | --- | --- |
| 6.1 | `=TAM.RANGE("<id>")` | Spills three numbers across one row: low, base, high of TAM. Base equals the TAM.ESTIMATE number |
| 6.2 | `=TAM.RANGE("<id>", "SAM")` and `=TAM.RANGE("<id>", "SOM")` | Each spills low, base, high for that measure. If the estimate has no such result: `#ERROR not_found: no SAM result` (or SOM) |
| 6.3 | Lower-case measure, for example `"sam"`. | Accepted (upper-cased) |
| 6.4 | `=TAM.RANGE("<id>", "TOTAL")` | `#ERROR validation_error: measure must be TAM, SAM or SOM` |
| 6.5 | `=TAM.RANGE("not-an-id")` | `#ERROR validation_error: estimate_id must be a UUID` |
| 6.6 | `=TAM.RANGE("<id of a running estimate>")` | `Estimate running; recalculate when complete`. After it completes, recalculate (Ctrl+Alt+F9 or **Refresh TAM cells**) to get numbers |
| 6.7 | `=TAM.SOURCE("<id>")` | Spills a header row `Label, Value, Tier, URL` then up to 10 rows. Values are numbers where numeric; Tier is A, B, C or D; URL is the source URL |
| 6.8 | Check the spill area has no cells in the way. | If cells below are filled Excel shows `#SPILL!` (Excel behaviour; clear the cells) |
| 6.9 | `=TAM.SOURCE("not-an-id")` | `#ERROR validation_error: estimate_id must be a UUID` |

## 7. Task pane sources, and token expiry and refresh

### 7.1 Sources pane

| # | Step | Expected result |
| --- | --- | --- |
| 7.1.1 | Select an empty cell. | "Selected" with the address, "This cell has no TamSquare estimate.", "Select a TAM.ESTIMATE, TAM.RANGE or TAM.SOURCE cell to see its sources." and the three formulas. No API request |
| 7.1.2 | Select the TAM.ESTIMATE cell, then a TAM.RANGE cell, then a TAM.SOURCE cell. | For each: a loading placeholder, then a status badge, **Results** (one block per measure: grade, base value with currency, low and high) and **Top sources**. A running estimate updates by itself every 5 seconds; a failed one says why |
| 7.1.3 | Look at each source. | A tier badge (Tier A to D, outlined) with a tooltip such as "Official statistics", the label, value with its currency once (no "USD … USD"), period and geography, and the source name as a link |
| 7.1.4 | Click a source link. | Opens in your browser (not inside the pane). A source with no URL, or a non-http(s) URL, is shown as plain text |
| 7.1.5 | Click **Open in the TamSquare web app**. | Browser opens `http://localhost:5173/estimates/<id>` |
| 7.1.6 | Click **Reload**. | The estimate is fetched again |
| 7.1.7 | A TAM.RANGE cell that takes its id from another cell (`=TAM.RANGE(A1)`). | Pane shows no estimate (known gap). Select the cell holding the id literal in a formula instead |

### 7.2 Token expiry

| # | Step | Expected result |
| --- | --- | --- |
| 7.2.1 | Sign in, then wait more than 10 minutes (or set a short `ACCESS_TOKEN_LIFETIME` on the backend and restart it). Recalculate a `TAM.RANGE` cell (select it, F2, Enter). | The cell still returns numbers with no prompt: the add-in got a 401, refreshed once and retried. The pane stays signed in |
| 7.2.2 | Several `TAM.RANGE` or `TAM.SOURCE` cells recalculating at the same time after expiry (Refresh TAM cells). | All succeed. Backend log shows a single `/auth/addin/refresh` call |
| 7.2.3 | Make the refresh fail: sign out of all sessions elsewhere, or wait over 8 hours, or restart the backend with a new signing key. Recalculate a TAM cell. | The cell shows `Sign in via the TamSquare pane`. The pane returns to the sign-in form without a reload |
| 7.2.4 | A `TAM.ESTIMATE` cell that is still streaming when the session ends. | Cell shows `Sign in via the TamSquare pane`. Sign in again and it resumes by itself |
| 7.2.5 | Close the workbook, reopen it, open the pane. | Signed out (tokens are memory only); sign-in form is shown |

## 8. Sign-out

| # | Step | Expected result |
| --- | --- | --- |
| 8.1 | Click **Sign out** in the pane. | Sign-in form appears at once; "Signed in as" is gone |
| 8.2 | Select a TAM cell. | Pane stays on the sign-in form (no sources are shown) |
| 8.3 | Recalculate a TAM.RANGE cell. | `Sign in via the TamSquare pane` |
| 8.4 | While on the code confirmation view, sign out from another route (or let the session end). | Pane shows the sign-in form, not the confirmation view |
| 8.5 | Sign in again. | Normal view returns. Click **Refresh TAM cells**: shows "Recalculating…" then "Recalculated."; TAM.RANGE and TAM.SOURCE cells fill in |

## 9. Failure handling

### 9.1 Offline or backend down

| # | Step | Expected result |
| --- | --- | --- |
| 9.1.1 | Signed in, stop the backend (or turn off the network). Enter a new `=TAM.ESTIMATE("A new market question here")`. | `#ERROR network_error: retrying`, repeating every 5 seconds without an alert dialog |
| 9.1.2 | Start the backend again. | The same cell recovers by itself and continues to `Calculating…` and a number. Only one estimate is created |
| 9.1.3 | Backend stopped, recalculate a `TAM.RANGE` cell. | `#ERROR network_error: Cannot reach the TamSquare API. Check your connection.` Recalculate after restart to recover |
| 9.1.4 | Backend stopped, select a TAM cell. | The pane shows an alert ending `(network_error)`. **Reload** recovers once the backend is up |
| 9.1.5 | Backend stopped, sign out and try to sign in. | Alert ending `(network_error)`; button re-enabled |
| 9.1.6 | After an outage, check that you are still signed in. | A network failure does not sign you out |

### 9.2 Rate limits (estimates)

| # | Step | Expected result |
| --- | --- | --- |
| 9.2.1 | Start the backend with `MAX_ACTIVE_ESTIMATES_PER_USER=1` (default is 3). Enter two different long questions in two cells at the same time. | The second cell shows `#ERROR rate_limited: <API message>` (for example about too many estimates in progress). It does not retry |
| 9.2.2 | Wait for the first estimate to finish, then re-enter the second cell. | It creates the estimate and completes |
| 9.2.3 | While an estimate already exists for a cell and the API returns 429 while polling. | The cell shows `#ERROR rate_limited: retrying` and recovers by itself |

### 9.3 Rate limits (sign-in)

| # | Step | Expected result |
| --- | --- | --- |
| 9.3.1 | Start the backend with `THROTTLE_AUTH=3/minute`. Sign in with a wrong password four times quickly. | After the limit, the alert shows the API message followed by `(rate_limited)` instead of "Email or password is incorrect." |

## 10. Final traceability check (finance colleague)

Gate from `docs/build_plan.md` Phase 4: a finance or strategy colleague builds a small sizing sheet
and can trace each number. The colleague works alone with the pane; the tester only observes.

Setup: the tester signs the colleague in, then asks them to build this sheet using the formulas from
`addin/assets/help.html` and sections 4 and 6:

| Cell | Content |
| --- | --- |
| A1 | A market question of the colleague's choice |
| B1 | `=TAM.ESTIMATE(A1, "US", 2026)` |
| A3 | `TAM low / base / high`; B3 `=TAM.RANGE("<id>")` |
| A4 | `SAM low / base / high`; B4 `=TAM.RANGE("<id>", "SAM")` |
| A5 | `SOM low / base / high`; B5 `=TAM.RANGE("<id>", "SOM")` |
| A7 | `Sources`; B7 `=TAM.SOURCE("<id>")` |

For every number in B1, B3:D5 and the Value column of the source table, the colleague must:

1. Select the cell and find the number in the pane's **Results** table.
2. Name the tier, label, period, geography and source of the supporting figure under **Top sources**.
3. Open the source link and confirm the figure in the original source (or note that the source has no URL).
4. Use **Open in the TamSquare web app** to reach the full evidence trail for anything the pane does not show.

| # | Check | Expected result |
| --- | --- | --- |
| 10.1 | Colleague builds the sheet with no help beyond the help text | Done without tester intervention |
| 10.2 | B1 equals the Base value for TAM in the pane and in B3's middle cell | Identical |
| 10.3 | Low and High in B3:D3 equal the pane's Low and High | Identical to the decimal shown (the pane drops trailing zeros) |
| 10.4 | Each number can be traced to a source with a tier badge | The colleague can say which tier each supporting figure is and what that tier means |
| 10.5 | At least 3 source links open the original page | Pages open in the browser |
| 10.6 | Colleague can explain which numbers are weakest | Based on tier and grade shown (tier D = press or figure without traceable method) |
| 10.7 | Colleague's verdict: can each number be traced? | Record yes or no, with any number they could not trace |

## 11. Result table

Mark each section Pass or Fail for each host. Record failing step numbers and notes.

| Section | Desktop (Windows) | Excel on the web | Failing steps and notes |
| --- | --- | --- | --- |
| 1 Dev certificate | | n/a | |
| 2 Sideload | | | |
| 3 Sign-in | | | |
| 4 TAM.ESTIMATE streaming and status | | | |
| 5 Code confirmation | | | |
| 6 TAM.RANGE (TAM, SAM, SOM) and TAM.SOURCE | | | |
| 7.1 Sources pane | | | |
| 7.2 Token expiry and refresh | | | |
| 8 Sign-out | | | |
| 9.1 Offline | | | |
| 9.2 Rate limits (estimates) | | | |
| 9.3 Rate limits (sign-in) | | | |
| 10 Traceability (finance colleague) | | | |

Overall result: Pass / Fail. Tester signature and date: ______________________
