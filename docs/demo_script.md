# Demo script — three contrasting markets

Status: Draft for rehearsal · 11 Dec 2026 · Phase 5 task 6 in `build_plan.md` (gate: rehearsed twice end to end).

Audience: the project owner, the manager and the company security contact. Length: about 25 minutes (3 markets at 6 to 7 minutes, 3 minutes to open, 3 to close).

What this demo must prove, in the order it is shown:

1. **Traceability.** Every number opens to its fact (source, period, quote, tier, licence, snapshot hash) or its assumption, and the method tree shows how the number was built.
2. **Assumption edits with recalculation.** An analyst changes a judgement call, the results recompute at once, and the old and new values land in the audit log.
3. **SAM and SOM.** The same estimate narrows from the whole market (TAM) to what can be served (SAM) and won (SOM).

Related: `runbook.md` (start-up, health checks, backups), `evaluation_set_notes.md` and `backend/data/benchmarks/cases.csv` (published reference figures), `api_contracts.md`.

## 1. The three markets

| # | Market | Why it contrasts | Command id | Question to use (from `backend/data/benchmarks/questions.csv`) |
| --- | --- | --- | --- | --- |
| 1 | **US B2B niche:** veterinary practice-management software | Rich official data (Census CBP establishments, Economic Census receipts, NAICS 541940); the Phase 1 gate market, so the facts are already cached | `us_vet_pm_software` | What is the TAM for veterinary practice-management software in the United States in 2026, in USD? |
| 2 | **India:** clinic management software for private clinics | Thin official data, NIC 2008 codes, INR to USD conversion, lower grades and honest wide ranges | `in_clinic_software` | TAM for clinic management software for private clinics in India, 2026, in USD |
| 3 | **EU:** German bicycles and e-bikes | Eurostat and UN Comtrade data, EUR, a B2C market with a published industry figure to compare against | `de_bicycles` | What is the German market for bicycles and e-bikes in 2026, in EUR? |

Which question text to use for market 3 is decided in rehearsal. The published reference in `cases.csv` (ZIV, EUR 6.33 billion for 2024) is for **2024**. If the 2026 question is used, the comparison is a two-year-old figure and the app may mark it stale; if time allows, run the question for 2024 so the published comparison is like for like. Do not decide this on the day.

The questions and ids are the ones in `questions.csv`. I could not confirm which of them complete with a good grade on the current data; that is what the rehearsal is for. Replace a market that does not run cleanly with another row from `questions.csv`, keeping the US B2B / India / EU spread.

## 2. Important facts about the system, for the presenter

- **The local model is slow.** Without `OPENAI_API_KEY`, the agent uses `llama3.1:8b` on CPU. `config/settings/local.py` notes about 10 minutes for a 12,000-character page on a laptop CPU, so local runs are trimmed to about 3,000 characters and one page per evidence type. With `OPENAI_API_KEY` set (pinned to `gpt-5.4-nano`), the gateway tries it first and runs much faster; that includes confidential estimates, which `security.md` §7.1 permits (see `security_checklist_status.md`, item 8). With no OpenAI key, confidential estimates run on the local model only. Never run a live estimate in the demo without a cached fallback.
- **Estimates created from the CLI are visible to admins.** `run_estimate` creates the owner as an analyst if the email is new, with no usable password. An admin sees every estimate and can edit it. Use an admin account for the demo.
- **An assumption edit creates a new revision and marks the narrative stale.** The numbers recalculate straight away. The backend does not regenerate the narrative after an edit (`services.py` only marks it stale), so the Overview shows an "out of date" notice instead of new prose. Present this as a known limit, not a surprise.
- **PDF export returns 503** until the GTK/Pango runtime for WeasyPrint is installed (`build_plan.md` Phase 3, task 9; `README.md` known set-up gaps). Use the Excel workbook and Provenance JSON; do not click the PDF item.
- **Industry search** falls back to keyword matching until `embed_codes` has finished (about an hour on CPU). Run it before the demo (`runbook.md` §1).

## 3. Preparation

### Two days before

1. Start the stack and check it (`runbook.md` §1 and §2). `health/ready` must return 200, Ollama must list both models, the worker must be running.
2. Confirm source keys are in `backend/.env` (`CENSUS_API_KEY`, `BEA_USER_ID`, and so on; the README table lists them). A source without its key fails with a clear message and the others still work.
3. Create the demo admin account (asks for a password):

```powershell
# from backend/
py -3.12 -m uv run python manage.py create_local_user --email demo@company.com --name "Demo Admin" --role admin
```

4. Make sure the industry codes are embedded: `py -3.12 -m uv run python manage.py embed_codes` (resumable).
5. Phase 1 smoke test for market 1, which needs no language model. It prints every fact, assumption and method result, and exits non-zero if lineage verification finds a gap:

```powershell
py -3.12 -m uv run python manage.py build_demo_tam --offline     # cached facts only
py -3.12 -m uv run python manage.py build_demo_tam               # fetches any missing facts (needs CENSUS_API_KEY)
```

### The day before: pre-run all three markets (the cached fallback)

Run each question end to end from the command line. `run_estimate` runs the whole graph in the foreground (no worker needed), accepts the proposed codes with `--auto-confirm`, and prints the status, steps, codes, assumptions, method runs, results, the narrative and a lineage check. It exits non-zero if the estimate fails.

```powershell
# from backend/; run each in its own terminal and let it finish
py -3.12 -m uv run python manage.py run_estimate "What is the TAM for veterinary practice-management software in the United States in 2026, in USD?" --email demo@company.com --auto-confirm
py -3.12 -m uv run python manage.py run_estimate "TAM for clinic management software for private clinics in India, 2026, in USD" --email demo@company.com --auto-confirm
py -3.12 -m uv run python manage.py run_estimate "What is the German market for bicycles and e-bikes in 2026, in EUR?" --email demo@company.com --auto-confirm
```

Notes on these commands:

- Use `--email` of the admin account so the estimate belongs to the demo user. Default confidentiality is `internal`; pass `--confidentiality public` to allow free hosted tiers, and avoid `confidential` for the demo (it never uses free hosted tiers or Tavily web search, so it is the least representative run).
- Each run prints `Estimate <id>`. **Write the three ids down** and bookmark `http://127.0.0.1:5173/estimates/<id>` for each.
- The runs are slow on the local model: allow hours for all three on a laptop CPU and measure it in rehearsal. They can be left overnight.
- If a run fails, see `runbook.md` §5 (a failed estimate cannot be resumed; create a new one with the same command). If it was only interrupted, `py -3.12 -m uv run python manage.py run_estimate --resume <estimate-id>` continues from the last checkpoint.
- Optional, for the India market only: run without `--auto-confirm`. The run stops at the code-confirmation checkpoint, prints the proposed codes, and the estimate sits in `awaiting_confirmation`. Use that estimate in the demo to show the **Confirm industry codes** screen (section 6). Then pre-run a second India estimate with `--auto-confirm` as the completed fallback.

Check each result before the demo, in the web app and at the terminal:

- Status `completed`; the printed line `Lineage: OK` (the command prints `FAILED` and exits non-zero otherwise).
- TAM, SAM and SOM cards present, with grades, and a plausible range (judge by eye; the benchmark set is the objective check, see `evaluation_set_notes.md`).
- In the web app, open one fact from each market in the drawer and confirm the source link and snapshot download work.

### Protect the demo data

- **Take a backup of the prepared database** (`runbook.md` §6.1) as `demo-ready`. Edits in the demo create new revisions; restoring the backup is the reliable reset between rehearsals.
- Write down, on paper, the **original low / base / high** of the assumption you will edit in each market, so you can put it back.

### One hour before

1. `health/ready` is 200; worker running; Ollama running; browser signed in as the demo admin; zoom set to 110 to 125 percent.
2. Open one tab per market (`/estimates/<id>`), one on **Sources**, one on **Admin > Audit**.
3. Close the PDF option from your mind. Start the **live** run (section 8) only if you have the time and a fast model.

## 4. Opening (3 minutes)

Talking points:

- The question: "How big is this market?" asked of any industry in any region, and the problem of answers nobody can trace.
- The rule: the AI plans and explains; **numbers come only from data connectors, cited web evidence and a deterministic calculator** (`README.md`). The narrative can only quote numbers by placeholder.
- Three tiers of trust: official statistics, then filings and company data, then published research and web evidence. Weak evidence (tier D) can never set the central value.
- Show the **Estimates** list, then say what you will show for each market: trace a number, edit an assumption, move from TAM to SAM to SOM.

## 5. Market 1: US B2B niche (veterinary practice-management software)

Open the pre-run estimate (`/estimates/<id>`). Tabs: Overview, Calculation, Assumptions, Sources, Activity.

| Step | What to do and say | Where in the UI |
| --- | --- | --- |
| 1. The answer | Point at the **Results** cards (TAM, SAM, SOM), each a range with a grade, and the range chart. "A range, not a point; the grade says how much to trust it." Open **Market specification** to show how the question was understood (product, buyers, geography, year, currency). | Overview tab |
| 2. Trace a number | Click a figure in the narrative. The **fact drawer** opens: value, period, geography, reliability tier, source and publisher, licence and attribution, link to the original, and the fact ID. For a web-evidence fact it also shows the extraction quote. Point out the **Raw snapshot** with its SHA-256: "the file as retrieved; the fingerprint proves it has not changed." Click **Download snapshot** (analysts and admins). | Fact drawer (from Overview or Calculation) |
| 3. Method tree | Open the **Calculation** tab, "How it was calculated". **Expand all**. Show the two methods side by side, bottom-up (establishments x adoption share x annual spend per clinic) and top-down (receipts x software share). Click a fact input and an assumption input to jump to each. "Every result is built from sourced facts and stated assumptions." | Calculation tab |
| 4. Assumption edit | Open **Assumptions**. Choose `annual_spend` (or the assumption you wrote down). **Edit**, change the low, base and high, write a rationale of at least 10 characters (it is kept in the audit trail), **Save**. A toast says the results were recalculated. | Assumptions tab |
| 5. Recalculation | Return to **Overview**. The TAM card and range chart have changed; the narrative shows the "out of date" notice (it is not regenerated automatically). Open the **Calculation** tab to show the same tree with new numbers. | Overview, Calculation |
| 6. Audit | Open **Admin > Audit** and find the assumption event with the old and new values. "Nothing changes without a record." | Admin > Audit |
| 7. SAM and SOM | Back on **Assumptions**, scroll to **SAM segments** ("who you can serve") and **SOM settings** ("what you can win"). Add a SAM segment (for example a size class or a channel with a share of the market in percent), **Save SAM**; set SOM horizon, market share, conversion rate and revenue per customer, **Save SOM**. Return to **Overview**: the SAM and SOM cards update. | Assumptions tab, then Overview |
| 8. Export | Open **Export** in the page header, choose **Excel workbook**, then download: the workbook has a **Sources** sheet with links. Mention **Provenance JSON** (the full lineage). Do not click **PDF report**. | Page header |

Talking points:

- Data comes from official statistics (Census CBP and Economic Census for NAICS 541940), so the grade should be high; two independent methods (bottom-up and top-down) are reconciled, and a divergence warning appears if they disagree.
- The three assumptions of the Phase 1 gate (`build_demo_tam`) were placeholders with wide ranges. In a full run the agent proposes assumptions from cited evidence, and each one links to its supporting facts.
- The edit is the analyst's judgement; the model's guess and the analyst's change are both recorded.

If a step fails:

- The fact drawer is empty or errors: reload the page; check `health/ready`; open the fact from the **Sources** tab instead.
- **Download snapshot** fails: a server error here means the stored file does not match its recorded hash (`SnapshotDownloadView`). Do not use that fact in the demo; say the check exists for this reason, and pick another fact. Check that `backend/var/storage` is the one used when the estimate was built.
- The save returns a conflict: another change happened (If-Match versioning); the app offers to load the latest values. Accept, and edit again.
- The page shows an error or an empty estimate: fall back to the terminal output of the pre-run, or run `py -3.12 -m uv run python manage.py build_demo_tam --offline` to show the same market's facts, assumptions, method results and `Lineage: OK` live, with no language model.
- Cards show no SAM or SOM: set them on the Assumptions tab as in step 7, which is the point of the step anyway.

## 6. Market 2: India (clinic management software)

Open the India estimate. Contrast with market 1: less official data, so show what honest uncertainty looks like.

| Step | What to do and say | Where in the UI |
| --- | --- | --- |
| 1. Codes | If you staged an `awaiting_confirmation` estimate, show **Confirm industry codes**: codes proposed per geography (India uses NIC 2008), the **Niche** switch ("Part of industry" or "Whole industry") for a niche market, then **Confirm codes and continue**. "The agent proposes codes; a human confirms them. This step is never automated." After confirming, the rest runs in the background on the worker; switch to the completed India estimate. | Estimate page while `awaiting_confirmation` |
| 2. Currency | In **Calculation**, find the exchange-rate fact (INR to USD) that the question forces. Open it in the drawer: it is a fact with a source like any other. | Calculation tab |
| 3. Grades and tiers | Show lower grades and wider ranges; show the **tier badges** on facts. "Tier D, weak evidence, can inform a cross-check but can never set the central value." Open **Sources** to list every source used, with tiers. | Overview, Sources tab |
| 4. Published figures | In **Published figures**, show any comparison, or use **Add a published figure** to enter a report's figure (publisher, title, date, URL, the figure, period, geography). It is stored as a cross-check (tier C or D), never an input. | Overview |
| 5. Edit and SAM/SOM | Repeat steps 4 and 7 of market 1 quickly: change one assumption, show the recalculation, narrow to a SAM segment and set SOM. Keep it to two minutes. | Assumptions tab |

Talking points:

- Where data is thin, the tool widens the range and lowers the grade instead of pretending; the narrative cannot contain a number that is not tied to a record (the citation validator rejects it).
- Mixed currencies: every figure keeps its own currency; conversion is an explicit fact in the tree.

If a step fails:

- The codes screen shows no proposals or search is poor: keyword search is the fallback until `embed_codes` completes. Add a code by search, or use the completed estimate.
- Resuming after the confirmation is slow: say so, and switch tabs to the pre-run completed India estimate. Do not wait on the local model on stage.
- The India estimate shows `failed` or a very low grade: this is itself a demonstration of the honest-failure behaviour. Show the failed callout and **Steps** list (which step failed and why), then use a market from the cached set.

## 7. Market 3: EU (German bicycles and e-bikes)

| Step | What to do and say | Where in the UI |
| --- | --- | --- |
| 1. A different region and currency | Open the estimate: results in EUR, geography `DE`, NACE Rev. 2.1 codes (for example 30.92). Open **Market specification**. | Overview |
| 2. Two data families | In **Calculation**, show methods fed by Eurostat (production and turnover) and UN Comtrade (trade flows). Open one fact: licence and attribution text are shown because redistribution terms differ by source. | Calculation tab, fact drawer |
| 3. Check against a published figure | The published industry figure is in `backend/data/benchmarks/cases.csv` (case `de_bicycles_ebikes_revenue_2024`): ZIV, EUR 6.33 billion for 2024, "Bicycle industry robust in challenging times", 12 Mar 2025, `https://www.ziv-zweirad.de/en/2025/03/12/bicycle-industry-robust-in-challenging-times/`. Use **Add a published figure** to enter it (publisher ZIV, that title, date, the URL, figure `6330000000`, currency EUR, period `2024`, geography `DE`). Compare it with the TAM range. "A published number is a cross-check. It never moves our answer." | Overview, Published figures |
| 4. SAM and SOM | One last pass: set a SAM segment (for example channel: online) and SOM settings, show the cards move. | Assumptions tab |
| 5. Sources and licences | Open **Sources** (left navigation) to show the data-source catalogue with licences and health. As an admin, show the enable switch: "if a source misbehaves or its licence changes, an admin switches it off and the agent stops planning with it; the switch is audited" (`runbook.md` §4). Do not switch anything off in the demo unless you will switch it back. | Sources page |

Talking points:

- The tool does not return a market-research number; it computes one from official data and states how far it can be trusted. Compare with a figure bought from a report, which cannot be traced.
- The German reference (EUR 6.33 billion, revenue from bicycles and e-bikes, ZIV) and the TAM may not be the same scope (market revenue versus an estimate built from production and trade data). Say so before anyone asks.

If a step fails:

- Eurostat or Comtrade facts are missing (the estimate shows a thin or failed method): show the method status in **Calculation** and the **Sources** tab; use the cached run. If a source is down, the **Sources** page shows a "Some enabled sources are down" notice, which is also worth showing.
- **Add a published figure** is rejected: the form needs a report URL starting with `https://`, and all required fields. Read the field errors aloud and correct them.

## 8. Optional live run (only with a fast model)

If `OPENAI_API_KEY` is set and you are content for the question to go to OpenAI (internal confidentiality), start a live estimate before the opening and let it run while you talk:

1. **New estimate**, choose one of the example chips (for example "TAM for veterinary practice-management software in India and the US, 2026") or type a question, leave confidentiality on Internal, **Send**.
2. Watch the progress timeline (it updates over a live stream and falls back to polling). When it reaches **Confirm industry codes**, confirm the codes.
3. At the end, show the estimate that finished. If it has not finished by market 3, say it is still running and switch to the cached estimates. Do not wait for it.

On the local model, skip this section. Show the **New estimate** form and the code-confirmation screen (from the staged India estimate) instead.

## 9. Closing (3 minutes)

- Recap: traceable numbers, edits with recalculation and an audit trail, TAM to SAM to SOM.
- Security in one breath (`security_checklist_status.md`): confidential estimates never use free hosted tiers or Tavily web search (local model, or the pinned paid OpenAI model if its key is set); web pages are quoted as data and cannot inject numbers; the audit log is append-only at the database level.
- Honest limits to name before they are asked: local sign-in only (Entra not built), no staging environment yet, PDF export needs a runtime install, the narrative does not regenerate after an edit, the evaluation set is small and compares against single published figures.
- Next: Excel add-in sideload test, evaluation run against `cases.csv`, staging deployment.

## 10. If everything fails

Fallback ladder, from most to least live:

1. Pre-run estimates in the web app (this document's default).
2. `build_demo_tam --offline` in a terminal: US market only, no language model, shows facts, assumptions, method results and `Lineage: OK`.
3. The terminal output of the pre-run `run_estimate` commands (saved with `Tee-Object` or the terminal scrollback if you kept it).
4. Restore the `demo-ready` backup (`runbook.md` §6.2) if the demo data was damaged, then restart the API and worker.
5. Screenshots from a rehearsal (take them during the second rehearsal).

## 11. Rehearsal checklist (gate: twice, end to end)

- [ ] All three pre-run estimates completed, lineage OK, ids written down.
- [ ] Each trace step opened a fact and downloaded a snapshot without error.
- [ ] One assumption edit per market recalculated; original values restored (or the database restored).
- [ ] SAM and SOM saved and visible on the cards for each market.
- [ ] Excel export downloaded and opened; Sources sheet links work.
- [ ] Published figure entered for the EU market; the comparison displays.
- [ ] Timed: under 25 minutes with the cached estimates.
- [ ] A person other than the presenter ran the fallback ladder once.
- [ ] Rehearsal 1 date and notes: ______   Rehearsal 2 date and notes: ______
