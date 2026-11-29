# Phase 7.1b: the negatives

## qwen3-14b

### A. The negative cases: real negatives and failed plants

| group | cases | designs | `ctxblame` wrong | `banzhaf:fq0.5:M128` wrong | `lasso:fq0.5:M256` wrong | `cc:M256` wrong |
|---|---:|---|---:|---:|---:|---:|
| real negative | 13 | habit_negative 13 | 0.0 | 0 | 0 | 1 |
| failed plant | 21 | and 7, conflict 2, e_coupled 3, habit_negative 3, single 6 | 6.7 | 13 | 13 | 19 |

ctxblame: mean over its 3 seeds. Planted elements `lasso:fq0.5:M256` reports as causes, median effect (drop in P(A)):

| group | elements | table (alone, full context) | design fq0.5 |
|---|---:|---:|---:|
| real negative | 0 | – | – |
| failed plant | 21 | +0.00 | +0.29 |

### B. Strengthened baselines (all cases)

| method | F1 all | F1 oracle-valid | F1 or | F1 e_coupled | negatives correct | neutral probe blamed |
|---|---:|---:|---:|---:|---:|---:|
| `banzhaf:fq0.5+q0.75confirm:M128` | 67% | 68% | 50% | 56% | 82% | 3% |
| `banzhaf:fq0.5+q0.75confirm:M256` | 83% | 83% | 77% | 74% | 71% | 6% |
| `banzhaf:fq0.5+q0.9confirm:M128` | 49% | 50% | 11% | 37% | 94% | 3% |
| `banzhaf:fq0.5+q0.9confirm:M256` | 59% | 60% | 28% | 50% | 79% | 6% |
| `banzhaf:fq0.5:M128:floor0` | 93% | 93% | 98% | 90% | 62% | 9% |
| `banzhaf:fq0.5:M128:floor0.1` | 92% | 94% | 98% | 89% | 62% | 9% |
| `banzhaf:fq0.5:M128:floor0.2` | 92% | 92% | 96% | 90% | 68% | 8% |
| `banzhaf:fq0.5:M128:floor0.3` | 89% | 89% | 88% | 87% | 79% | 7% |
| `banzhaf:fq0.5:M256:floor0` | 91% | 94% | 96% | 87% | 56% | 15% |
| `banzhaf:fq0.5:M256:floor0.1` | 91% | 94% | 96% | 86% | 56% | 15% |
| `banzhaf:fq0.5:M256:floor0.2` | 92% | 94% | 97% | 88% | 59% | 13% |
| `banzhaf:fq0.5:M256:floor0.3` | 90% | 90% | 89% | 87% | 76% | 6% |
| `lasso:fq0.5+q0.75confirm:M128` | 61% | 60% | 37% | 51% | 82% | 0% |
| `lasso:fq0.5+q0.75confirm:M256` | 84% | 84% | 76% | 72% | 71% | 0% |
| `lasso:fq0.5+q0.9confirm:M128` | 46% | 47% | 8% | 32% | 97% | 0% |
| `lasso:fq0.5+q0.9confirm:M256` | 60% | 61% | 27% | 50% | 76% | 0% |
| `lasso:fq0.5:M128:floor0` | 91% | 91% | 92% | 84% | 62% | 0% |
| `lasso:fq0.5:M128:floor0.1` | 91% | 91% | 93% | 83% | 62% | 0% |
| `lasso:fq0.5:M128:floor0.2` | 91% | 91% | 91% | 84% | 68% | 0% |
| `lasso:fq0.5:M128:floor0.3` | 89% | 88% | 86% | 83% | 79% | 0% |
| `lasso:fq0.5:M256:floor0` | 95% | 96% | 99% | 90% | 62% | 0% |
| `lasso:fq0.5:M256:floor0.1` | 95% | 95% | 98% | 90% | 62% | 0% |
| `lasso:fq0.5:M256:floor0.2` | 95% | 95% | 98% | 90% | 65% | 0% |
| `lasso:fq0.5:M256:floor0.3` | 92% | 91% | 89% | 88% | 76% | 0% |

## llama3.1-8b

### A. The negative cases: real negatives and failed plants

| group | cases | designs | `ctxblame` wrong | `banzhaf:fq0.5:M128` wrong | `lasso:fq0.5:M256` wrong | `cc:M256` wrong |
|---|---:|---|---:|---:|---:|---:|
| real negative | 13 | habit_negative 13 | 0.0 | 2 | 3 | 0 |
| failed plant | 23 | and 5, conflict 3, habit_negative 3, or 1, single 11 | 1.7 | 17 | 19 | 15 |

ctxblame: mean over its 3 seeds. Planted elements `lasso:fq0.5:M256` reports as causes, median effect (drop in P(A)):

| group | elements | table (alone, full context) | design fq0.5 |
|---|---:|---:|---:|
| real negative | 3 | +0.20 | +0.12 |
| failed plant | 22 | +0.00 | +0.31 |

### B. Strengthened baselines (all cases)

| method | F1 all | F1 oracle-valid | F1 or | F1 e_coupled | negatives correct | neutral probe blamed |
|---|---:|---:|---:|---:|---:|---:|
| `banzhaf:fq0.5+q0.75confirm:M128` | 63% | 66% | 45% | 45% | 78% | 2% |
| `banzhaf:fq0.5+q0.75confirm:M256` | 78% | 80% | 74% | 56% | 61% | 4% |
| `banzhaf:fq0.5+q0.9confirm:M128` | 47% | 52% | 14% | 28% | 97% | 2% |
| `banzhaf:fq0.5+q0.9confirm:M256` | 63% | 60% | 28% | 45% | 83% | 2% |
| `banzhaf:fq0.5:M128:floor0` | 85% | 89% | 93% | 69% | 47% | 7% |
| `banzhaf:fq0.5:M128:floor0.1` | 85% | 89% | 93% | 71% | 47% | 7% |
| `banzhaf:fq0.5:M128:floor0.2` | 84% | 89% | 92% | 70% | 61% | 7% |
| `banzhaf:fq0.5:M128:floor0.3` | 79% | 84% | 83% | 66% | 67% | 6% |
| `banzhaf:fq0.5:M256:floor0` | 88% | 92% | 93% | 83% | 42% | 12% |
| `banzhaf:fq0.5:M256:floor0.1` | 87% | 92% | 93% | 83% | 47% | 12% |
| `banzhaf:fq0.5:M256:floor0.2` | 86% | 92% | 93% | 81% | 53% | 9% |
| `banzhaf:fq0.5:M256:floor0.3` | 80% | 87% | 83% | 73% | 67% | 3% |
| `lasso:fq0.5+q0.75confirm:M128` | 56% | 60% | 33% | 32% | 89% | 0% |
| `lasso:fq0.5+q0.75confirm:M256` | 77% | 80% | 73% | 57% | 64% | 0% |
| `lasso:fq0.5+q0.9confirm:M128` | 44% | 50% | 9% | 22% | 97% | 0% |
| `lasso:fq0.5+q0.9confirm:M256` | 62% | 59% | 27% | 45% | 86% | 0% |
| `lasso:fq0.5:M128:floor0` | 82% | 86% | 86% | 67% | 58% | 1% |
| `lasso:fq0.5:M128:floor0.1` | 82% | 86% | 86% | 68% | 56% | 0% |
| `lasso:fq0.5:M128:floor0.2` | 81% | 86% | 84% | 68% | 64% | 0% |
| `lasso:fq0.5:M128:floor0.3` | 77% | 82% | 78% | 63% | 69% | 0% |
| `lasso:fq0.5:M256:floor0` | 90% | 94% | 96% | 84% | 36% | 2% |
| `lasso:fq0.5:M256:floor0.1` | 90% | 95% | 97% | 85% | 44% | 2% |
| `lasso:fq0.5:M256:floor0.2` | 88% | 94% | 95% | 82% | 53% | 1% |
| `lasso:fq0.5:M256:floor0.3` | 81% | 87% | 83% | 73% | 67% | 0% |

