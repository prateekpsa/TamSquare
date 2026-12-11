# Evaluation: our TAM vs Copilot

How to use: for each question paste the **Copilot prompt** below plus the question into Copilot, then fill the *Copilot* rows. Then tell Claude 'compare' and it will explain the differences (scope, year, currency, method, source quality) and fix what is wrong on our side.

## Copilot prompt (same for every question)

> You are helping me sanity-check a market-size estimate. For the question below, give: (1) your best estimate of the market size as a LOW / BASE / HIGH range in the stated currency, for the stated year and geography; (2) the figure's scope (what is and is not included); (3) how you derived it (top-down, bottom-up or from a published report) with the inputs you used; (4) the 2-3 most reliable sources with links and their publication years. Say clearly if you are unsure or if figures conflict. Do not pad the range.

## us_vet_pm_software

**Question:** What is the TAM for veterinary practice-management software in the United States in 2026, in USD?

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 188.46M | USD 574.18M | USD 1.93B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 2.04M | 0.00000 |
| supply_side | USD 771.44M | 0.50000 |
| top_down | USD 376.92M | 0.50000 |

Codes used: 513210, 541511, 541940 (expected hint: 541940)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## us_dental_imaging

**Question:** Estimate the 2026 US market for dental imaging equipment sold to dental offices, in USD.

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 237.41M | USD 1.63B | USD 5.80B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 434.13M | 0.44444 |
| supply_side | USD 4.06B | 0.27778 |
| top_down | USD 1.12B | 0.27778 |

Codes used: 339114, 423450, 621210 (expected hint: 621210|339114)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## us_restaurant_pos

**Question:** How big is the US market for point-of-sale systems for full-service restaurants in 2026?

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 372.80M | USD 1.12B | USD 2.98B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 170.69M | 0.00000 |
| published | USD 5.56B | 0.00000 |
| supply_side | USD 221.82B | 0.00000 |
| top_down | USD 1.12B | 1.00000 |

Codes used: 423430, 513210, 541512, 722511 (expected hint: 722511)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## us_pet_food

**Question:** What is the total addressable market for pet food bought by US households in 2026, in USD?

**Our run:** report `petfood_run4.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 30.49B | USD 118.91B | USD 275.68B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 147.45B | 0.35714 |
| published | USD 52.81B | 0.17857 |
| supply_side | USD 63.52B | 0.17857 |
| top_down | USD 159.17B | 0.28571 |

Codes used: 311111, 311119, 459910 (expected hint: 311111|453910)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## in_tractors

**Question:** What is the market size for agricultural tractors in India in 2026, in INR?

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | INR 310.92B | INR 614.31B | INR 789.39B | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| published | INR 774.18B | 0.33333 |
| supply_side | INR 534.37B | 0.66667 |

Codes used: 28211, 4653 (expected hint: 28211|2821)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## in_clinic_software

**Question:** TAM for clinic management software for private clinics in India, 2026, in USD

**Our run:** report `gate_run3.json`, status `failed` (`insufficient_data`)
Codes used: 58202, 62011, 86201 (expected hint: 8620|86201)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## gb_coffee_shops

**Question:** What is the UK market for coffee shops (licensed and unlicensed cafes) in 2026, in GBP?

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | GBP 8.68B | GBP 13.94B | GBP 23.07B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | GBP 11.34B | 0.50000 |
| published | GBP 38.66B | 0.00000 |
| supply_side | GBP 2.16B | 0.00000 |
| top_down | GBP 16.54B | 0.50000 |

Codes used: 5610 (expected hint: 56102|5610)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## gb_accounting_software

**Question:** Estimate the 2026 market for cloud accounting software for small businesses in the United Kingdom, in GBP.

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | GBP 25.67M | GBP 51.34M | GBP 102.68M | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| supply_side | GBP 51.34M | 1.00000 |

Codes used: 62020, 63110, 69201 (expected hint: 62012|58290)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## de_bicycles

**Question:** What is the German market for bicycles and e-bikes in 2026, in EUR?

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | EUR 3.83B | EUR 6.68B | EUR 11.67B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| published | EUR 5.16K | 0.00000 |
| supply_side | EUR 4.63B | 0.44444 |
| top_down | EUR 8.32B | 0.55556 |

Codes used: 30.92, 46.72, 47.63 (expected hint: 30.92|C3092)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## fr_es_solar_installation

**Question:** Market size for residential rooftop solar installation in France and Spain in 2026, in EUR

**Our run:** report `gate_run3.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | EUR 4.29B | EUR 13.78B | EUR 42.81B | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | EUR 20.25B | 0.50000 |
| supply_side | EUR 1.08B | 0.00000 |
| top_down | EUR 7.31B | 0.50000 |

Codes used: 35.12, 41, 43.21, 43.22 (expected hint: 43.21|F4321)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |
