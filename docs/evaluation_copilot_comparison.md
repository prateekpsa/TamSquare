# Evaluation: our TAM vs Copilot

How to use: for each question paste the **Copilot prompt** below plus the question into Copilot, then fill the *Copilot* rows. Then tell Claude 'compare' and it will explain the differences (scope, year, currency, method, source quality) and fix what is wrong on our side.

## Copilot prompt (same for every question)

> You are helping me sanity-check a market-size estimate. For the question below, give: (1) your best estimate of the market size as a LOW / BASE / HIGH range in the stated currency, for the stated year and geography; (2) the figure's scope (what is and is not included); (3) how you derived it (top-down, bottom-up or from a published report) with the inputs you used; (4) the 2-3 most reliable sources with links and their publication years. Say clearly if you are unsure or if figures conflict. Do not pad the range.

## us_vet_pm_software

**Question:** What is the TAM for veterinary practice-management software in the United States in 2026, in USD?

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 351.84M | USD 439.80M | USD 527.76M | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 58.86M | 0.00000 |
| published | USD 439.80M | 1.00000 |
| supply_side | USD 6.79B | 0.00000 |

Codes used: 513210, 541940, 812910 (expected hint: 541940)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## us_dental_imaging

**Question:** Estimate the 2026 US market for dental imaging equipment sold to dental offices, in USD.

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 293.08M | USD 709.76M | USD 1.78B | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 712.24M | 0.44444 |
| published | USD 1.20B | 0.00000 |
| supply_side | USD 453.65M | 0.27778 |
| top_down | USD 961.90M | 0.27778 |

Codes used: 334510, 339114, 621210 (expected hint: 621210|339114)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## us_restaurant_pos

**Question:** How big is the US market for point-of-sale systems for full-service restaurants in 2026?

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 497.00M | USD 874.49M | USD 1.79B | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | USD 256.04M | 0.61539 |
| published | USD 1.14B | 0.00000 |
| top_down | USD 1.86B | 0.38462 |

Codes used: 513210, 722511 (expected hint: 722511)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## us_pet_food

**Question:** What is the total addressable market for pet food bought by US households in 2026, in USD?

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 46.09B | USD 62.20B | USD 90.56B | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| published | USD 140.25B | 0.00000 |
| supply_side | USD 50.30B | 0.38462 |
| top_down | USD 69.64B | 0.61539 |

Codes used: 311111, 459910 (expected hint: 311111|453910)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## in_tractors

**Question:** What is the market size for agricultural tractors in India in 2026, in INR?

**Our run:** report `tractors_fix.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | INR 187.04M | INR 436.44M | INR 935.22M | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | INR 125.93M | 0.00000 |
| published | INR 438.62B | 0.00000 |
| supply_side | INR 436.44M | 1.00000 |
| top_down | INR 9.72B | 0.00000 |

Codes used: 28211, 33124, 46531 (expected hint: 28211|2821)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## in_clinic_software

**Question:** TAM for clinic management software for private clinics in India, 2026, in USD

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | USD 446.17M | USD 637.38M | USD 892.34M | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| published | USD 637.38M | 1.00000 |

Codes used: 46512, 58201, 58202 (expected hint: 8620|86201)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## gb_coffee_shops

**Question:** What is the UK market for coffee shops (licensed and unlicensed cafes) in 2026, in GBP?

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | GBP 11.70B | GBP 19.08B | GBP 31.70B | A |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | GBP 25.29B | 0.50000 |
| top_down | GBP 12.86B | 0.50000 |

Codes used: 56102, 5630 (expected hint: 56102|5610)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## gb_accounting_software

**Question:** Estimate the 2026 market for cloud accounting software for small businesses in the United Kingdom, in GBP.

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | GBP 22.79M | GBP 57.68M | GBP 117.64M | D |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | GBP 15.64M | 0.72727 |
| published | GBP 491.76M | 0.00000 |
| top_down | GBP 169.80M | 0.27273 |

Codes used: 5829, 62012, 6920 (expected hint: 62012|58290)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## de_bicycles

**Question:** What is the German market for bicycles and e-bikes in 2026, in EUR?

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | EUR 2.05B | EUR 3.44B | EUR 6.23B | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| published | EUR 99.69M | 0.00000 |
| supply_side | EUR 319.31M | 0.44444 |
| top_down | EUR 5.94B | 0.55556 |

Codes used: 30.92, 47.40, 47.63 (expected hint: 30.92|C3092)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |

## fr_es_solar_installation

**Question:** Market size for residential rooftop solar installation in France and Spain in 2026, in EUR

**Our run:** report `gate_run1.json`, status `completed`

| | Low | Base | High | Grade |
| --- | --- | --- | --- | --- |
| **Ours (TAM)** | EUR 4.11B | EUR 6.84B | EUR 12.41B | C |
| **Copilot** |  |  |  |  |

Our methods (weight 0 = shown but did not set the value):

| Method | Base | Weight |
| --- | --- | --- |
| bottom_up | EUR 23.47B | 0.00000 |
| supply_side | EUR 992.51M | 0.00000 |
| top_down | EUR 6.84B | 1.00000 |

Codes used: 41, 42.2, 68.12 (expected hint: 43.21|F4321)

| Copilot scope / method / sources | Difference and why |
| --- | --- |
|  |  |
