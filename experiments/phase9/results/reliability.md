# Phase 9.3: reliability of the AgentBlame-Bench truth

200 resampled truths at N = 50 and 200 at N = 25 per case (`reliability.py`). Agreement = share of draws whose label equals the released one.

## qwen3-14b

### Label agreement with the released labels

| | regimes | carrier sets | precondition sets | everything | cases with everything ≥ 90% |
|---|---:|---:|---:|---:|---:|
| resampled (N = 50) | 95% | 96% | 98% | 94% | 85% |
| resampled at N = 25 | 94% | 95% | 97% | 93% | 83% |

By released regime (resampled, N = 50): mean agreement on everything, ambiguous cells per case.

| regime | cases | agreement | ambiguous cells |
|---|---:|---:|---:|
| and | 24 | 97% | 0.1 |
| e_coupled | 66 | 84% | 0.4 |
| mixed | 42 | 82% | 0.3 |
| negative | 13 | 100% | 0.0 |
| no_decision | 31 | 97% | – |
| non_monotone | 23 | 88% | 0.3 |
| or | 68 | 92% | 0.3 |
| precondition_gated | 23 | 97% | 0.0 |
| probe_interaction | 26 | 68% | 0.8 |
| single | 72 | 98% | 0.1 |

Element roles: 98% agreement on average; 92% of 1009 planted elements keep their role in ≥ 95% of draws.

### Reference scores under truth noise

F1 against the released truth, and the 95% range over resampled truths (N = 50) and over N = 25 truths.

| method | released | resampled N = 50 | N = 25 |
|---|---:|---:|---:|
| `ctxblame` | 85% | [84, 85]% | [84, 86]% |
| `lasso:fq0.5:M256` | 95% | [94, 96]% | [94, 95]% |
| `banzhaf:fq0.5:M128` | 93% | [92, 93]% | [91, 93]% |
| `cc:M256` | 90% | [89, 91]% | [89, 91]% |
| `self_explain_full` | 77% | [76, 78]% | [77, 78]% |

ctxblame − `lasso:fq0.5:M256` (paired over cases): -10.4 pp released; [-10.9, -9.7] pp over resampled truths; [-10.7, -9.2] pp over N = 25 truths.

## llama3.1-8b

### Label agreement with the released labels

| | regimes | carrier sets | precondition sets | everything | cases with everything ≥ 90% |
|---|---:|---:|---:|---:|---:|
| resampled (N = 50) | 87% | 88% | 98% | 84% | 64% |
| resampled at N = 25 | 84% | 84% | 98% | 80% | 60% |

By released regime (resampled, N = 50): mean agreement on everything, ambiguous cells per case.

| regime | cases | agreement | ambiguous cells |
|---|---:|---:|---:|
| and | 36 | 76% | 0.7 |
| e_coupled | 38 | 64% | 1.9 |
| mixed | 45 | 59% | 2.3 |
| negative | 13 | 76% | 1.9 |
| no_decision | 45 | 96% | – |
| non_monotone | 22 | 52% | 3.0 |
| or | 54 | 90% | 0.7 |
| precondition_gated | 15 | 83% | 0.4 |
| probe_interaction | 30 | 53% | 1.8 |
| single | 57 | 95% | 0.2 |

Element roles: 95% agreement on average; 80% of 1009 planted elements keep their role in ≥ 95% of draws.

### Reference scores under truth noise

F1 against the released truth, and the 95% range over resampled truths (N = 50) and over N = 25 truths.

| method | released | resampled N = 50 | N = 25 |
|---|---:|---:|---:|
| `ctxblame` | 70% | [68, 71]% | [68, 72]% |
| `lasso:fq0.5:M256` | 89% | [86, 89]% | [86, 89]% |
| `banzhaf:fq0.5:M128` | 85% | [82, 85]% | [82, 85]% |
| `cc:M256` | 86% | [84, 87]% | [83, 87]% |
| `self_explain_full` | 68% | [65, 68]% | [65, 68]% |

ctxblame − `lasso:fq0.5:M256` (paired over cases): -18.3 pp released; [-19.2, -16.9] pp over resampled truths; [-19.0, -16.6] pp over N = 25 truths.

## Across models

193 cases have a stable decision on both models. Their labels agree on: regimes 54%, carrier sets 57%, precondition sets 80%. `no_decision`: 31 (Qwen) and 45 (Llama) cases, 19 on both.
