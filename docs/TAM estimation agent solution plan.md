# TamSquare — TAM estimation agent: solution plan

Dec 10, 2026 · @Prateek

## Summary

We recommend building **TamSquare**, a **traceable TAM agent**: one backend that sizes any market by triangulating 3–5 methods over free official data, where every number links back to the exact dataset, series, URL and retrieval date it came from.

- **The core rule:** the AI never makes up a number. It plans the estimate and picks the formula; numbers come only from data connectors and a deterministic calculator, and anything without a source is shown as a labelled assumption the user can edit.
- **Data:** free official APIs first (US Census, BEA, BLS, SEC EDGAR, Eurostat, OECD, World Bank, UN Comtrade, India's MoSPI and data.gov.in, UK Companies House, ILOSTAT, Google Data Commons), plus free web search for niche facts like prices and adoption rates.
- **Output:** TAM, SAM and SOM, each as a range with a central value, plus a confidence grade, a method tree, and a source ledger exportable to Excel. Published reports from large firms (McKinsey, PwC, EY, Deloitte and others) feed in as a cited, low-priority source.
- **Delivery:** one API with thin clients — a web chat app first, an Excel add-in second (custom function plus a sources pane), and an MCP server so Teams/Copilot or Claude can call it.
- **Cost:** ₹0 in data and search fees for the challenge build, using free tiers and self-hosted open-source tools. Free tiers have rate limits, covered in Risks.

## Requirements and assumptions

This plan is built from the challenge points shared in chat. The problem statement document itself has not been received yet, so anything it adds still needs to be mapped in.

| Requirement | How the plan meets it |
| --- | --- |
| TAM estimation tool or agent | An agent that turns a plain-language question into a structured TAM estimate |
| Traceable to the knowledge source | A fact ledger: every number stores its source, dataset or series ID, URL, data period and retrieval time |
| Shows where the information came from | Every figure in the UI and the Excel export links to its source; assumptions are labelled separately |
| Scalable | Plug-in data connectors, caching, background jobs, and per-source rate limiting |
| Covers most niche industries | Industry-code crosswalk (NAICS, NACE, NIC, ISIC, HS) plus web evidence for the niche share of a broader code |
| Tool, add-in or chat | One API serving a web chat app, an Excel add-in and an MCP server |
| Latest data, free | Official APIs queried live, newest release detected automatically, free tiers and open-source tools only |

**Working assumptions** (to confirm):

- Both B2B and B2C markets are in scope.
- Priority geographies are India, the US, the EU and the UK, with a global fallback from World Bank and Data Commons.
- Values are reported in USD with an INR view; the base year is the latest full year available. There is no fixed deadline, so the plan favours depth over speed.
- *Implementation addition:* SAM and SOM are produced alongside TAM, from segment filters and share targets the user sets.

## Scope

The challenge build covers TAM sizing end to end for any industry and geography, with full source traceability. Paid databases and full go-to-market modelling are left out.

**In scope**

- Plain-language question in, structured market definition out (product, customer type, geography, year, currency).
- Mapping to industry and product codes, with user confirmation.
- Four sizing methods (bottom-up, top-down, supply-side, trade-flow) plus published estimates from large firms' reports at low weight.
- TAM, SAM and SOM ranges, central values and a confidence grade, with a method tree and source ledger.
- Assumptions the user can edit, with instant recalculation and no AI call.
- Export to Excel (estimate, method, sources sheets) and PDF.
- Web chat app and an Excel add-in.

**Out of scope for the challenge**

- Paid research databases (Statista, IBISWorld, Gartner and similar).
- Account-by-account sales planning for SOM, and multi-year forecasting beyond a simple growth rate.
- Multi-tenant SaaS billing and customer onboarding.
- Teams/Copilot deployment, kept as a stretch goal through the MCP server.

## Architecture

&#91;embedded content: System architecture · 3 clients, 1 API, 8 components\]

Requests flow down from any client. Official data and web evidence land in the fact ledger first, and only the calculator, never the LLM, turns ledger records into the numbers in the report.

## How an estimate runs

An estimate runs in ten steps, with a target of under 3 minutes. Example question: *"TAM for veterinary practice-management software in India and the US, 2026."*

1. **Parse the question.** The AI turns it into a structured spec: product (software subscription), buyer (veterinary clinics), geographies (IN, US), year (2026), currency (USD).
2. **Map to industry codes.** The crosswalk finds NAICS 541940 (veterinary services) for the US and the matching NIC code for India. The user confirms or corrects the mapping.
3. **Plan the methods.** The planner picks the methods the available data can support. Here: bottom-up (clinic count × software spend), top-down for the US (the industry's software spend from BEA input-output tables, at the nearest industry level BEA publishes) and supply-side (vendor revenues).
4. **Fetch official data in parallel.** Connectors call Census County Business Patterns, BEA, MoSPI, World Bank and others. Each raw response is saved with its URL, retrieval time, data period and a content hash.
5. **Gather web evidence for gaps.** Search finds facts official statistics lack, such as vendor list prices and published market figures from large firms' reports. The page is fetched, and the number is stored only with the exact quoted sentence it came from.
6. **Calculate.** A deterministic Python engine runs each method's formula. Ranges come from low/high assumption values, not from the AI.
7. **Triangulate.** Methods are compared. If they disagree by more than 2×, the estimate is flagged and the reason is shown.
8. **Grade confidence.** The grade (A–D) is based on source tier, data age and how closely the methods agree.
9. **Report.** The answer gives TAM, SAM and SOM ranges, central values, the method tree and the source ledger, with published large-firm figures shown beside it and counted at low weight. Every figure is clickable back to its source.
10. **Refine.** The user edits an assumption, such as the adoption rate, a SAM segment filter or the SOM share target, and the TAM recalculates instantly without an AI call.

## Sizing methods

The agent runs every method the data supports and reconciles them, because no single free source gives a niche market's size directly. Published figures from large firms count at low weight, and only those with a traceable method can move the central value.

| Method | Formula | Best for | Main free sources |
| --- | --- | --- | --- |
| Bottom-up (demand) | Target customers × share that could buy × annual spend per customer | B2B software and services, niche segments | Census CBP and Economic Census, Eurostat SBS, MoSPI, Companies House counts, ILOSTAT workforce; prices from vendor pages |
| Top-down (industry spend) | Industry revenue × share spent on the category | Broad categories, mature markets | BEA gross output and input-output use tables, Economic Census receipts, Eurostat turnover, MoSPI national accounts and ASI, World Bank |
| Supply-side | Sum of vendor revenues ÷ their combined market share | Markets with public vendors | SEC XBRL company facts, UK company accounts, vendor pages |
| Trade-flow | Domestic production + imports − exports | Physical goods | UN Comtrade (HS codes), Economic Census shipments, ASI |
| Published estimates (low weight) | Published figure, rescaled to the question's scope and year | Cross-check everywhere; low-weight input when the report shows its method | McKinsey, PwC, EY, Deloitte and similar reports; SEC EDGAR full-text search; web |

Bottom-up, the method used most, is:

```latex
\text{TAM} = \sum_{\text{segments}} N_{\text{customers}} \times p_{\text{eligible}} \times S_{\text{annual spend}}
```

**Reconciling methods:** the central value is a weighted average. Weights depend on each method's source tier and data age. If methods differ by more than 2×, the report says so and names the input that drives the gap.

**Confidence grade:** A (official statistics, under 2 years old, methods agree within 30%) through D (mostly web evidence or a single method). The thresholds are starting points to tune on the evaluation set.

### SAM and SOM

SAM narrows TAM to the segments the user can actually serve; SOM is the share of SAM they can realistically win within a set period. Both reuse the same ledger, so every filter and share is either a sourced fact or a labelled assumption.

| Measure | Top-down route | Bottom-up route | Typical inputs |
| --- | --- | --- | --- |
| SAM | TAM × share of TAM in the served segments | Sum of the segment TAMs the user can serve | Geography, company-size bands (Census and Eurostat size classes), product fit, sales channels |
| SOM | SAM × achievable market share | Reachable customers × conversion rate × annual revenue per customer, summed across segments | Competitor count (Census, Companies House), sales capacity, conversion and price assumptions, time horizon |

- **Both routes are run and compared,** just like the TAM methods. A gap over 2× is flagged with the input that drives it.
- **SOM is graded C or lower by default,** because it rests mostly on assumptions. It rises only when the user adds their own sales or pipeline data.
- **The time horizon is explicit,** for example "SOM within 3 years", and is shown on every SOM figure.

## Traceability design

Every number in an estimate is one of three record types, and the report can only show numbers that exist as records. This is what makes the tool trustworthy, and it is the feature to lead with in the demo.

| Record | What it stores | Example |
| --- | --- | --- |
| Fact | Value, unit, currency, period, geography; source; dataset/series ID; request URL (API key removed); retrieval time; release date; content hash of the saved raw response; how it was extracted (API field path or exact quoted sentence); licence | US veterinary establishments, NAICS 541940, CBP 2023, retrieved 10 Dec 2026 |
| Assumption | Value with low/high range, rationale, who set it, which facts support it | 35% of clinics could adopt cloud software (low 25%, high 50%) |
| Derived value | Formula, input record IDs, result | Bottom-up TAM = fact × assumption × fact |

**Rules the system enforces**

- **No free-floating numbers.** The AI writes the narrative with placeholders such as `{{fact:123}}`. A validator rejects any answer containing a number that is not bound to a record.
- **Quotes for web facts.** A number taken from a web page is stored with the sentence it came from. The validator checks the number appears in that sentence.
- **Snapshots.** Raw responses are saved, because some sources (Eurostat, for example) keep only the latest version of a dataset. An old estimate can then be re-checked against exactly what was fetched.
- **Source tiers.** A = official statistics, B = regulatory filings, C = company and vendor pages, and large-firm reports that show their method; D = press, analyst summaries, and large-firm figures with no traceable method. The tier is shown beside every figure.
- **Data age shown.** Each figure shows its data period and release date. A freshness check compares this with the source's newest release.

**Exports:** a lineage JSON file (W3C PROV-style) and an Excel workbook with Estimate, Method and Sources sheets. Every Sources row carries a clickable link.

## Free data sources

Nineteen free sources cover customer counts, industry revenue and spend, workforce, company financials, trade and demand signals across the four priority regions. Most need only a free key. Limits below were checked on 10 Dec 2026; free tiers change, so the connectors read them from config.

| Source | What it gives the TAM engine | Region | Access and free limits | Freshness |
| --- | --- | --- | --- | --- |
| [Google Data Commons](https://docs.datacommons.org/api/rest/v2/) (REST + [hosted MCP](https://blog.datacommons.org/2026/02/09/the-data-commons-mcp-server-is-now-hosted-in-the-cloud)) | One API over many public statistics, each with its source | Global | Free key; data under CC BY | Follows its sources |
| [US Census County Business Patterns](https://www.census.gov/programs-surveys/cbp/data/api.html) | Establishments, employees and payroll by NAICS 2–6 digit, down to county | US | Free key now required | Annual; latest year 2023 |
| [US Economic Census 2022](https://api.census.gov/data/2022/ecnbasic.html) | Firms, establishments and revenue by NAICS | US | Free Census key | Every 5 years; 2022 tables released through Mar 2026 |
| [US Nonemployer Statistics](https://www.census.gov/data/developers/data-sets/nonemp-api.2024.html) | Count and receipts of businesses with no employees | US | Free Census key | Annual |
| [US Bureau of Economic Analysis (BEA)](https://apps.bea.gov/api/bea_web_service_api_user_guide.htm) | Gross output and value added by industry; input-output use tables showing what each industry buys from every other, the sourced "share of spend" for top-down sizing | US | Free UserID; 100 requests, 100 MB and 30 errors per minute | Annual and quarterly |
| [BLS Public Data API](https://www.bls.gov/developers/api_faqs.htm) | Employment, wages, prices | US | Free key: 500 queries/day, 50 series per query | Monthly |
| [SEC EDGAR APIs](https://www.sec.gov/edgar/searchedgar/accessing-edgar-data.htm) | Company financials (XBRL), filings, full-text search for disclosed TAMs | US-listed | No key; 10 requests/second; user-agent header required | Real time, plus nightly bulk files |
| [Eurostat API](https://ec.europa.eu/eurostat/en/web/user-guides/data-browser/api-data-access/api-introduction) | Enterprises, turnover, employment by NACE (structural business statistics) | EU, EFTA | Free, no key | Latest version only, so snapshots matter |
| [OECD Data Explorer API](https://www.oecd.org/en/data/insights/data-explainers/2024/11/Api-best-practices-and-recommendations.html) | National accounts, industry and trade indicators | OECD | Free; about 60 downloads/hour; VPN traffic blocked | Varies by dataset |
| [World Bank Indicators API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api) | About 16,000 indicators: GDP, population, sector value added | Global | Free, no key | Annual |
| [ILOSTAT](https://ilostat.ilo.org/data/bulk/) | Employment and wages by industry and occupation, the base for workforce-driven markets (staffing, training, HR software) | Global, incl. India | Free; bulk files, plus an SDMX API capped at 300,000 records per query | Per country release |
| [UNdata](https://data.un.org/Host.aspx?Content=API) | UN economic, demographic and industrial statistics | Global | Free SDMX API (SOAP and REST); fallback only, as it overlaps World Bank and Data Commons | Per dataset |
| [UN Comtrade](https://comtradewiki.azurewebsites.net/?p=78) | Imports and exports by HS product code | Global | Free account: 500 API calls/day, 100K records per call | Monthly and annual |
| [MoSPI eSankhyiki](https://pib.gov.in/PressReleasePage.aspx?PRID=2095118) (API + [MCP server](https://mail.mospi.gov.in/)) | National accounts, CPI, industrial production, ASI, Economic Census | India | Free; 134M records as of Jan 2025 | Per release |
| [data.gov.in (OGD India)](https://atlas.co/data-portals/data-gov-in/) | Ministry and state datasets as APIs | India | Free key; Government Open Data Licence | Per dataset |
| [Companies House API](https://developer.company-information.service.gov.uk/developer-guidelines) | Company counts by SIC code, accounts | UK | Free key; 600 requests per 5 minutes | Daily |
| [GLEIF API](https://www.gleif.org/en/newsroom/blog/lei-look-up-api-gleif-answers-financial-industry-calls-to-enable-faster-customized-and-automated-access-to-the-legal-entity-identifier-data-pool) | Legal entities and parent companies | Global | Free, no registration | 3 times a day |
| [OpenAlex](https://docs.openalex.org/how-to-use-the-api/rate-limits-and-authentication) | Research output on a topic, a signal for emerging niches | Global | Free key: $1/day usage budget | Continuous |
| [Adzuna API](https://jobspipe.dev/blog/adzuna-api) | Job-posting counts, a demand signal for niches | 16+ countries | Free key; about 1,000 calls/month | Live |

**Not dependable yet:** the [Google Trends API](https://developers.google.com/search/apis/trends) is still an invite-only alpha. Treat it as a future add-on, not a core source.

**Published research from large firms (McKinsey, PwC, EY, Deloitte and others)**

The team has confirmed that these publicly published reports can be used for market research. They enter the tool as a low-priority source: always cited, and weighted by how far each figure can be traced back to its underlying data.

| Report type | Tier | How the tool uses it |
| --- | --- | --- |
| States its method and the data behind it (official statistics, a survey with sample size, company filings) | C | Counts as the "published estimate" method in the comparison, at reduced weight |
| Gives a figure with no traceable method or data | D | Shown beside the estimate as a cross-check only; never sets the central value |

- **What is stored per figure:** the value, its market definition (product, geography, year, currency), report title, publisher, publication date, page or exhibit number, link, and the sentence it came from.
- **Definitions matched first.** A published figure is used only after its scope is mapped to the user's question. A mismatch, such as a global figure for an India question, is converted with sourced shares or flagged.
- **Age adjusted.** Figures are rolled to the target year with a stated growth rate. As a starting rule, figures older than 3 years drop to tier D.
- **How figures are found:** the agent's web search reads the public report pages at a polite pace, and analysts can add a figure by hand through a short form.
- **Always attributed.** Every use shows the publisher, report and link.

## AI, search and extraction stack

The whole stack can run free: a provider-agnostic LLM gateway over free hosted models (with a local model for confidential work), self-hosted search, and open-source orchestration. The backend follows the team's standard Django + React stack.

| Layer | Free options | Recommendation |
| --- | --- | --- |
| LLM (planning, parsing, narrative) | [Gemini API free tier](https://ai.google.dev/gemini-api/docs/pricing) (no charge, but free-tier inputs are used to improve Google's products); [Groq free tier](https://community.groq.com/t/is-there-a-free-tier-and-what-are-its-limits/790) (no card, rate-limited); open-weight models run locally with Ollama (installed on the development machine) | Route through a LiteLLM gateway so the model can be swapped. Use Groq or Gemini for public demo questions, and a local model for anything client-confidential |
| Web search | SearXNG (open source, self-hosted, no quota); [Tavily](https://docs.tavily.com/guides/api-credits) (1,000 credits/month, no card); Brave Search (since Feb 2026 only a [$5 monthly credit with a card](https://www.implicator.ai/brave-drops-free-search-api-tier-puts-all-developers-on-metered-billing.md)) | SearXNG first, Tavily as fallback |
| Page extraction | Trafilatura, Crawl4AI (open source) | Trafilatura for article text, with the source sentence kept for each number |
| Agent orchestration | LangGraph; Pydantic AI | LangGraph: explicit state graph, checkpoints and human confirmation steps (for example, confirming industry codes) |
| Calculation | Python (pandas, NumPy) | Deterministic engine, unit-tested, no AI involvement |
| Backend and jobs | Django + DRF, Celery + Redis | Matches existing team stack; Celery runs connector fetches in parallel |
| Storage | PostgreSQL + pgvector (run in Docker for local development); object storage for raw snapshots | pgvector holds the industry-code descriptions for code matching |
| Embeddings | `nomic-embed-text` served by the local Ollama install | No API cost and no data leaves the machine |

The open-source tools named without links are listed from general knowledge, not looked up today; their licences are checked in Phase 0.

## Delivery: chat, add-in or tool

Build it API-first and ship all three forms from one backend: a web chat app for the demo, an Excel add-in because that is where analysts build market models, and an MCP server as the route into Teams/Copilot and other AI assistants.

| Surface | What the user gets | Effort | When |
| --- | --- | --- | --- |
| Web chat app (React + TypeScript) | Ask a question, see the range, method tree and source ledger; edit assumptions and recalculate | Medium | Phase 3, the main demo |
| Excel add-in | A formula such as `=TAM.ESTIMATE("vet practice software","IN",2026)` plus a task pane listing the sources behind the cell | Medium | Phase 4 |
| MCP server | Tools such as `estimate_tam`, `get_fact` and `list_sources`, callable from Claude, ChatGPT or a Copilot Studio agent | Low | Stretch |
| Teams / Copilot Studio agent | Chat inside Teams, calling the same API | Low to medium | Stretch |

**Excel add-in notes:** Office.js [custom functions can call web APIs](https://learn.microsoft.com/vi-vn/office/dev/add-ins/excel/custom-functions-runtime) with fetch, and Microsoft recommends the shared runtime so the function and task pane can share state. The add-in calls only our backend, never the data APIs directly, so no API keys reach the user's machine. Long estimates run as background jobs; the cell shows "Calculating…" and fills in when done.

## Scalability and niche industries

Niche markets rarely have their own statistics, so the tool sizes the official parent industry and then estimates the niche's share of it, with that share shown as an editable, sourced assumption. Scale comes from adding connectors without touching the agent.

**Covering niche industries**

- **Code crosswalk.** NAICS 2022, NACE, India's NIC, ISIC and HS product codes are linked through official concordance tables. Code descriptions are embedded so a phrase like "drone crop spraying" finds its nearest 6-digit code.
- **Parent × share.** Example: niche TAM = clinics in the parent code × share of clinics in the niche. The share comes from web evidence such as vendor counts or association figures, each with its quote.
- **Proxy signals for emerging niches.** Job postings (Adzuna), research output (OpenAlex), filing mentions (SEC full-text search) and trade codes show size and growth where no statistics exist yet.
- **Wider ranges when evidence is thin.** A niche with only proxy evidence gets grade C or D and a wider range, never false precision.
- **Saved industry templates.** Once a market is sized, its codes, methods and assumptions are saved, so repeat questions are faster and consistent.

**Scaling the system**

- **Connector plug-ins.** Each source is one adapter with the same four functions: discover series, fetch, normalise, cite. A new country's statistics office is one adapter and its tests.
- **Cache by series and release.** Official data changes a few times a year, so most questions are served from cache. This also keeps usage inside the free limits.
- **Rate limits per source.** A shared limiter in Redis enforces each source's rules, for example 10 requests/second for SEC and about 60 downloads/hour for OECD.
- **Parallel background jobs.** Celery workers fetch sources in parallel and can be scaled out.
- **Evaluation set.** 30–50 industries with published benchmark sizes are re-run after every change to track accuracy and catch regressions.

## Security and compliance

The two biggest risks are specific to an agent that browses the web: fetching internal addresses (SSRF) and instructions hidden in web pages (prompt injection). Both are designed out from the start, alongside the usual controls.

| Area | Control |
| --- | --- |
| Secrets | All API keys in environment variables or a secret store (for example Azure Key Vault); `.env` never committed; a `.env.example` provided. Clients never hold data-source keys. |
| Sign-in and roles | Company SSO (Entra ID). Roles enforced on the backend: Viewer, Analyst (runs estimates, edits assumptions), Admin (manages connectors and keys). Web app uses HttpOnly, Secure, SameSite cookies; the Excel add-in exchanges its Office SSO token with the backend. |
| Web fetcher (SSRF) | HTTPS only; block private, loopback and cloud-metadata IP ranges, including after redirects; size and time limits; no cookies or credentials sent. |
| Prompt injection | Fetched pages are treated as data only. The extraction step outputs a fixed schema, and a number is accepted only if it appears in the quoted sentence. |
| Client confidentiality | Market questions can reveal client strategy. These go only to the local model or a paid tier that does not train on inputs, never to free tiers that use inputs for training. |
| Data licences | Each source's licence is stored with its facts and shown in exports. Attribution is added where required (CC BY for Data Commons), and redistribution terms are checked (UN Comtrade, OECD). |
| Audit | Each estimate logs who ran it, the question, source versions, assumption edits and exports. Logs never hold API keys or tokens. |
| API hygiene | Input validation on every endpoint, rate limits per user, UUIDs for estimate IDs, safe error messages with details kept in server logs. |

## Phased plan

&#91;embedded content: Build plan · 6 phases + 1 stretch, by week\]

No business code is written until the architecture, documents and plan are approved at the end of Phase 0. Each phase delivers:

1. **Phase 0 · Confirm and document (week 1).** Final requirements from the problem statement; `README.md` plus the documents in `docs/` (`architecture.md`, `database_schema.md`, `api_contracts.md`, `file_structure.md`, `security.md`, `build_plan.md`); local Docker (Postgres + pgvector) and Ollama set up; free API keys registered; licences checked.
2. **Phase 1 · Core (weeks 2–3).** Fact ledger models and migrations, the tested calculator, the industry code crosswalk, and the first six connectors: Data Commons, US Census, BEA, World Bank, MoSPI, SEC EDGAR.
3. **Phase 2 · Agent (weeks 3–4).** The LangGraph flow, the web evidence pipeline with the SSRF-safe fetcher and a reader for published large-firm reports, the citation validator, the SAM/SOM layer, and the remaining connectors, including ILOSTAT and UNdata.
4. **Phase 3 · Web chat app (weeks 4–5).** Ask, confirm industry codes, set SAM segments and the SOM target, view the ranges and method tree, drill into sources, edit assumptions, export to Excel.
5. **Phase 4 · Excel add-in (week 6).** The custom function and the sources task pane, both calling the same API.
6. **Phase 5 · Test, secure, demo (weeks 6–7).** The 30–50 industry evaluation set, a security review, a load test against the free-tier limits, and the demo script.
7. **Stretch · MCP server (week 7).** Exposes the estimate tools to Teams/Copilot and other assistants.

## Risks and limits of the free approach

The main limit is data age: official statistics run 1–5 years behind, so "latest data" means the newest official release plus a clearly labelled adjustment to the current year.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Official data lags (County Business Patterns latest is 2023; the Economic Census is every 5 years) | Estimates describe a past year | Roll forward with monthly or quarterly series (BLS, India's industrial production index, GDP growth); show data age on every figure |
| Free tiers change or shrink | A connector stops working | Brave removed its free tier in Feb 2026 and OpenAlex began requiring keys the same month. Connectors are swappable, limits live in config, and caching keeps usage low |
| Source outages | Gaps in an estimate | Census pages have shown funding-lapse notices during US government shutdowns. Cache, use bulk files as fallback, and mark affected figures |
| Niche not in any industry code | Wide uncertainty | Parent × share method, proxy signals, low grade and wide range |
| AI invents or misreads a number | Loss of trust | No-free-number validator, quote matching, deterministic calculator |
| Free LLM limits (requests per minute and per day) | Slow under load | Cache answers to repeated sub-questions, queue jobs, local model fallback |
| Licence terms on reuse | Compliance issue | Licence stored per fact; check redistribution before external sharing |
| Methods disagree widely | Confusing result | Show each method, flag gaps over 2×, name the driving input |
| Large-firm figures with no traceable method skew the estimate | Estimate looks precise but rests on opaque numbers | Tier D for untraceable figures, never sets the central value; scope and year matched before use; always cited |

## Open questions

These decide the final scope and need answers before Phase 0 ends.

- [ ] Share the challenge problem statement document, so its requirements and judging criteria can be mapped into this plan.
- [ ] How many people are on the team, and is there a target date for a first internal demo?
- [ ] Which geographies matter most to the judges or the business: India, US, EU, UK, or global?
- [ ] Which surface do judges expect to see: chat, Excel add-in, or both?
- [x] Local development: Postgres in Docker, Ollama installed locally (decided 10 Dec 2026).
- [ ] Where will it be hosted beyond local development: company Azure or another cloud? Which local chat model runs fast enough on the available hardware?
- [ ] Will real client questions be entered, which would require the local or paid no-training model path?
- [ ] What default time horizon should SOM use, for example 3 years?
- [ ] How will accuracy be judged: against published reports, expert review, or the demo alone?

## Sources

Checked 10 Dec 2026.

- [US Census County Business Patterns API](https://www.census.gov/programs-surveys/cbp/data/api.html) · [2022 Economic Census API](https://api.census.gov/data/2022/ecnbasic.html) · [Economic Census release schedule](https://census.gov/programs-surveys/economic-census/year/2022/news-updates/ecdata-releases.html) · [Nonemployer Statistics API](https://www.census.gov/data/developers/data-sets/nonemp-api.2024.html)
- [BLS API limits](https://www.bls.gov/developers/api_faqs.htm)
- [SEC: Accessing EDGAR data](https://www.sec.gov/edgar/searchedgar/accessing-edgar-data.htm) · [SEC EDGAR APIs](https://sec.gov/page/edgar-application-programming-interfaces-old)
- [Eurostat API introduction](https://ec.europa.eu/eurostat/en/web/user-guides/data-browser/api-data-access/api-introduction)
- [OECD API rate limiting](https://www.oecd.org/en/data/insights/data-explainers/2024/11/Api-best-practices-and-recommendations.html)
- [World Bank Indicators API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api)
- [UN Comtrade subscriptions](https://comtradewiki.azurewebsites.net/?p=78)
- [MoSPI eSankhyiki records milestone](https://pib.gov.in/PressReleasePage.aspx?PRID=2095118) · [eSankhyiki MCP server](https://mail.mospi.gov.in/)
- [data.gov.in overview](https://atlas.co/data-portals/data-gov-in/)
- [Companies House developer guidelines](https://developer.company-information.service.gov.uk/developer-guidelines)
- [GLEIF LEI look-up API](https://www.gleif.org/en/newsroom/blog/lei-look-up-api-gleif-answers-financial-industry-calls-to-enable-faster-customized-and-automated-access-to-the-legal-entity-identifier-data-pool)
- [Data Commons REST API v2](https://docs.datacommons.org/api/rest/v2/) · [Data Commons hosted MCP server](https://blog.datacommons.org/2026/02/09/the-data-commons-mcp-server-is-now-hosted-in-the-cloud) · [Data Commons FAQ (licence)](https://datacommons.org/faq)
- [OpenAlex rate limits](https://docs.openalex.org/how-to-use-the-api/rate-limits-and-authentication)
- [Adzuna API free tier](https://jobspipe.dev/blog/adzuna-api)
- [Google Trends API alpha](https://developers.google.com/search/apis/trends)
- [Tavily API credits](https://docs.tavily.com/guides/api-credits) · [Brave Search API free tier removed](https://www.implicator.ai/brave-drops-free-search-api-tier-puts-all-developers-on-metered-billing.md)
- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Groq free tier](https://community.groq.com/t/is-there-a-free-tier-and-what-are-its-limits/790)
- [Excel custom functions runtime](https://learn.microsoft.com/vi-vn/office/dev/add-ins/excel/custom-functions-runtime)

* [BEA API user guide](https://apps.bea.gov/api/bea_web_service_api_user_guide.htm) · [BEA datasets](https://apps.bea.gov/api/signup/index.cfm) · [BEA API rate limits](https://ua-libraries-research-data-services.github.io/UALIB_ScholarlyAPI_Cookbook/overview/bea.html)
* [ILOSTAT bulk download](https://ilostat.ilo.org/data/bulk/) · [Rilostat (SDMX record cap)](https://www.vps.fmvz.usp.br:443/CRAN/web/packages/Rilostat/Rilostat.pdf)
* [UNdata API](https://data.un.org/Host.aspx?Content=API)
* [Foundation: TAM, SAM and SOM](https://foundationinc.co/lab/tam-sam-som)
* [McKinsey terms of use](https://www.mckinsey.com/terms-of-use) · [Deloitte terms of use](https://deloitte.com/us/en/legal/terms-of-use.html) · [PwC Strategy& terms of use](https://www.strategyand.pwc.com/nl/en/privacy-policy/terms-of-use.html) · [EY legal statement](https://www.ey.com/en_nz/legal-and-privacy/legal-statement)
