# TamSquare walkthrough

A screen-by-screen tour of TamSquare, using a real estimate: **the UK coffee shop market in 2026** (estimate `d81f857c`, full write-up in [sample_output_uk_coffee_shops.md](sample_output_uk_coffee_shops.md)). Every screenshot was taken from the running application (Django API, Celery worker and React web app), not from mock-ups.

To recreate the screenshots on your own machine, run `frontend/tests/live/docs_screenshots.spec.ts` (instructions are at the top of the file).

---

## 1. Sign in

Local email and password sign-in, with three roles: **viewer**, **analyst** and **admin**. Microsoft Entra ID single sign-on is designed and planned.

![Sign-in page](images/walkthrough/01-sign-in.png)

## 2. Estimates list

Every estimate the user can see, with its headline TAM, grade, status, owner and age. You can search, filter by status, or switch on "Mine only".

![Estimates list](images/walkthrough/02-estimate-list.png)

## 3. Ask a question in plain English

Type a question: the product, who buys it, where, and the year. Choose a confidentiality level:

- **Public** may use free hosted models.
- **Internal** may use the pinned low-cost hosted model.
- **Confidential** stays on the local model, or the pinned paid model if your organisation allows it.

![New estimate form](images/walkthrough/03-new-estimate.png)

## 4. A person confirms the industry codes

The agent proposes industry codes for each geography (NAICS for the US, NACE for the EU, UK SIC, NIC for India, plus ISIC and HS), with a confidence score and the role each code plays (buyer, producer, retailer). **A person confirms them; this step is never automated.** Mark a code as *niche* when only part of the industry is in scope, and a niche-share assumption is added. This example is a German bicycles estimate that is waiting for confirmation.

![Confirm industry codes](images/walkthrough/04-confirm-codes.png)

## 5. Results: a range with a grade, not a single number

The coffee shop estimate finished in about 3 minutes. The TAM is **GBP 13.9B (range 8.7B to 23.1B), grade D**. The warning box explains which method disagrees and why it was left out of the central value.

![Overview, results card](images/walkthrough/05-overview.png)

The full overview adds the range chart, a written report in which **every highlighted figure is a link to its source**, the key assumptions, and published figures shown as cross-checks:

![Overview, full page](images/walkthrough/06-overview-full.png)

## 6. Trace any number to its source

Select a highlighted figure to open its **fact drawer**. It shows the value, period, geography, reliability tier, source, publisher, licence, dataset, extraction method, retrieval time, a link to the original, a ready-to-paste **citation**, and the **raw snapshot** with its SHA-256 fingerprint, which proves the file has not changed since it was retrieved.

**Tier A official statistic:** UK population from the World Bank.

![Fact drawer, World Bank population](images/walkthrough/07a-fact-drawer.png)

**Tier A official statistic:** restaurant and food service turnover from the OECD.

![Fact drawer, OECD turnover](images/walkthrough/07b-fact-drawer.png)

**Tier D web figure:** a commercial report's market size. It is clearly marked, and it is **used only as a cross-check, never as an input** to the central value.

![Fact drawer, tier D published figure](images/walkthrough/07c-fact-drawer.png)

## 7. See exactly how it was calculated

The **Calculation** tab shows each method as a tree: the formula, every fact and assumption feeding it, the low, base and high values, the grade and the weight. Here the bottom-up method (population x adoption x spend) and the top-down method (household consumption x share) each carry 50%. The published method (tier D) and the supply-side method (an outlier) carry 0%.

![Calculation tree](images/walkthrough/08-calculation.png)

## 8. Edit assumptions, then narrow to SAM and SOM

Every judgement call is listed with its range, its rationale and how many sources back it. Assumptions with no supporting fact are labelled **"Unanchored prior"** and their ranges are widened automatically. An analyst can **Edit** a range: the results recalculate at once and the change goes into the audit log.

Below the assumptions, **SAM segments** (who you can serve: geography, size class, channel and so on) and **SOM settings** (horizon, market share, conversion rate, revenue per customer) narrow the TAM to the serviceable and obtainable market.

![Assumptions, SAM and SOM settings](images/walkthrough/09-assumptions.png)

## 9. Sources behind this estimate

Every source used by this estimate, with its tier and citation.

![Estimate sources](images/walkthrough/10-estimate-sources.png)

## 10. Activity: what the agent did, step by step

The agent's steps with timings, from reading the question to writing the report. This run took about 3 minutes: 10 seconds to fetch 12 official facts and 2 minutes 18 seconds to gather web evidence.

![Activity timeline](images/walkthrough/11-activity.png)

## 11. Export

Download an **Excel workbook** (results, methods, assumptions and a Sources sheet with live links) or **Provenance JSON** (the full lineage, in the W3C PROV style) for audit and reuse.

![Export menu](images/walkthrough/12-export-menu.png)

## 12. Data source catalogue

All 21 data sources, with publisher, default reliability tier, health, licence and attribution. An admin can switch a source off (for example if its licence changes); the agent then stops using it, and the switch is audited.

![Data sources](images/walkthrough/13-source-catalogue.png)

## 13. Audit log

Every change is recorded: sign-ins, estimates created, codes confirmed, assumptions edited and exports downloaded. The log is **append-only at the database level**: the application's database role cannot update or delete rows, and a trigger blocks it for every role.

![Audit log](images/walkthrough/15-audit-log.png)

## 14. Inside Excel (add-in)

The same estimates work inside Excel through custom functions, with a task pane that shows the sources behind the selected cell. It has been tested by sideloading into Excel desktop on Windows:

```
=TAM.ESTIMATE("Coffee shops (licensed and unlicensed cafes)", "GB", 2026)   -> status, then the base TAM
=TAM.RANGE("<estimate id>", "TAM")                                          -> low, base, high (also SAM or SOM)
=TAM.SOURCE("<estimate id>")                                                -> label, value, tier, URL of each source
```

Set-up: [addin/README.md](../addin/README.md). Test script: [addin/docs/manual-test-script.md](../addin/docs/manual-test-script.md).
