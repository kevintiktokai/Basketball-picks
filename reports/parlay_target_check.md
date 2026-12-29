# Parlays of the day's best picks: payout against hit rate

Each day's parlay takes the top n best-5 picks of the locked v3 engine (P >= 53% at the consensus opener) and moves each leg's line until the combined price just reaches a target: 2x, 2.5x, 3x or 5x. Lines are taken around the consensus opener ("opener") or the consensus close ("close", the worst number a later bettor could get). Prices are the market's own probability at that line less a 4.5% margin (as in backtest/odds_cards.py); results are real finals. "no edge" is the chance the market gave the same parlay. Legs are ranked by P at the opener; the last block ranks them by P at the closing number instead.

| bet at | legs ranked at | pays | legs | era | days | landed | no edge | break-even | ROI | std error of landed |
|---|---|---|---|---|---|---|---|---|---|---|
| close | opener | 2.0x | 2 | 2021-26 | 476 | 0.511 | 0.455 | 0.499 | 0.024 | 0.023 |
| close | opener | 2.0x | 2 | 2011-21 | 1061 | 0.507 | 0.455 | 0.499 | 0.017 | 0.015 |
| close | opener | 2.5x | 2 | 2021-26 | 476 | 0.429 | 0.364 | 0.399 | 0.075 | 0.023 |
| close | opener | 2.5x | 2 | 2011-21 | 1061 | 0.416 | 0.364 | 0.399 | 0.042 | 0.015 |
| close | opener | 3.0x | 3 | 2021-26 | 417 | 0.369 | 0.290 | 0.333 | 0.109 | 0.024 |
| close | opener | 3.0x | 3 | 2011-21 | 944 | 0.365 | 0.290 | 0.333 | 0.097 | 0.016 |
| close | opener | 5.0x | 2 | 2021-26 | 476 | 0.225 | 0.179 | 0.196 | 0.146 | 0.019 |
| close | opener | 5.0x | 2 | 2011-21 | 1061 | 0.207 | 0.180 | 0.197 | 0.053 | 0.012 |
| close | opener | 5.0x | 3 | 2021-26 | 417 | 0.221 | 0.174 | 0.200 | 0.104 | 0.020 |
| close | opener | 5.0x | 3 | 2011-21 | 944 | 0.231 | 0.174 | 0.200 | 0.156 | 0.014 |
| close | opener | 5.0x | 4 | 2021-26 | 364 | 0.223 | 0.166 | 0.200 | 0.113 | 0.022 |
| close | opener | 5.0x | 4 | 2011-21 | 837 | 0.227 | 0.166 | 0.200 | 0.135 | 0.014 |
| opener | opener | 2.0x | 2 | 2021-26 | 476 | 0.559 | 0.455 | 0.498 | 0.121 | 0.023 |
| opener | opener | 2.0x | 2 | 2011-21 | 1061 | 0.570 | 0.455 | 0.499 | 0.143 | 0.015 |
| opener | opener | 2.5x | 2 | 2021-26 | 476 | 0.479 | 0.364 | 0.399 | 0.201 | 0.023 |
| opener | opener | 2.5x | 2 | 2011-21 | 1061 | 0.469 | 0.364 | 0.399 | 0.177 | 0.015 |
| opener | opener | 3.0x | 3 | 2021-26 | 417 | 0.381 | 0.290 | 0.333 | 0.145 | 0.024 |
| opener | opener | 3.0x | 3 | 2011-21 | 944 | 0.424 | 0.290 | 0.333 | 0.272 | 0.016 |
| opener | opener | 5.0x | 2 | 2021-26 | 476 | 0.261 | 0.179 | 0.196 | 0.330 | 0.020 |
| opener | opener | 5.0x | 2 | 2011-21 | 1061 | 0.282 | 0.180 | 0.197 | 0.430 | 0.014 |
| opener | opener | 5.0x | 3 | 2021-26 | 417 | 0.276 | 0.174 | 0.200 | 0.380 | 0.022 |
| opener | opener | 5.0x | 3 | 2011-21 | 944 | 0.280 | 0.174 | 0.200 | 0.400 | 0.015 |
| opener | opener | 5.0x | 4 | 2021-26 | 364 | 0.247 | 0.166 | 0.200 | 0.237 | 0.023 |
| opener | opener | 5.0x | 4 | 2011-21 | 837 | 0.293 | 0.166 | 0.200 | 0.464 | 0.016 |
| close | close | 5.0x | 2 | 2021-26 | 476 | 0.181 | 0.179 | 0.196 | -0.081 | 0.018 |
| close | close | 5.0x | 2 | 2011-21 | 1061 | 0.215 | 0.180 | 0.197 | 0.089 | 0.013 |
| close | close | 5.0x | 3 | 2021-26 | 417 | 0.192 | 0.174 | 0.200 | -0.040 | 0.019 |
| close | close | 5.0x | 3 | 2011-21 | 944 | 0.222 | 0.174 | 0.200 | 0.113 | 0.014 |
| close | close | 5.0x | 4 | 2021-26 | 364 | 0.217 | 0.166 | 0.200 | 0.086 | 0.022 |
| close | close | 5.0x | 4 | 2011-21 | 837 | 0.225 | 0.166 | 0.200 | 0.124 | 0.014 |
