# Sample output: UK coffee shop market, 2026

A complete market-sizing assessment produced by TamSquare for a **service industry** (food and beverage service: coffee shops, licensed and unlicensed cafés) in **one geography** (United Kingdom), with the methodology, calculations, data sources, key assumptions and a sensitivity analysis.

| | |
| --- | --- |
| Question asked | *What is the UK market for coffee shops (licensed and unlicensed cafes) in 2026, in GBP?* |
| Estimate ID | `d81f857c-2aad-4bd6-a91b-4fd998b32f3b` (evaluation run of 11 Dec 2026) |
| Industry code (confirmed) | UK SIC 2007 **5610**, Restaurants and mobile food service activities |
| Run time | About 3 minutes from question to finished report (10:22 to 10:25) |
| Lineage check | 15 of 15 displayed numbers trace to a recorded fact or assumption (100%) |

Screens for this estimate: [walkthrough](walkthrough.md).

## 1. Result

| Measure | Low | **Base** | High | Grade |
| --- | --- | --- | --- | --- |
| TAM (total addressable market) | GBP 8.68B | **GBP 13.94B** | GBP 23.07B | D |

**How the result compares with independent figures:**

| Independent figure | Value | Our base vs it |
| --- | --- | --- |
| Independent estimate made with Microsoft Copilot for the same question (see [evaluation comparison](evaluation_copilot_comparison.md)) | GBP 12.1B | +15% |
| World Coffee Portal / Allegra, *Project Café UK 2025*: **branded** coffee shops only (11,456 outlets), a lower bound because independents are excluded | GBP 6.1B | Our low end (8.68B) sits above it, as it should for a market that includes independents |

The base case is within 15% of the independent estimate, and the published branded-only figure sits below our range as expected. The grade is D rather than higher because the two methods that set the value disagree by about 1.5x and three of the five assumptions have no direct supporting fact. The tool says this openly instead of hiding it.

## 2. Methodology

TamSquare never asks a language model for a market size. The model reads the question, proposes industry codes, plans methods and proposes assumptions with ranges. **Every number comes from an official data connector, a quoted web source or a stated assumption, and a deterministic calculator does all of the arithmetic.**

Steps for this estimate (from the Activity tab):

1. **Understand the question:** product, buyers (households, B2C), geography GB, year 2026, currency GBP.
2. **Propose industry codes:** UK SIC 2007 5610. **A person confirms the codes** before anything is fetched.
3. **Plan methods:** bottom-up, top-down, supply-side and published-figure methods.
4. **Fetch official statistics:** 12 facts from the World Bank, OECD, ILOSTAT, UNdata and Companies House.
5. **Gather supporting evidence:** web pages fetched safely, figures kept only if the number appears in a quoted sentence on the page.
6. **Propose assumptions:** each one with a low, base and high value and a written rationale linked to its supporting facts.
7. **Calculate, then triangulate and grade:** each method gives a low, base and high value, and methods are blended by weight.
8. **Write the report:** the narrative can show only numbers that are tied to a record (the citation validator rejects anything else).

### Reliability tiers and weighting rules

| Tier | Meaning | Can it set the central value? |
| --- | --- | --- |
| A | Official statistics (World Bank, OECD, national statistics offices) | Yes |
| B | Filings and registers (SEC EDGAR, Companies House) | Yes |
| C | Published research with a disclosed method | Yes, with lower weight |
| D | Press, analyst summaries, research without a traceable method | **No**: cross-check only |

Further rules applied here: a method more than 3x from the weighted median is excluded from the central value; a method resting on an "unanchored prior" (an assumption with no supporting fact) has its range widened to at least 3x and is capped at grade C.

## 3. Calculations

### Method 1: Bottom-up (weight 50%)

`TAM = buyers x adoption share x annual spend per buyer`

| Input | Low | Base | High | Source |
| --- | --- | --- | --- | --- |
| Buyers: UK population, 2025 | 69,487,000 | 69,487,000 | 69,487,000 | **Fact, tier A**: World Bank WDI, series SP.POP.TOTL (CC BY 4.0) |
| Adoption share: people who buy from a coffee shop at least weekly | 45% | 51% | 60% | Assumption, backed by 1 quoted source |
| Annual spend per buyer | GBP 250 | GBP 320 | GBP 420 | Assumption, backed by 2 quoted sources (average spend per visit about GBP 6.23, about one visit a week) |
| **Result** | **GBP 7.82B** | **GBP 11.34B** | **GBP 17.51B** | |

Base: 69,487,000 x 0.51 x 320 = **GBP 11.34B**.

### Method 2: Top-down (weight 50%)

`TAM = household final consumption expenditure x share spent in coffee shops`

| Input | Low | Base | High | Source |
| --- | --- | --- | --- | --- |
| UK household final consumption, 2025 | USD 2.42T, converted at 0.76 GBP/USD = GBP 1,837B | same | same | **Facts, tier A**: World Bank (consumption and the official exchange rate); the conversion is its own traced node |
| Share of household spending in coffee shops | 0.52% | 0.90% | 1.56% | Assumption, **unanchored prior** (no direct fact), so the range is widened to 3x |
| **Result** | **GBP 9.55B** | **GBP 16.54B** | **GBP 28.64B** | |

Base: 1,837.2B x 0.009 = **GBP 16.54B**.

### Methods shown but not used for the central value (weight 0)

| Method | Base | Why it is excluded |
| --- | --- | --- |
| Published figure: Market Data Forecast, *UK Coffee Shop Market* (USD 53.6B, scope-adjusted 95%) | GBP 38.7B | **Tier D** (method not disclosed): cross-check only, by rule |
| Supply-side: OECD SDBS turnover, ISIC 56.10, UK 2018 (GBP 43.1B, tier A) x 5% coffee-shop share | GBP 2.16B | More than 3x from the weighted median; the 5% share is an unanchored prior |

### Triangulation

`TAM = 0.5 x bottom-up + 0.5 x top-down`, applied to low, base and high separately:

| | Low | Base | High |
| --- | --- | --- | --- |
| Bottom-up | 7.82B | 11.34B | 17.51B |
| Top-down | 9.55B | 16.54B | 28.64B |
| **TAM** | **8.68B** | **13.94B** | **23.07B** |

You can check every figure in this table by hand from the inputs above. The same figures appear in the app's Calculation tab ([screenshot](images/walkthrough/08-calculation.png)).

## 4. Data sources used

| Source | Publisher | Tier | Licence | Used for |
| --- | --- | --- | --- | --- |
| World Bank Indicators API | The World Bank | A | CC BY 4.0 | Population, household consumption, GBP/USD rate |
| OECD Data Explorer (SDBS) | OECD | A | CC BY 4.0 | Restaurant and food service turnover (supply-side) |
| ILOSTAT, UNdata | ILO, UN Statistics Division | A | CC BY 4.0 / UNdata terms | Context facts fetched for the plan |
| Companies House API | Companies House (UK) | B | Public register information | Company register context |
| Web evidence (SearXNG) | Each page cited individually | D | Quoted figures only, always attributed | Spend per visit, visit frequency, the published market figure |

Each fact in the app opens a drawer with its value, period, geography, tier, licence, a link to the original, the full citation and a SHA-256 fingerprint of the raw file as retrieved ([example](images/walkthrough/07a-fact-drawer.png)).

## 5. Key assumptions

| Assumption | Low | Base | High | Evidence status |
| --- | --- | --- | --- | --- |
| Share of UK people who buy coffee from a shop at least weekly | 45% | 51% | 60% | Backed by 1 source |
| Annual spend per active buyer | GBP 250 | GBP 320 | GBP 420 | Backed by 2 sources (spend per visit times visits per year) |
| Share of household consumption spent in coffee shops | 0.52% | 0.90% | 1.56% | Unanchored prior, range widened |
| Share of the published figure that matches this market's scope | 54.85% | 95% | 100% | Unanchored prior (only affects the excluded published method) |
| Coffee shops' share of restaurant and food service turnover | 2.89% | 5% | 8.66% | Unanchored prior (only affects the excluded supply-side method) |

Other assumptions behind the estimate:

- "Coffee shop market" means consumer spending in licensed and unlicensed cafés, branded and independent.
- The 2025 population and consumption figures stand in for 2026 (the latest official year available).
- The bottom-up method counts persons, not households, and asks for spend per person. A per-household spend applied to a head count is rejected automatically.

An analyst can change any assumption in the Assumptions tab. The results recalculate at once, a new revision is created, and the old and new values are written to the audit log.

## 6. Sensitivity analysis

One assumption is moved at a time from its low to its high value, with all others held at base. The result is the TAM base, in GBP billions (base case 13.94).

| Assumption varied | TAM at low input | TAM at high input | Swing | Share of total swing |
| --- | --- | --- | --- | --- |
| Household consumption share (top-down) | 10.44 | 19.99 | **9.55** | 67% |
| Annual spend per buyer (bottom-up) | 12.70 | 15.71 | 3.01 | 21% |
| Adoption share (bottom-up) | 13.27 | 14.94 | 1.67 | 12% |
| Method weights: bottom-up only vs top-down only | 11.34 | 16.54 | 5.20 | (scenario) |
| Population (tier A fact, ±1%) | 13.88 | 13.99 | 0.11 | <1% |

```
TAM base (GBP B)    10        12        14        16        18        20
Household share     |=================================|  10.4 to 20.0
Spend per buyer               |==========|                  12.7 to 15.7
Adoption share                    |=====|                   13.3 to 14.9
Population                          |                       13.9 to 14.0
                                    ^ base 13.94
```

**What this tells an analyst:** the household consumption share in the top-down method drives about two-thirds of the uncertainty, and it is the one input with no supporting fact. The next improvement to this estimate is an official coffee-shop spending share, for example from the ONS Living Costs and Food Survey (COICOP 11.1.1, restaurants and cafés). Entering it as a fact would narrow the range and raise the grade. The tool shows where the next hour of research pays off most.

## 7. How to reproduce

With the stack running ([README](../README.md#quick-start)), from `backend/`:

```powershell
py -3.12 -m uv run python manage.py run_estimate "What is the UK market for coffee shops (licensed and unlicensed cafes) in 2026, in GBP?" --email you@company.com --auto-confirm
```

Or type the question in the web app (**New estimate**). Results vary a little from run to run, because evidence pages and the model's proposals vary. The ranges and grades are designed to show that variation honestly.
