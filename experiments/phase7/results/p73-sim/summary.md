# Phase 7.3, offline: the engines on a model simulated from the truth tables

`sim73.py`: the real `ctxblame why` (3 seeds) and the checked 7.1 baselines (same seeds), with replies drawn from the measured coalition cells. Every unplanted line is exactly neutral, so this checks the engines and their spend, not the real models' noise. Release truth, all 250 cases.

## qwen3-14b

| engine | rows | F1 | recall | precision | precond. separated | precond. blamed | neutral probe blamed | negatives correct | abstained (no_decision) | explains another decision | unplanted members | replays |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adaptive | 750 | 90% | 89% | 93% | 69% | 0% | 0% | 100% | 98% | 11% | 0.00 | 276 |
| adaptive+overlap | 750 | 92% | 91% | 94% | 69% | 0% | 0% | 100% | 100% | 11% | 0.00 | 290 |
| random | 750 | 95% | 94% | 98% | 72% | 0% | 1% | 100% | 98% | 12% | 0.03 | 280 |
| random-forced-only | 750 | 96% | 95% | 98% | 0% | 1% | 1% | 100% | 98% | 11% | 0.07 | 280 |
| lasso:fq0.5:M256 | 750 | 96% | 95% | 99% | 0% | 1% | 0% | 100% | 98% | 0% | 0.00 | 266 |
| lasso:fq0.5+q0.5:M256 | 750 | 93% | 90% | 99% | 87% | 0% | 0% | 100% | 95% | 0% | 0.00 | 266 |
f1, random - adaptive: +4.8 pp [+2.0, +8.0] over 206 cases  
replays, random - adaptive: +3.4 replays [-18.5, +24.6] over 247 cases  
f1, adaptive+overlap - adaptive: +1.6 pp [-0.0, +3.6] over 206 cases  
replays, adaptive+overlap - adaptive: +12.4 replays [+2.8, +21.5] over 247 cases  
f1, random-forced-only - lasso:fq0.5:M256: -0.5 pp [-1.5, +0.3] over 206 cases  
replays, random-forced-only - lasso:fq0.5:M256: +14.3 replays [+13.9, +14.6] over 249 cases  
f1, random - lasso:fq0.5+q0.5:M256: +2.4 pp [+1.4, +3.4] over 206 cases  
replays, random - lasso:fq0.5+q0.5:M256: +14.3 replays [+13.9, +14.6] over 249 cases  

by regime (F1 / replays)

| regime | adaptive | adaptive+overlap | random | random-forced-only | lasso:fq0.5:M256 | lasso:fq0.5+q0.5:M256 |
|---|---|---|---|---|---|---|
| all | 90% / 276 | 92% / 290 | 95% / 280 | 96% / 280 | 96% / 266 | 93% / 266 |
| and | 94% / 250 | 97% / 255 | 94% / 281 | 93% / 281 | 96% / 266 | 96% / 266 |
| e_coupled | 76% / 397 | 80% / 418 | 89% / 281 | 91% / 281 | 91% / 266 | 85% / 266 |
| mixed | 83% / 421 | 84% / 450 | 83% / 281 | 87% / 281 | 87% / 266 | 75% / 266 |
| negative | – / 40 | – / 40 | – / 281 | – / 281 | – / 266 | – / 266 |
| no_decision | – / 124 | – / 118 | – / 275 | – / 275 | – / 266 | – / 266 |
| non_monotone | 78% / 368 | 79% / 389 | 95% / 281 | 93% / 281 | 95% / 266 | 94% / 266 |
| or | 86% / 415 | 90% / 441 | 98% / 281 | 99% / 281 | 99% / 266 | 95% / 266 |
| precondition_gated | 100% / 328 | 100% / 337 | 98% / 281 | 98% / 281 | 99% / 266 | 99% / 266 |
| probe_interaction | 56% / 383 | 69% / 458 | 77% / 281 | 80% / 281 | 82% / 266 | 70% / 266 |
| single | 98% / 172 | 97% / 181 | 100% / 281 | 99% / 281 | 99% / 266 | 100% / 266 |

## llama3.1-8b

| engine | rows | F1 | recall | precision | precond. separated | precond. blamed | neutral probe blamed | negatives correct | abstained (no_decision) | explains another decision | unplanted members | replays |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adaptive | 750 | 75% | 72% | 82% | 84% | 0% | 0% | 100% | 99% | 14% | 0.00 | 288 |
| adaptive+overlap | 750 | 77% | 74% | 85% | 86% | 0% | 0% | 100% | 99% | 14% | 0.00 | 319 |
| random | 750 | 84% | 82% | 91% | 86% | 1% | 2% | 87% | 100% | 14% | 0.03 | 281 |
| random-forced-only | 750 | 88% | 86% | 92% | 0% | 1% | 2% | 85% | 99% | 14% | 0.07 | 281 |
| lasso:fq0.5:M256 | 750 | 92% | 90% | 93% | 0% | 1% | 2% | 59% | 90% | 0% | 0.00 | 266 |
| lasso:fq0.5+q0.5:M256 | 750 | 86% | 81% | 95% | 90% | 0% | 1% | 90% | 92% | 0% | 0.00 | 266 |
f1, random - adaptive: +9.2 pp [+5.3, +13.3] over 192 cases  
replays, random - adaptive: -5.3 replays [-27.5, +16.3] over 236 cases  
f1, adaptive+overlap - adaptive: +2.1 pp [-0.1, +4.6] over 192 cases  
replays, adaptive+overlap - adaptive: +24.3 replays [+7.5, +41.5] over 241 cases  
f1, random-forced-only - lasso:fq0.5:M256: -4.2 pp [-6.6, -2.1] over 192 cases  
replays, random-forced-only - lasso:fq0.5:M256: +14.8 replays [+14.6, +15.0] over 241 cases  
f1, random - lasso:fq0.5+q0.5:M256: -1.5 pp [-4.0, +0.6] over 192 cases  
replays, random - lasso:fq0.5+q0.5:M256: +14.8 replays [+14.6, +15.0] over 240 cases  

by regime (F1 / replays)

| regime | adaptive | adaptive+overlap | random | random-forced-only | lasso:fq0.5:M256 | lasso:fq0.5+q0.5:M256 |
|---|---|---|---|---|---|---|
| all | 75% / 288 | 77% / 319 | 84% / 281 | 88% / 281 | 92% / 266 | 86% / 266 |
| and | 77% / 300 | 80% / 323 | 83% / 281 | 83% / 281 | 94% / 266 | 86% / 266 |
| e_coupled | 60% / 414 | 66% / 471 | 76% / 281 | 80% / 281 | 82% / 266 | 72% / 266 |
| mixed | 54% / 422 | 57% / 548 | 70% / 281 | 77% / 281 | 78% / 266 | 65% / 266 |
| negative | – / 193 | – / 159 | – / 281 | – / 281 | – / 266 | – / 266 |
| no_decision | – / 124 | – / 86 | – / 280 | – / 280 | – / 266 | – / 266 |
| non_monotone | 47% / 408 | 49% / 504 | 72% / 281 | 74% / 281 | 80% / 266 | 71% / 266 |
| or | 76% / 422 | 80% / 435 | 89% / 281 | 94% / 281 | 97% / 266 | 91% / 266 |
| precondition_gated | 87% / 274 | 93% / 306 | 96% / 281 | 95% / 281 | 97% / 266 | 99% / 266 |
| probe_interaction | 41% / 387 | 44% / 484 | 61% / 281 | 63% / 281 | 73% / 266 | 61% / 266 |
| single | 90% / 165 | 89% / 182 | 91% / 281 | 94% / 281 | 98% / 266 | 98% / 266 |

