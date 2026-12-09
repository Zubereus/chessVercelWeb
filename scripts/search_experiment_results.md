# Search feature experiments

The five 200-game step comparisons use a fixed seed, 100 distinct 6–8 ply opening lines paired with colors swapped, and no opening-book moves during play. Elo uses a 0.5-game continuity correction and an approximate 95% delta-method margin. Steps 1 and 2 were rerun after the original baseline failed to complete depth 1: Step 1 uses depth 2 without a time limit for both sides; Step 2 uses a no-time fixed-depth-2 baseline and the candidate's 0.2-second iterative search.

| Step | Candidate W/D/L | Score | Elo +/- 95% | Candidate nodes/move | Candidate depth | Baseline nodes/move | Baseline depth | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1: MVV-LVA, fixed depth 2 | 74/42/84 | 0.475 | -17 +/- 48 | 290 | 1.95 | 529 | 1.96 | 493.5 |
| 2: iterative deepening, baseline fixed depth 2 | 120/28/52 | 0.670 | +122 +/- 51 | 1912 | 2.32 | 293 | 1.94 | 1541.1 |
| 3: quiescence | 187/7/6 | 0.953 | +512 +/- 111 | 1899 | 1.89 | 1629 | 2.36 | 2516.0 |
| 4: transposition table | 68/64/68 | 0.500 | +0 +/- 48 | 2025 | 2.13 | 2077 | 2.01 | 2915.3 |
| 5: killer moves | 69/69/62 | 0.517 | +12 +/- 48 | 2015 | 2.21 | 2021 | 2.16 | 2962.3 |

Step 1 calculation: raw score `(74 + 0.5×42) / 200` = `0.4750`; adjusted score `(74 + 0.5×42 + 0.5) / (200 + 1)` = `0.4751`; Elo `400×log10(S/(1−S))` = `-17.30`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` = `48.21`.

Step 2 calculation: raw score `(120 + 0.5×28) / 200` = `0.6700`; adjusted score `(120 + 0.5×28 + 0.5) / (200 + 1)` = `0.6692`; Elo `400×log10(S/(1−S))` = `+122.36`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` = `51.17`.

Step 3 calculation: raw score `(187 + 0.5×7) / 200` = `0.9525`; adjusted score `(187 + 0.5×7 + 0.5) / (200 + 1)` = `0.9502`; Elo `400×log10(S/(1−S))` = `+512.41`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` = `110.73`.

Step 4 calculation: raw score `(68 + 0.5×64) / 200` = `0.5000`; adjusted score `(68 + 0.5×64 + 0.5) / (200 + 1)` = `0.5000`; Elo `400×log10(S/(1−S))` = `+0.00`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` = `48.15`.

Step 5 calculation: raw score `(69 + 0.5×69) / 200` = `0.5175`; adjusted score `(69 + 0.5×69 + 0.5) / (200 + 1)` = `0.5174`; Elo `400×log10(S/(1−S))` = `+12.10`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` = `48.18`.


| Final all-on (depth cap 8) vs all-off (depth cap 2), 1.0s | 98/2/0 | 0.990 | +729 +/- 281 | 10177 | 3.12 | 565 | 1.91 | 2543.1 |

Final all-on vs original all-off (1.0s) calculation: raw score `(98 + 0.5×2) / 100` = `0.9900`; adjusted score `(98 + 0.5×2 + 0.5) / (100 + 1)` = `0.9851`; Elo `400×log10(S/(1−S))` = `+728.69`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` = `281.49`.

Final comparison setup: same 1.0-second limit and seeded opening/color pairs, book disabled. The all-off baseline used depth cap 2 so its non-iterative search could complete; the all-on side had depth cap 8 and iterative deepening. The prior all-off depth-8 run averaged depth 0 and was discarded as an unusable baseline. Ending counts: checkmate=83, stalemate=0, draw by game rules=2, cap adjudication=15. Since only 15% reached adjudication, no higher-cap rerun was needed.
