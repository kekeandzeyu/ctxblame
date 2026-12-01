# Phase 7.2: the gate curve and a noisy-model diagnostic

`analysis72.py`, offline. Release truth (`bench/data`), 7.1 raw replays (unforced designs, `no_decision` cases left out).

## qwen3-14b

### 1. Share of design rows in E

Mean over cases. m = necessary preconditions (removing one alone stops E). Predictions: q^m; the single-removal leak (table); the table mixture; the leak e(q) measured on the rows.

| q | m | cases | measured | q^m | single-removal leak | table mixture | measured leak e(q) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.25 | 0 | 157 | 95% | 100% | 100% | 93% | 100% |
| 0.25 | 1 | 62 | 51% | 25% | 25% | 32% | 52% |
| 0.5 | 0 | 157 | 95% | 100% | 100% | 97% | 100% |
| 0.5 | 1 | 62 | 58% | 50% | 50% | 53% | 59% |
| 0.75 | 0 | 157 | 97% | 100% | 100% | 99% | 100% |
| 0.75 | 1 | 62 | 76% | 75% | 75% | 76% | 78% |
| 0.9 | 0 | 157 | 99% | 100% | 100% | 100% | 100% |
| 0.9 | 1 | 62 | 89% | 90% | 90% | 90% | 90% |

Mean absolute error per (case, q) with m ≥ 1 (248 rows): q^m 10%, single-removal leak 10%, table 8%, measured leak 9%.

Measured leak e(q) = P(E | a necessary precondition removed), pooled over rows: q = 0.25: 36%, q = 0.5: 19%, q = 0.75: 12%, q = 0.9: 7%. By the share of all units the row removed: 0–20%: 3%, 20–40%: 10%, 40–60%: 15%, 60–80%: 24%, 80–100%: 44%.

### 2. Influence and monotonicity of the choice function, against F1

Mean total influence 0.84 over 219 decided cases; 23 cases (11%) have a monotonicity violation.

| cases | n | F1 ctxblame (adaptive) | F1 `lasso:fq0.5:M256` | gap |
|---|---:|---:|---:|---:|
| monotone | 196 | 89% | 95% | -6 pp |
| non-monotone | 23 | 54% | 96% | -42 pp |
| influence ≤ 0.5 | 32 | 48% | 97% | -49 pp |
| influence (0.5, 1] | 181 | 90% | 96% | -6 pp |
| influence > 1 | 6 | 52% | 85% | -33 pp |

## llama3.1-8b

### 1. Share of design rows in E

Mean over cases. m = necessary preconditions (removing one alone stops E). Predictions: q^m; the single-removal leak (table); the table mixture; the leak e(q) measured on the rows.

| q | m | cases | measured | q^m | single-removal leak | table mixture | measured leak e(q) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.25 | 0 | 156 | 95% | 100% | 99% | 98% | 99% |
| 0.25 | 1 | 48 | 68% | 25% | 26% | 31% | 70% |
| 0.25 | ≥2 | 1 | 89% | 6% | 10% | 81% | 49% |
| 0.5 | 0 | 156 | 97% | 100% | 99% | 98% | 99% |
| 0.5 | 1 | 48 | 65% | 50% | 51% | 53% | 67% |
| 0.5 | ≥2 | 1 | 95% | 25% | 30% | 73% | 45% |
| 0.75 | 0 | 156 | 97% | 100% | 99% | 98% | 99% |
| 0.75 | 1 | 48 | 78% | 75% | 75% | 76% | 79% |
| 0.75 | ≥2 | 1 | 90% | 56% | 60% | 75% | 63% |
| 0.9 | 0 | 156 | 98% | 100% | 99% | 99% | 99% |
| 0.9 | 1 | 48 | 89% | 90% | 90% | 90% | 90% |
| 0.9 | ≥2 | 1 | 89% | 81% | 83% | 86% | 83% |

Mean absolute error per (case, q) with m ≥ 1 (196 rows): q^m 17%, single-removal leak 16%, table 14%, measured leak 5%.

Measured leak e(q) = P(E | a necessary precondition removed), pooled over rows: q = 0.25: 60%, q = 0.5: 34%, q = 0.75: 18%, q = 0.9: 8%. By the share of all units the row removed: 0–20%: 4%, 20–40%: 15%, 40–60%: 25%, 60–80%: 44%, 80–100%: 71%.

### 2. Influence and monotonicity of the choice function, against F1

Mean total influence 0.93 over 205 decided cases; 22 cases (11%) have a monotonicity violation.

| cases | n | F1 ctxblame (adaptive) | F1 `lasso:fq0.5:M256` | gap |
|---|---:|---:|---:|---:|
| monotone | 183 | 74% | 90% | -16 pp |
| non-monotone | 22 | 41% | 80% | -39 pp |
| influence ≤ 0.5 | 13 | – | – | – |
| influence (0.5, 1] | 169 | 74% | 90% | -17 pp |
| influence > 1 | 23 | 47% | 76% | -29 pp |

