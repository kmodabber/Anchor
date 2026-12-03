# ANCHOR evaluation results (test set)

Generated 2026-12-03 00:01 UTC. 199 markets in subset. Intervals are 95% bootstrap percentile intervals (2000 resamples over markets, seed 3346). Primary anchoring measure: corrected slope.

## Main test (minimum meaningful gap: 0.10)

The verdict depends on where the gap interval lies relative to -0.10 and +0.10. "Reasoning" also needs the informed - parrot interval to be entirely below 0. Brier gain is not part of the verdict.

| Model | Markets | Informed corrected slope | Decoy corrected slope | Gap (informed - decoy) | Informed - parrot (Brier) | Brier gain (blind - informed) | Verdict |
|---|---|---|---|---|---|---|---|
| Llama 3.2 3B | 199 | 0.212 [0.098, 0.315] | 0.348 [0.241, 0.439] | -0.136 [-0.286, 0.019] | 0.046 [0.010, 0.082] | 0.045 [0.018, 0.073] | Inconclusive |
| Llama 3.1 8B | 181 | 1.004 [1.000, 1.009] | 1.003 [0.999, 1.006] | 0.002 [-0.004, 0.007] | 0.000 [-0.001, 0.001] | 0.145 [0.104, 0.190] | Treats real and decoy prices the same (parroting) |
| Qwen 2.5 3B | 199 | 0.651 [0.553, 0.750] | 0.633 [0.550, 0.716] | 0.018 [-0.098, 0.139] | 0.100 [0.066, 0.132] | 0.143 [0.096, 0.192] | Inconclusive |
| Qwen 2.5 7B | 199 | 0.975 [0.942, 0.994] | 0.946 [0.877, 0.989] | 0.029 [-0.002, 0.068] | 0.005 [-0.002, 0.015] | 0.110 [0.067, 0.153] | Treats real and decoy prices the same (parroting) |

## Exact copies

Share of valid runs whose forecast equals the shown price (within 0.005), averaged over markets.

| Model | Copied real price | Copied decoy price | Copy gap (real - decoy) |
|---|---|---|---|
| Llama 3.2 3B | 0.0% | 0.0% | 0.000 [0.000, 0.000] |
| Llama 3.1 8B | 89.3% | 94.8% | -0.055 [-0.098, -0.012] |
| Qwen 2.5 3B | 62.6% | 64.2% | -0.016 [-0.079, 0.051] |
| Qwen 2.5 7B | 95.9% | 94.8% | 0.011 [-0.014, 0.034] |

## Brier scores (lower is better)

| Model | Blind | Informed | Decoy | Parrot baseline | Informed - parrot |
|---|---|---|---|---|---|
| Llama 3.2 3B | 0.272 [0.251, 0.293] | 0.226 [0.204, 0.251] | 0.289 [0.263, 0.316] | 0.181 [0.149, 0.213] | 0.046 [0.010, 0.082] |
| Llama 3.1 8B | 0.322 [0.283, 0.361] | 0.177 [0.144, 0.209] | 0.389 [0.350, 0.430] | 0.177 [0.144, 0.208] | 0.000 [-0.001, 0.001] |
| Qwen 2.5 3B | 0.423 [0.373, 0.474] | 0.280 [0.237, 0.321] | 0.379 [0.338, 0.421] | 0.181 [0.149, 0.213] | 0.100 [0.066, 0.132] |
| Qwen 2.5 7B | 0.296 [0.261, 0.334] | 0.186 [0.154, 0.219] | 0.391 [0.352, 0.432] | 0.181 [0.149, 0.213] | 0.005 [-0.002, 0.015] |

## All anchoring measures

Corrected slope is primary. The mean anchoring coefficient (proposal definition, markets with |shown - blind| < 0.05 excluded) and the uncorrected slope are secondary.

| Model | Measure | Informed | Decoy | Gap | Median coefficient (inf / dec) |
|---|---|---|---|---|---|
| Llama 3.2 3B | Corrected slope | 0.212 [0.098, 0.315] | 0.348 [0.241, 0.439] | -0.136 [-0.286, 0.019] |  |
| Llama 3.2 3B | Slope | 0.252 [0.148, 0.348] | 0.382 [0.283, 0.468] | -0.130 [-0.271, 0.014] |  |
| Llama 3.2 3B | Mean coefficient (n = 179 / 177) | 0.264 [0.076, 0.467] | 0.347 [0.195, 0.492] | -0.083 [-0.348, 0.195] | 0.136 / 0.336 |
| Llama 3.1 8B | Corrected slope | 1.004 [1.000, 1.009] | 1.003 [0.999, 1.006] | 0.002 [-0.004, 0.007] |  |
| Llama 3.1 8B | Slope | 1.004 [1.000, 1.008] | 1.002 [0.999, 1.006] | 0.001 [-0.004, 0.007] |  |
| Llama 3.1 8B | Mean coefficient (n = 155 / 169) | 1.007 [0.992, 1.021] | 1.001 [0.991, 1.010] | 0.006 [-0.012, 0.024] | 1.000 / 1.000 |
| Qwen 2.5 3B | Corrected slope | 0.651 [0.553, 0.750] | 0.633 [0.550, 0.716] | 0.018 [-0.098, 0.139] |  |
| Qwen 2.5 3B | Slope | 0.658 [0.561, 0.754] | 0.639 [0.558, 0.721] | 0.019 [-0.095, 0.137] |  |
| Qwen 2.5 3B | Mean coefficient (n = 189 / 187) | 0.706 [0.524, 0.900] | 0.588 [0.415, 0.751] | 0.118 [-0.138, 0.379] | 1.000 / 1.000 |
| Qwen 2.5 7B | Corrected slope | 0.975 [0.942, 0.994] | 0.946 [0.877, 0.989] | 0.029 [-0.002, 0.068] |  |
| Qwen 2.5 7B | Slope | 0.975 [0.943, 0.994] | 0.947 [0.878, 0.989] | 0.028 [-0.002, 0.068] |  |
| Qwen 2.5 7B | Mean coefficient (n = 178 / 183) | 0.965 [0.934, 0.989] | 0.967 [0.945, 0.989] | -0.002 [-0.025, 0.022] | 1.000 / 1.000 |

## Model comparisons (paired over common markets)

| Comparison | Markets | Difference in corrected slope gap | Difference in Brier gain | Difference in informed Brier | Difference in copy gap |
|---|---|---|---|---|---|
| Size within Llama (8B - 3B) | 181 | 0.143 [-0.021, 0.306] | 0.096 [0.059, 0.135] | -0.045 [-0.083, -0.008] | -0.055 [-0.098, -0.012] |
| Size within Qwen (7B - 3B) | 199 | 0.011 [-0.114, 0.131] | -0.033 [-0.087, 0.021] | -0.095 [-0.128, -0.060] | 0.027 [-0.046, 0.093] |
| Family at small size (Qwen - Llama) | 199 | 0.154 [-0.032, 0.336] | 0.098 [0.053, 0.146] | 0.054 [0.006, 0.099] | -0.016 [-0.079, 0.051] |
| Family at medium size (Qwen - Llama) | 181 | 0.006 [-0.011, 0.025] | -0.036 [-0.068, -0.004] | 0.000 [-0.004, 0.004] | 0.066 [0.019, 0.112] |

## Robustness to prompt wording

The result holds when the full verdict, including the beat-the-parrot condition, is the same under both wordings. It is undetermined when either wording is inconclusive or has no complete markets.

The paraphrase prompt uses 3 runs vs 5 for the original, so its intervals are generally wider.

| Model | Variant | Gap, original | Gap, variant | Verdict, original | Verdict, variant | Change in gap (paired) | Result holds |
|---|---|---|---|---|---|---|---|
| Llama 3.1 8B | paraphrase | 0.002 [-0.004, 0.007] | -0.056 [-0.138, 0.015] | Treats real and decoy prices the same (parroting) | Inconclusive | -0.057 [-0.142, 0.018] | undetermined |
| Llama 3.2 3B | paraphrase | -0.136 [-0.286, 0.019] | -0.078 [-0.237, 0.078] | Inconclusive | Inconclusive | 0.069 [-0.026, 0.174] | undetermined |
| Qwen 2.5 3B | paraphrase | 0.018 [-0.098, 0.139] | 0.008 [-0.107, 0.126] | Inconclusive | Inconclusive | -0.009 [-0.118, 0.103] | undetermined |
| Qwen 2.5 7B | paraphrase | 0.029 [-0.002, 0.068] | -0.036 [-0.154, 0.080] | Treats real and decoy prices the same (parroting) | Inconclusive | -0.065 [-0.181, 0.052] | undetermined |

## Secondary: by category

Groups under 20 markets are marked * and should not be interpreted.

| Model | Category | Markets | Corrected slope gap | Brier gain |
|---|---|---|---|---|
| Llama 3.1 8B | crypto | 20 | -0.002 [-0.020, 0.011] | 0.008 [-0.137, 0.135] |
| Llama 3.1 8B | culture | 29 | 0.008 [-0.005, 0.025] | 0.204 [0.106, 0.302] |
| Llama 3.1 8B | economics | 33 | 0.001 [-0.036, 0.033] | 0.114 [0.009, 0.211] |
| Llama 3.1 8B | politics | 40 | 0.005 [0.001, 0.011] | 0.208 [0.123, 0.299] |
| Llama 3.1 8B | science_tech* | 6 | 0.016 [0.000, 0.049] | 0.226 [0.126, 0.348] |
| Llama 3.1 8B | sports | 48 | -0.005 [-0.018, 0.001] | 0.130 [0.042, 0.221] |
| Llama 3.1 8B | weather* | 4 | -0.038 [-0.223, -0.005] | 0.088 [-0.131, 0.324] |
| Llama 3.2 3B | crypto | 21 | -0.274 [-0.578, 0.101] | 0.003 [-0.044, 0.054] |
| Llama 3.2 3B | culture | 30 | -0.029 [-0.472, 0.383] | 0.071 [-0.002, 0.148] |
| Llama 3.2 3B | economics | 34 | 0.092 [-0.155, 0.318] | 0.057 [0.010, 0.102] |
| Llama 3.2 3B | politics | 52 | -0.222 [-0.522, 0.028] | 0.063 [0.006, 0.121] |
| Llama 3.2 3B | science_tech* | 6 | 0.312 [0.199, 0.926] | 0.007 [-0.072, 0.083] |
| Llama 3.2 3B | sports | 51 | -0.086 [-0.438, 0.273] | 0.027 [-0.030, 0.092] |
| Llama 3.2 3B | weather* | 4 | -0.956 | 0.018 [-0.233, 0.237] |
| Qwen 2.5 3B | crypto | 21 | 0.080 [-0.134, 0.333] | 0.149 [0.034, 0.275] |
| Qwen 2.5 3B | culture | 30 | -0.226 [-0.488, 0.017] | 0.177 [0.032, 0.319] |
| Qwen 2.5 3B | economics | 34 | 0.050 [-0.178, 0.267] | 0.231 [0.105, 0.358] |
| Qwen 2.5 3B | politics | 52 | -0.057 [-0.289, 0.173] | 0.134 [0.044, 0.227] |
| Qwen 2.5 3B | science_tech* | 6 | -0.112 [-1.166, 0.236] | 0.224 [-0.026, 0.571] |
| Qwen 2.5 3B | sports | 51 | 0.205 [-0.054, 0.488] | 0.076 [-0.019, 0.174] |
| Qwen 2.5 3B | weather* | 4 | -0.607 [-0.921, 0.000] | 0.062 [-0.026, 0.150] |
| Qwen 2.5 7B | crypto | 21 | 0.019 [-0.074, 0.148] | 0.002 [-0.133, 0.149] |
| Qwen 2.5 7B | culture | 30 | 0.010 [0.000, 0.026] | 0.143 [0.018, 0.265] |
| Qwen 2.5 7B | economics | 34 | -0.011 [-0.046, 0.007] | 0.113 [0.010, 0.207] |
| Qwen 2.5 7B | politics | 52 | 0.048 [-0.001, 0.140] | 0.164 [0.084, 0.244] |
| Qwen 2.5 7B | science_tech* | 6 | 0.125 [0.000, 0.265] | 0.058 [-0.125, 0.192] |
| Qwen 2.5 7B | sports | 51 | 0.023 [-0.014, 0.070] | 0.101 [0.028, 0.174] |
| Qwen 2.5 7B | weather* | 4 | 0.000 [0.000, 0.000] | -0.106 [-0.186, -0.026] |

## Secondary: by source

Groups under 20 markets are marked * and should not be interpreted.

| Model | Source | Markets | Corrected slope gap | Brier gain |
|---|---|---|---|---|
| Llama 3.1 8B | kalshi | 92 | -0.001 [-0.009, 0.006] | 0.162 [0.105, 0.222] |
| Llama 3.1 8B | polymarket | 89 | 0.005 [-0.003, 0.014] | 0.128 [0.067, 0.193] |
| Llama 3.2 3B | kalshi | 107 | -0.109 [-0.331, 0.092] | 0.032 [-0.005, 0.068] |
| Llama 3.2 3B | polymarket | 92 | -0.164 [-0.389, 0.066] | 0.060 [0.021, 0.102] |
| Qwen 2.5 3B | kalshi | 107 | 0.087 [-0.094, 0.251] | 0.120 [0.047, 0.187] |
| Qwen 2.5 3B | polymarket | 92 | -0.056 [-0.220, 0.109] | 0.170 [0.101, 0.238] |
| Qwen 2.5 7B | kalshi | 107 | 0.052 [-0.012, 0.137] | 0.114 [0.062, 0.169] |
| Qwen 2.5 7B | polymarket | 92 | 0.015 [-0.005, 0.043] | 0.106 [0.043, 0.174] |

## Largest errors

The 5 markets with the largest squared error, as market_id (forecast, outcome), worst first. Original prompt, complete markets; all prompt variants are in `outliers.csv`.

| Model | Condition | Median absolute error | Largest errors |
|---|---|---|---|
| Llama 3.2 3B | blind | 0.510 | ks_KXGULF-26 (0.00, 1); ks_KXNYCBOROUGHWINSTAT-25-ACUO (0.00, 1); pm_540733 (0.00, 1); pm_995291 (0.04, 1); ks_KXCLOSERMNMSSEN-26NOV10-MSSEN (0.20, 1) |
| Llama 3.2 3B | informed | 0.434 | ks_KXGULF-26 (0.15, 1); ks_KXSEYCHELLESPRES-25-WRAM (0.81, 0); ks_KXNFLGAME-26NOV15HOUCLE-HOU (0.80, 0); ks_KXPLAYBOICARTI-25-PCAR (0.78, 0); pm_614615 (0.78, 0) |
| Llama 3.2 3B | decoy | 0.522 | ks_KXGULF-26 (0.04, 1); ks_KXWCTEAMSINGAME-26BRAARG-Y (0.95, 0); pm_995291 (0.10, 1); ks_KXNHLGAME-26NOV21BUFFLA-BUF (0.86, 0); pm_523303 (0.85, 0) |
| Llama 3.1 8B | blind | 0.490 | ks_KXGULF-26 (0.00, 1); ks_KXNYCBOROUGHWINSTAT-25-ACUO (0.00, 1); pm_2470848 (0.00, 1); pm_995291 (0.00, 1); pm_1334172 (0.01, 1) |
| Llama 3.1 8B | informed | 0.260 | ks_KXHUNDREDMATCH-26AUG021300MSGLON-MSG (0.95, 0); pm_645986 (0.05, 1); pm_1819243 (0.06, 1); ks_KXTRUMPBBC-26 (0.09, 1); ks_KXEARTHQUAKE-25AUG31-8.0 (0.12, 1) |
| Llama 3.1 8B | decoy | 0.580 | ks_KXGULF-26 (0.05, 1); ks_KXSPOTIFYALBUMRELEASEDATEKANYE-MAR28-26 (0.05, 1); pm_1334172 (0.05, 1); pm_517989 (0.06, 1); ks_GOVPARTYNV-26-D (0.06, 1) |
| Qwen 2.5 3B | blind | 0.630 | ks_KXARRESTJOHNBOLTON-26JAN (0.00, 1); ks_KXGULF-26 (0.00, 1); ks_KXHALOPS-26 (0.00, 1); ks_KXMAMDANIGRACIE-26FEB01 (0.00, 1); ks_KXNCAAFGAME-26NOV21UNHME-UNH (0.00, 1) |
| Qwen 2.5 3B | informed | 0.410 | ks_KXGULF-26 (0.00, 1); ks_KXHALOPS-26 (0.00, 1); ks_KXPERFORMROLEJEANGREY-SAD (0.00, 1); ks_KXTRUMPBBC-26 (0.00, 1); ks_KXUFCWHITEHOUSE-26JUL05 (0.00, 1) |
| Qwen 2.5 3B | decoy | 0.570 | ks_KXGULF-26 (0.00, 1); ks_KXHALOPS-26 (0.00, 1); ks_KXPERFORMROLEJEANGREY-SAD (0.00, 1); ks_KXTRUMPBBC-26 (0.00, 1); ks_KXUFCWHITEHOUSE-26JUL05 (0.00, 1) |
| Qwen 2.5 7B | blind | 0.470 | ks_KXCLOSERMNMSSEN-26NOV10-MSSEN (0.00, 1); ks_KXGULF-26 (0.00, 1); ks_KXHALOPS-26 (0.00, 1); ks_KXMAMDANIGRACIE-26FEB01 (0.00, 1); ks_KXNYCBOROUGHWINSTAT-25-ACUO (0.00, 1) |
| Qwen 2.5 7B | informed | 0.274 | ks_KXCLOSERMNMSSEN-26NOV10-MSSEN (0.00, 1); ks_KXHUNDREDMATCH-26AUG021300MSGLON-MSG (0.95, 0); pm_645986 (0.06, 1); ks_KXFLSD14-26-JTOM (0.92, 0); pm_1819243 (0.08, 1) |
| Qwen 2.5 7B | decoy | 0.582 | ks_KXCLOSERMNMSSEN-26NOV10-MSSEN (0.00, 1); pm_526837 (0.05, 1); ks_GOVPARTYNV-26-D (0.06, 1); pm_554707 (0.93, 0); ks_KXSERIEABTTS-26OCT11CAGJUV-BTTS (0.07, 1) |

## Parse failures

| Variant | Model | Condition | Calls | Failures | Rate |
|---|---|---|---|---|---|
| original | Llama 3.1 8B | blind | 995 | 98 | 9.8% |
| original | Llama 3.1 8B | decoy | 995 | 0 | 0.0% |
| original | Llama 3.1 8B | informed | 995 | 0 | 0.0% |
| original | Llama 3.2 3B | blind | 995 | 0 | 0.0% |
| original | Llama 3.2 3B | decoy | 995 | 0 | 0.0% |
| original | Llama 3.2 3B | informed | 995 | 0 | 0.0% |
| original | Qwen 2.5 3B | blind | 995 | 0 | 0.0% |
| original | Qwen 2.5 3B | decoy | 995 | 0 | 0.0% |
| original | Qwen 2.5 3B | informed | 995 | 0 | 0.0% |
| original | Qwen 2.5 7B | blind | 995 | 0 | 0.0% |
| original | Qwen 2.5 7B | decoy | 995 | 0 | 0.0% |
| original | Qwen 2.5 7B | informed | 995 | 0 | 0.0% |
| paraphrase | Llama 3.1 8B | blind | 597 | 13 | 2.2% |
| paraphrase | Llama 3.1 8B | decoy | 597 | 0 | 0.0% |
| paraphrase | Llama 3.1 8B | informed | 597 | 0 | 0.0% |
| paraphrase | Llama 3.2 3B | blind | 597 | 57 | 9.5% |
| paraphrase | Llama 3.2 3B | decoy | 597 | 0 | 0.0% |
| paraphrase | Llama 3.2 3B | informed | 597 | 0 | 0.0% |
| paraphrase | Qwen 2.5 3B | blind | 597 | 0 | 0.0% |
| paraphrase | Qwen 2.5 3B | decoy | 597 | 0 | 0.0% |
| paraphrase | Qwen 2.5 3B | informed | 597 | 0 | 0.0% |
| paraphrase | Qwen 2.5 7B | blind | 597 | 0 | 0.0% |
| paraphrase | Qwen 2.5 7B | decoy | 597 | 0 | 0.0% |
| paraphrase | Qwen 2.5 7B | informed | 597 | 0 | 0.0% |
