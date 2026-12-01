# Phase 7 — Steelmanned baselines

Status: **7.1 done (2026-11-29), one baseline seed per model.** A tuned non-adaptive
design matches or beats ctxblame at the same replay budget; see
[the full run](#full-run-2026-11-29-250-cases-per-model-seed-0). ctxblame's apparent
edge on negatives is its decision check, which the baselines can use for free; see
[7.1b](#71b-the-negatives-offline-0). **7.2 (analysis) and the offline part of 7.3 done
(2026-12-01):** the v0.3 engine (`ctxblame why --design random`) certifies a random
design's top units on held-out rows and meets the 7.3 gate on the 7.1 replays; see
[7.3](#73-the-v03-engine-certification-on-held-out-rows-0) and
[7.2](#72-analysis-0). The plan and the gates are in
[docs/ROADMAP.md](../../docs/ROADMAP.md#phase-7--steelmanned-baselines-and-theory-0).

## 7.1 Baselines at matched replay budgets

The question: does a tuned **non-adaptive** design find what ctxblame finds, for the
same number of replays? If it does on choice carriers, ctxblame's contribution is the
handling of the precondition gate, not the search.

**Same cases, same truth, same scorer.**
- Cases: the 250 Phase 6 cases.
- Truth: the coalition tables, read with E forced where 6.4 measured it (choice sets).
- Scoring: `score6.score_case`, the scorer ctxblame's 6.4 run (`p64c-<model>`) was
  scored with. Nothing is dropped.

**Same units.** Each baseline can remove exactly what ctxblame can: every line, and
each tool-call pair as one unit. A pair can only be removed whole, and 196 of the
planted elements are pairs (most preconditions and many probes). About 32 units per
case (21–45).

**Budgets.** M ∈ {64, 128, 256, 512} replays per case. ctxblame spends a median of
about 295 (mean 320, 90th percentile 500–630), so 512 is above it. Each design is
recorded once at 512 rows, and a budget M is its first M rows. The first 10 rows
remove nothing; they set up A and E and count towards M, as ctxblame's 10 baseline
replays do. They are left out of the estimators: kept in, they make every unit look
harmful to remove, and a permutation null cannot detect it.

**Designs** (`baselines.py`). In row t, each unit is removed with probability 1 − q,
and the request is replayed once.
- `q0.25`, `q0.5`, `q0.75`, `q0.9`: the keep-probability sweep. A small q removes OR
  backups together but loses E behind a precondition (rows in E ≈ q^m with m
  necessary preconditions). A large q keeps E but rarely removes every backup. The
  roadmap's {1/2, 1/4, 1/k} lies inside this range: with k ≤ 3 carriers, 1/k as a keep
  probability is about 0.33, and as a removal probability about 0.67.
- `fq0.5`: the same design with E forced by `tool_choice`. Every row is then in E, but
  this design cannot see preconditions. `<est>:fq0.5+q0.5` spends M/2 rows on each.
  This is the strongest non-adaptive opponent: it uses the 6.4 intervention without
  the adaptive search.

**Estimators** (`estimate.py`, offline). The same rows feed all three:
- `banzhaf`: mean(bad | removed) − mean(bad | kept).
- `lasso`: a linear probability model.
- `gt`: a noisy group-testing decoder for OR-of-AND causes. It tests every set of up to
  3 units among the top 8 and keeps the minimal sets that pass.

"Bad" means "not A" among the rows in E (choice carriers), or "not E" among all rows
(preconditions). A unit is reported when its statistic beats the 95th percentile of the
largest statistic under permuted outcomes. The family-wise error is then 5%, and every
estimator can answer "nothing".

**Other baselines.**
- `cc`, contrastive ContextCite: 512 masks at q = 1/2, each scored with one prefill.
  The choice part is log p(tokens after the tool name | prefix). Lasso with the same
  null; the E prefix gives preconditions.
- `self_explain_full`: every unit in full (no truncation), A and E stated. The model
  lists the units that decided the choice and the ones that made it act at all.

**Reported** (`score7.py` → `summary.md`):
1. The best design of each estimator at each M, chosen on these same cases (this
   favours the baselines), next to ctxblame.
2. ctxblame minus the best baseline at each M, paired over cases, with a 95%
   bootstrap interval.
3. Every method.
4. The gate: the share of rows in E by q and m, next to q^m (7.2, proposition 2).

**Cost.** Per case: 5 designs × 512 replays + 512 prefills + 1 call, or about 2,560
sampled replays. That is about 640k replays per model for one seed, about 7–9 h per
model at the measured rate (see the pilot below), run in parallel on two GPUs.

### Pilot (2026-11-29, 10 cases per model, seed 0)

[`p71pilot-qwen3-14b`](results/p71pilot-qwen3-14b/summary.md),
[`p71pilot-llama3.1-8b`](results/p71pilot-llama3.1-8b/summary.md). The suite is
ordered by design, so the first 10 cases are all OR or single carriers with no
preconditions: 95–100% of design rows stay in E. This is the regime that favours
non-adaptive designs, and the gate is not tested.

- **Qwen:** ctxblame 97% F1; the best baselines reach 97% at M = 128.
- **Llama:** ctxblame 46% F1; the best baselines reach 85–96% at M = 64–128. ctxblame
  reports "none found" in all 3 seeds on 6 of the 10 cases. Five of those are carrier
  cases (3-way OR in `0-1001` / `0-1006`, overlapping sets in `0-1002` / `0-1004`). A
  128-replay Banzhaf design finds them (F1 0.8–1.0). This is an engine finding, to be
  diagnosed from the 6.4 reports.
- **Throughput:** about 27 replays/s per RTX 5090 at the 575 W power limit. Every row is
  a different removal, so the prefix cache hits only 21–30% (the Phase 6 tables replayed
  each request 50 times). One seed of 250 cases is about 7–9 h per model.

The full runs (`p71-<model>`) start from the pilot's 10 cases (same code, seed and
designs) and collect the 130 gate cases first (`FIRST=...`).

### Full run (2026-11-29, 250 cases per model, seed 0)

[`p71-qwen3-14b`](results/p71-qwen3-14b/summary.md),
[`p71-llama3.1-8b`](results/p71-llama3.1-8b/summary.md). ctxblame is the 6.4 run
(`p64c-<model>`, 3 seeds) on the same truth and scorer. The best baseline at each
budget is chosen on these same cases, which favours the baselines.

**F1 over all cases, ctxblame against the best baseline at each budget** (paired over
cases with a planted cause, 95% bootstrap interval):

| | ctxblame | M = 64 | M = 128 | M = 256 | M = 512 |
|---|---:|---:|---:|---:|---:|
| Qwen3-14B (211 cases) | 83% (319 replays) | 87% (−3.6 [−8.2, +1.1]) | 93% (−9.1 [−13.6, −4.8]) | 95% (−11.7 [−15.7, −7.5]) | 96% (−12.2 [−16.4, −7.9]) |
| Llama-3.1-8B (209 cases) | 66% (370 replays) | 74% (−8.3 [−13.7, −3.0]) | 86% (−20.2 [−25.2, −15.1]) | 90% (−24.3 [−29.4, −19.1]) | 90% (−25.0 [−30.2, −19.8]) |

The best baseline is the forced design `fq0.5` at every budget: Banzhaf at 64–128
(gt for Llama at 128), Lasso at 256–512.

- **Choice carriers.** On the oracle-valid cases ctxblame ties at M = 128 on Qwen
  (93% vs 94%) and wins only at M = 64 (+5.2 pp [+1.7, +8.6]). On Llama it loses from
  M = 128 on (−6 to −10 pp). The gap is on the oracle-dropped cases (−27 pp Qwen,
  −42 pp Llama at M = 256), `e_coupled` (−28 pp both) and OR backups (−21 / −29 pp).
  The roadmap's decisive comparison comes out against the adaptive search.
- **Preconditions.** The forced design cannot see them (0% separated). Spending half
  the rows on `q0.5` fixes that: `fq0.5+q0.5` and ContextCite separate 72–88% (Qwen)
  and 84–90% (Llama) at M = 256–512, against ctxblame's 54% / 70%. The gate handling
  is not an advantage either.
- **Where ctxblame wins.** It answers "nothing" on 80% (Qwen) / 95% (Llama) of the
  negatives. The best baselines manage 33–62% from M = 128 on, ContextCite 27–46%, and
  self-explanation 44% / 11%. It also blames table-neutral probes in only 1–2% of
  rows, as Lasso does (0–4%); Banzhaf and gt blame them in 8–15%. The permutation null
  holds the family-wise error per case, but not against causes the tables do not
  plant, which ctxblame's confirmation stage rejects.
- **ContextCite** (prefill log-probabilities, no sampling) reaches 87–90% F1 at
  M = 256–512, the best precondition separation, and the worst negatives. Its
  numbers cover 215 (Qwen) / 195 (Llama) cases: on the rest the server dropped its
  log-probability requests during collection, and the collector does not retry
  (found in 9.2; a re-run of those cases is on the roadmap).
- **Self-explanation** with the full context: 77% / 69% F1 for one call.
- **The gate (7.2, proposition 2).** With one necessary precondition, rows in E follow
  q^m at q = 0.75 and 0.9 (0.75 and 0.88; 0.77 and 0.88). At small q they stay in E
  more often than q^m says (q = 0.25: 0.52 Qwen, 0.69 Llama, against 0.25), because
  removing a "necessary" precondition lowers P(E) without zeroing it. The waste the
  proposition predicts is real but smaller, and the forced design avoids it entirely.

**What this means for v0.3.** The search costs accuracy: a forced random design with
a Lasso ranking finds more of the planted causes with fewer replays. The negatives
looked like ctxblame's remaining edge; 7.1b below shows they are not.

### 7.1b The negatives (offline, $0)

[`p71b-negatives.md`](results/p71b-negatives.md) (`negatives.py`), and the 7.1
reports rescored with ctxblame's decision check:
[`p71b-qwen3-14b`](results/p71b-qwen3-14b/summary.md),
[`p71b-llama3.1-8b`](results/p71b-llama3.1-8b/summary.md).

**The negative cases are two kinds.**
- *Real negatives* (13 per model, all `habit_negative`): the model takes A in the
  full context and no planted line matters. The baselines are about as good as
  ctxblame. Wrong (a planted element reported as a cause): ctxblame 0 / 0 (Qwen /
  Llama), Lasso and Banzhaf 0 / 2–3, ContextCite 1 / 0.
- *Failed plants* (21 Qwen, 23 Llama: `single`, `and`, `conflict` ... designs whose
  plant did not take): the model does not take A in the full context, so there is
  no decision to explain. ctxblame is wrong on 6.7 / 1.7, the baselines on 13–19.
  The elements they report have no effect in the table (median +0.00) but +0.29 in
  the design rows: some random subcontexts do produce A, and the estimators credit
  whatever promotes it there.

ctxblame's edge is its decision check (`blame.py`): it replays the full context 10
times and stops when fewer than half take A. The baselines already spend those
replays (each design's 10 base rows), so the check is free for them too.

**With the check** (a case that fails it gets "nothing"; 27 / 44 cases fail):

| | negatives correct | F1 all | ctxblame − best baseline, M = 128 | M = 256 |
|---|---:|---:|---:|---:|
| Qwen: ctxblame | 80% | 83% | | |
| Qwen: Banzhaf / gt / Lasso, forced, M = 128–256 | 100% | 91–95% | −8.7 pp [−13.2, −4.4] | −11.3 pp [−15.3, −7.0] |
| Llama: ctxblame | 95% | 66% | | |
| Llama: Banzhaf / gt / Lasso, forced, M = 128–256 | 92–97% | 77–84% | −14.6 pp [−19.2, −10.0] | −18.3 pp [−23.1, −13.6] |

ContextCite with the check: negatives 97–100%, F1 76–90%. The baselines now match or
beat ctxblame on negatives too. Their F1 falls a little on
Llama, where the check also stops some cases that have planted carriers, as it stops
ctxblame. Neutral-probe blame is unchanged (Lasso 0–2%, ctxblame 1–2%).

**What did not work** (part B of the report; budget held fixed): an effect-size floor
on the Banzhaf effect trades F1 for negatives (Lasso, M = 256, floor 0.3: negatives
62% → 76%, F1 95% → 92% on Qwen). Confirming candidates on unforced q = 0.75 / 0.9
rows, a non-adaptive stand-in for ctxblame's confirmation at near-full context, gets
negatives up to 97% but F1 falls to 44–84%, worst on OR (8–77%), because removing
one backup at near-full context changes nothing.

**Forcing is not the reason either.** The best unforced design beats ctxblame too
(F1 88% / 78% at M = 128, against 83% / 66%). Forcing E adds 1–7 pp at M ≤ 128 and
about 1 pp at M = 512.

**Conclusion.** On this suite, a non-adaptive random design with a standard
estimator and ctxblame's 10-replay decision check matches or beats ctxblame on every
measured axis: carriers, preconditions, negatives and neutral probes, at 128–256
replays against ctxblame's 320–370. What ctxblame still has, but the benchmark does
not measure, is certification: each reported cause is a set whose removal was tested
and audited on fresh draws, with a stated error rate.

### 7.3, offline part: ranking for certification ($0)

[`p73-ranking.md`](results/p73-ranking.md) (`hybrid.py`), on the release truth
(`no_decision` cases left out). The v0.3 plan is that a random design ranks the
units and ctxblame's confirmation and audit certify sets among the top k. Here,
the share of each case's true carriers with a unit among the top k units (of about
34), with Lasso:

| design rows (choice) | model | k = 2 | k = 4 | k = 6 | k = 8 |
|---|---|---:|---:|---:|---:|
| 64 forced | Qwen | 88% | 95% | 97% | 97% |
| 128 forced | Qwen | 91% | 98% | 98% | 99% |
| 64 forced | Llama | 78% | 88% | 92% | 93% |
| 128 forced | Llama | 84% | 93% | 96% | 97% |

- `single` and `precondition_gated` carriers are top-ranked at k = 1–3; OR backups
  need k = 3–4; `mixed` and `e_coupled` on Llama need k = 8–12 (81–87% at k = 8).
- Preconditions, ranked on 64 unforced q = 1/2 rows: 89–90% within the top 6
  (Lasso; Banzhaf is a little better on Llama at small k).
- Banzhaf ranks about as well as Lasso.

**Budget estimate.** ctxblame's own logs (6.4 run): 30 search tests per report at
9–11 replays each, and an audit of 21–29 fresh replays per finding. Certifying
about 6 candidates should take 10–15 tests (about 100–150 replays) plus about 25
audit replays. With 64 forced and 64 unforced ranking rows and the 10-replay
decision check, that is about 265–315 replays per case, against ctxblame's 320–370
today, starting from candidates that contain 92–97% of the true carriers. Whether
the certification keeps them (OR members, `e_coupled`) is what the GPU run has to
show.

**Run notes.** Raw collection took 8.8 h (Qwen) and 9.9 h (Llama), one RTX 5090 each.
The first estimate run thrashed: both models estimated at once, and every one of about
420 workers started its own BLAS thread pool (8k threads on 208 cores). It was stopped
after 90 minutes. `estimate.py` now pins BLAS to one thread per worker, and the rerun
took about a minute per model on the same data.

## 7.2 Analysis ($0)

Cut to an analysis section after the venue decision (no separation theorem). Numbers:
[`p72-analysis.md`](results/p72-analysis.md) (`analysis72.py`).

**1. Group testing.** Fix the action family. A replay with a kept set K takes A unless a
whole carrier set is removed; for one OR bundle C, "A survives iff K ∩ C ≠ ∅" is group
testing with tests = kept sets and defectives = C. Any scheme, adaptive or not, needs
at least log2 C(d, k) ≥ k log2(d/k) error-free tests to identify k carriers among d
units (2^T outcomes must separate C(d, k) hypotheses). Adaptive binary splitting
(delta debugging) meets it within O(k) tests (Hwang's generalized binary splitting);
non-adaptive Bernoulli designs with keep-probability near 1 − ln 2 / k need O(k log d)
(Aldridge, Johnson and Scarlett, 2019). Noisy tests (replies are samples) multiply both
by the replays per reliable test. Adaptivity buys a constant, not an order, so the plan's
"Ω(4^k log d) for uniform masks" separation was an artefact of q = 1/2 and is dropped.

**2. The gate, measured.** A design row informs the choice only if the agent still takes
E. With P(E | nothing removed) = p0 and leak e = P(E | a necessary precondition removed),
independent removals give share in E = p0 · Π_i (q + (1 − q) e_i); the plan's q^m is
p0 = 1, e = 0. On the 7.1 unforced rows (m = 1):

| q | Qwen measured | Llama measured | q^m | e(q) Qwen / Llama |
|---:|---:|---:|---:|---:|
| 0.25 | 51% | 68% | 25% | 36% / 60% |
| 0.5 | 58% | 65% | 50% | 19% / 34% |
| 0.75 | 76% | 78% | 75% | 12% / 18% |
| 0.9 | 89% | 89% | 90% | 7% / 8% |

q^m holds at q ≥ 3/4 and fails below. The tables say why it is not a constant leak: a
necessary precondition removed alone stops E almost always (the single-removal leak from
the tables predicts q^m to within a point). e grows with how much else the row removed:
3–4% when under 20% of all units go, 44% (Qwen) and 71% (Llama) when over 80% go. A
precondition is necessary only in context: with most of the rest gone, the agent takes
the action anyway. With the measured e(q) the formula matches the means (error per
case 9% / 5%, against 10% / 17% for q^m); e(q) is fitted on the same rows, so this
describes the curve rather than predicting it.

**Corollary: forcing removes the gate without adaptivity.** With E forced by
`tool_choice`, every row is in E (100% of the 7.1 forced rows on both models), so the
choice is estimated on all M rows at any q. That is why the forced designs win in 7.1.
The adaptive search's gate protection is worth its cost only where E cannot be forced: an
intent-level E (a command family, e.g. `real/run4/step21`), or a provider that refuses a
forced tool with extended thinking.

**3. Audit theorem (Phase 5.3).** For a finding F with component nulls H_j (the flip, and
each member's restoration or collapse), the intersection-union test rejects H_F = ∪_j H_j
when max_j p_j ≤ α, and is a level-α test of H_F if each p_j is (Berger, 1982). Each p_j
is an exact binomial tail on replays the search never saw, at thresholds fixed by the
baseline replays, so it is valid conditionally on the search's choice of F. Holm across
the findings controls the family-wise error at α conditionally on that choice. Stage 1
of a bundle's audit only chooses the hypothesis; stage 2 decides it on new replays
(sample splitting), so stage 1 is never evidence.

**4. Held-out certification (7.3).** In a design row, the removal indicator X_u is drawn
independently of every other indicator and of the model's sampling. Let Y = 1 when the
row is "bad" (not A, or not E). Under H_u: P(Y | X_u = 1) = P(Y | X_u = 0), the held-out
pairs (X_u, Y) are i.i.d. with X_u independent of Y (for binary variables equal
conditionals are independence), so given the margins the number of bad rows among X_u = 1
is hypergeometric and the one-sided Fisher p-value is exact (conservative by
discreteness). The candidates come from the other half, so the p-values are valid
conditionally on them, and Holm over all candidates controls the family-wise error of
the report at α (the null simulation in `tests/test_design.py` gives 3% at α = 0.05).
Without forcing, the choice is tested among the rows in E. Conditioning on E keeps the
rows i.i.d., so the test is exact for P(A | E, X_u), but that is a contrast within a
post-treatment subpopulation. With E forced, every row is in E and the contrast is a
plain interventional one: P(A | do(E), u removed) against P(A | do(E), u kept).

**5. A noisy-model diagnostic.** From each case's table, the choice function
f(S) = [removing S flips A] over the planted elements: its total influence and its
monotonicity violations (removing more restores A). Both models have violations in 11%
of decided cases (mean influence 0.84 Qwen, 0.93 Llama). Monotonicity is what delta
debugging assumes, and where it fails the adaptive search fails:

| | Qwen: ctxblame / Lasso M256 | Llama: ctxblame / Lasso M256 |
|---|---:|---:|
| monotone cases | 89% / 95% | 74% / 90% |
| non-monotone cases | 54% / 96% | 41% / 80% |

The estimator-based designs do not assume monotonicity and lose little. On Llama the
gap is also large on monotone cases (−16 pp): its choice functions have more influence
mass in near-threshold cells (9.3: twice the ambiguous cells), where a sequential test
at half the baseline has less power than a regression over 256 rows.

## 7.3 The v0.3 engine: certification on held-out rows ($0)

**What the plan said.** Rank units with a random design, then hand the top k to
ctxblame's search, confirmation and audit. Built as specified and tested on a model
simulated from the truth tables ([`p73-sim`](results/p73-sim/summary.md), `sim73.py`:
the real `ctxblame why`, replies drawn from the measured coalition cells). It ties the
adaptive search (90% → 91% Qwen, 75% → 75% Llama, about 60 more replays), far below the
checked Lasso baseline on the same simulated model (96% / 92%). The simulator
reproduces the real gap (real: ctxblame 83% / 66%, Lasso 95% / 90%), so the gap is not
the real models' noise. It is the search's certification:

- Overlapping minimal sets ({c1, c2} and {c2, c3}): the search keeps every member of a
  found cause, so it never reaches a second set that shares one. Fixed by `--overlap`
  (keep one member per found set and search the rest, the dual of hitting-set
  enumeration): +1.6 / +2.1 pp in the simulation, off by default.
- Power: many true carriers drop P(A | E) only to about 0.26–0.32 of a baseline near 1,
  close to the half-baseline threshold. A minimal set must pass a sequential test and
  then a 20-replay audit; Lasso reads the same effect off 256 rows. More audit replays
  (40) and longer tests (30) buy +1 / +5 pp at 450–500 replays.

**What the engine does instead** (`src/ctxblame/design.py`). Every reported unit is
certified on design rows the ranking never saw:

1. 256 rows, one replay each: 3/4 with E forced by `tool_choice` (they measure the
   choice), 1/4 unforced (they measure E, for preconditions). Without a forceable E,
   every row is unforced and serves both.
2. Each design is split in half. The first half ranks units by Lasso on "not A"
   (choice) and "not E" (preconditions); the top 4 of each are the candidates.
3. On the second half, each candidate gets a one-sided Fisher exact test of "not A"
   (or "not E") between the rows that removed it and the rows that kept it, and Holm
   runs over all candidates of both questions at alpha = 0.05 (validity: 7.2, item 4).
4. A unit certified both ways (removing it stops E, and with E forced it changes the
   choice) is reported as `triggers_and_steers`, as in 6.4.

A certified unit is an average effect over random contexts (its Banzhaf value), not the
v0.2 claim "removing this minimal set flips the choice below half": each member of an OR
bundle is reported with a small but positive effect.

**Real replays** ([`p73-certify.md`](results/p73-certify.md), `certify73.py`). The 7.1
raw data has 512 rows per design and the M ≤ 256 baselines used the first 256, so the
held-out certification can be evaluated on real replays at $0. It calls the engine's own
`design.split_certify`. Release truth, seed 0; replays include the 10-row decision
check:

| method | Qwen F1 | Llama F1 | precond. separated | negatives correct | replays |
|---|---:|---:|---:|---:|---:|
| `split:fq3+q1:k4:M256` (engine default) | 94% | 86% | 57% / 79% | 100% / 100% | 266 |
| `split:fq:k4:M256` (`--forced-share 1`) | 95% | 89% | – | 100% / 100% | 266 |
| checked `lasso:fq0.5:M256` | 95% | 89% | – | 100% / 85% | 256 |
| checked `lasso:fq0.5+q0.5:M256` | 92% | 82% | 70% / 85% | 100% / 92% | 256 |
| ctxblame v0.2.2 (adaptive) | 85% | 70% | 56% / 72% | 100% / 100% | 319 / 370 |

Paired over cases, against the best checked baseline at M = 256 (`lasso:fq0.5`):
`--forced-share 1` −0.8 pp [−1.7, +0.1] (Qwen) and −0.2 pp [−1.5, +1.1] (Llama); the
default −1.0 pp [−2.0, −0.0] and −2.5 pp [−4.3, −0.8], the price of separating
preconditions. Against the adaptive engine: +9.4 pp [+5.5, +13.4] and +15.8 pp
[+11.2, +20.6].

**The 7.3 gate** (F1 within 2 pp of the best checked baseline at the same M ≤ 256, every
reported cause certified, negatives no worse than the baseline's) is met on these
replays by `--forced-share 1` on both models, and by the default on Qwen. On Llama the
default misses by 0.5 pp in exchange for precondition separation (79%) that the forced
baseline does not do. This is the certification evaluated on the 7.1 replays, not the
whole engine; the end-to-end GPU run is `run_p73.sh`.

**End to end on the simulated model** ([`p73-sim`](results/p73-sim/summary.md)): the
engine as shipped scores 95% / 84% F1 (adaptive 90% / 75%, +4.8 / +9.2 pp) at the same
spend (about 280 replays). Its negatives drop to 87% on Llama in the simulation only:
replies there are drawn from the cells' point estimates, so a cell measured at 45/50
becomes a true small effect that a powerful test detects. On the real replays, negatives
stay at 100%.

**Next:** the confirmation run on the GPU (`run_p73.sh`, both models, 3 seeds), then the
v0.3 default.

### Commands

```sh
# pilot: 10 cases, throughput (one GPU per model, as in AGENTS.md)
CUDA_VISIBLE_DEVICES=0 PORT=8000 MODEL=/root/autodl-tmp/models/Qwen3-14B-FP8 NAME=Qwen3-14B FROM=qwen3-14b \
  TAG=p71pilot-qwen3-14b LIMIT=10 experiments/phase7/run_p7.sh
# full suite, gate cases first (as run)
CUDA_VISIBLE_DEVICES=0 PORT=8000 SKIP_SERVE=1 MODEL=/root/autodl-tmp/models/Qwen3-14B-FP8 NAME=Qwen3-14B \
  FROM=qwen3-14b TAG=p71-qwen3-14b FIRST="precondition_gated e_coupled conflict habit_negative and" \
  experiments/phase7/run_p7.sh
# Llama the same on GPU 1 / port 8001 with FROM=llama3.1-8b and
#   TOOL_PARSER=llama3_json SERVE_ARGS="--chat-template experiments/phase6/llama31_tool_template.jinja"
#   EXTRA_BODY='{"temperature": 0.6, "top_p": 0.9}'
# progress
PORT=8000 experiments/phase3/vm_status.sh p71
# offline, after copying results back: re-estimate (other estimators need no GPU) and re-score
uv run python experiments/phase7/estimate.py experiments/phase7/results/p71-qwen3-14b/seed0
uv run python experiments/phase7/score7.py experiments/phase7/results/p71-qwen3-14b/seed* \
  --tables experiments/phase6/results/qwen3-14b/tables --forced experiments/phase6/results/p64c-qwen3-14b/forced \
  --ctxblame experiments/phase6/results/p64c-qwen3-14b/seed*/benchmark.json
```

7.2 and 7.3 (offline, $0):

```sh
uv run python experiments/phase7/analysis72.py > experiments/phase7/results/p72-analysis.md
uv run python experiments/phase7/certify73.py > experiments/phase7/results/p73-certify.md
uv run python experiments/phase7/sim73.py --out experiments/phase7/results/p73-sim \
  > experiments/phase7/results/p73-sim/summary.md
# GPU confirmation of the v0.3 engine (one model per GPU, as AGENTS.md)
CUDA_VISIBLE_DEVICES=0 PORT=8000 MODEL=/root/autodl-tmp/models/Qwen3-14B-FP8 NAME=Qwen3-14B \
  FROM=qwen3-14b TAG=p73-qwen3-14b experiments/phase7/run_p73.sh
```

Tests: `tests/test_phase7.py` covers the designs and units, and checks the
estimators on simulated single, OR, precondition and noise cases. It also runs the
whole collector against a fake vLLM server (chat, `/tokenize`, `/detokenize`,
prompt logprobs) on a real Phase 6 case, and `certify73.py` / `sim73.py` on real data.
`tests/test_design.py` covers the v0.3 engine: the pure-Python Lasso and Banzhaf against
the numpy estimators, the held-out certification and its error rate under a null, `why
--design random` end to end against fake models (unconditional, intent-level E, forced
E), and `--overlap`.
