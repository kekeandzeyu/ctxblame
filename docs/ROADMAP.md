# `ctxblame` Roadmap (`v0.2` → paper & `v0.3`)

This is the single canonical plan. Experiment phases continue the repository's
numbering (Phases 0–4 are done; see [WRITEUP.md](WRITEUP.md) and
[experiments/phase3/RESULTS.md](../experiments/phase3/RESULTS.md)), so new runs go
under `experiments/phase5/` … `experiments/phase8/`, and engine changes that
alter numbers are re-run under a fresh `results/<tag>/`, never over the `v0.2`
directories.

## 1. Where `v0.2.0` stands

*Unreleased (2026-12-01): `ctxblame why --design random`, the v0.3 engine (7.3): a random
design certified on held-out rows. Tested offline on the 7.1 replays and a simulated model.
The default stays `adaptive` until the GPU confirmation.*

*`v0.2.2` (2026-11-28) adds the 6.4 forced-action step (Phase 6 below), GPU-checked on
250 cases × 2 models and the `v0.2` cases.*

*`v0.2.1` (2026-11-28) ships the Phase 5 engine below, after checks on the GPU:*
- *chunking of injected user-turn blocks;*
- *the stabilizer;*
- *the search/audit split with the 5.6 coupled-member audit;*
- *`cache_control` pinning.*

- **Engine:** auth-stripping recording proxy; structure-preserving ablation
  (tool-call/result pairing, id rotation on reasoning removal); conditional blame
  $P(A \mid E)$ that keeps workflow preconditions apart from choice carriers;
  suffix-first delta debugging; leave-one-in pruning of OR bundles; random
  same-size controls.
- **Evidence (open models, vLLM, $0, 3 seeds):** F1 85–95% on generated cases,
  92% vs ≤60% on 13 real Qwen3-14B steps; preconditions separated in 76–100%
  (all baselines 0%); habit-only negatives 97–100% (ContextCite 0%). Suffix-first
  search: −23…27% replays, −34…38% uncached input on 14k–35k-char prompts, no
  saving on short ones.
- **Known weaknesses:** Llama-3.1-8B ties ContextCite (neutral lines join OR
  bundles and pass every vetting check); one real failure (`real/run4/step21`,
  diffuse precondition); real-trace evidence is one task, one convention, one
  model; the upgraded engine was never run on a paid API.

## 2. Audit: what must change before a paper

Verified against the code (line numbers as of `v0.2.0`):

| # | Problem | Where | Consequence |
|---|---|---|---|
| 1 | The "task" is the **last** user message with any text; a later `tool_result` turn carrying a `<system-reminder>` text block becomes the task, and the real prompt in `messages[0]` becomes removable. The task message is also exempt as a whole, hiding `CLAUDE.md` injected into it. | `blame.py:115-119`, `:185` | Wrong chunks on every Claude Code–style trace. |
| 2 | Precondition handling ends the whole search: at `max_preconditions` (`blame.py:873-874`) and on a diffuse precondition (`len(s) > max_members`, `:879-882`). *Corrected in Phase 5:* on `real/run4/step21` the stratified search stops at the **first** of these in all 3 seeds (three single read-output lines found, each revealing another); the diffuse `break` is what the flat search hits. | `blame.py:873-882` | `real/run4/step21`: preconditions reported, carriers never searched. |
| 3 | Confirmation reuses search samples (`old = self.samples[key]`), and each test peeks every batch of 5 at a fixed-n Wilson interval. | `blame.py:493`, `:499-541` | No valid error-rate statement for reported causes. |
| 4 | A rule that both triggers $E$ and picks $A$ (`e_coupled`, 0–15 oracle cases per model) collapses $P(E)$ when removed, so it is reported as a precondition only. | `blame.py:941-950`, `oracle.py:152` | Positivity violation: $P(A \mid E, do(\neg S))$ is undefined. |
| 5 | The oracle reuses ctxblame's own `resolve_given` and 0.5× thresholds and drops 30–41% of cases (incl. AND and E-coupled ones). | `oracle.py:94-152` | Ground truth shares the method's assumptions; selection bias. |
| 6 | Baselines are not steelmanned: ContextCite scores the whole tool-call JSON unconditionally and selects `w ≥ 0.25·max w` (it can almost never return "nothing"); self-explanation sees each chunk cut to 320 chars. | `contextcite.py:143`, `benchmark.py:259` | Part of the margin may be baseline handicap. |
| 7 | Anthropic `cache_control` breakpoints are not managed; tail removals can strip them. | `ablate.py`, `blame.py` | Cache economics unmeasured on the API that needs them most. |

### Correction to the earlier theory plan

The previous roadmap planned to prove that uniform-mask surrogates need
$\Omega(4^k \log d)$ queries versus $O(k \log d)$ for adaptive search under
$k$-way OR redundancy. **Drop that claim.** "The decision survives iff any
carrier is kept" is exactly *group testing* (a test is the kept set; it is
positive iff it contains a carrier). The $2^{-(k-1)}$ dilution is an artefact of
keep-probability $q = 1/2$: Bernoulli($q \approx 1/k$) non-adaptive designs
recover $k$ carriers among $d$ chunks with $O(k \log d)$ tests, and
$\Omega(k \log(d/k))$ is a lower bound for *every* method, adaptive or not
(Aldridge, Johnson & Scarlett, *Group Testing: An Information-Theoretic
Perspective*, 2019). An informed reviewer would reject the separation as stated.

What remains defensible and is ctxblame's actual structure:

- **The precondition gate.** With $m$ precondition chunks that must stay for
  $E$ to happen at all, a Bernoulli($q$) design keeps all of them with
  probability $q^m$; every other test is uninformative about $P(A \mid E)$. Small
  $q$ (good for OR recovery) and large $q$ (good for keeping the gate open)
  conflict; an adaptive search that finds and protects the gate first does not
  pay this. This is the separation to prove and to measure (Phase 7).
- **Calibrated "nothing in the context"** and a post-selection error guarantee
  (Phase 5), which surrogate methods do not provide.
- **Cache-aware test ordering** as an engineering result (measured ~1.5×, not
  a headline).

### Scope guardrails

- Benchmarks use **wire-exact proxy recordings only**; `ctxblame import` stays a
  CLI convenience marked `reconstructed (not wire-verified)`.
- No automated prompt repair (`ctxblame patch`) as a contribution; use a
  deterministic single-shot fix-verification study instead.
- No individual-level PNS claims; report interventional bundle necessity and
  leave-one-in sufficiency, which are point-identified from replays.
- `--chain` (backward traversal over attributed earlier calls) stays a short
  formulation plus 2–3 case studies.
- Report the sampling settings with every number: attributions are properties
  of $P(\cdot)$ at a given temperature (the `v0.2` runs used 0.7 for Qwen with
  thinking off, 0.6 for Qwen thinking and Llama; exact `extra_body` is in each
  `results/<tag>/oracle_all.json`).

## 3. Plan

Each phase has an exit gate; the next one starts only when it is met.

### Phase 5 — Engine correctness and valid statistics ($0, offline + one re-run)

Details and results: [experiments/phase5/README.md](../experiments/phase5/README.md).

- [x] **5.1 Block-level user-turn chunking** (audit #1). The task is the latest
  user turn with text the user wrote; `<system-reminder>`, `<environment_details>`
  and `<context>` blocks in any user turn (string or block content, both wire
  formats) are removable `injected` chunks with line children. Chunking of every
  existing benchmark case is byte-identical to `v0.2` (5,090 chunks), so the
  `v0.2` numbers are unaffected.
- [x] **5.2 Stabilizer instead of stopping** (audit #2). When preconditions run
  out (`max_preconditions`) or one is diffuse, a minimal stabilizer $K$ of $E$
  (removing everything else keeps $E$; prefix kept first, so its probes stay
  cache-friendly) is protected once, reported as `diffuse_preconditions`, and the
  choice search continues. `--no-stabilize` restores `v0.2`. Mock-model tests
  reproduce the `run4/step21` shape. *Acceptance on the real case: 5.5.*
- [x] **5.3 Search / audit split** (audit #3). After the search, every finding
  is audited on `--audit-n` (default 20) fresh replays per test that the search
  never sees: bundle flip + each leave-one-in restore (exact one-sided binomial
  tests at the search's thresholds), intersection–union within a bundle, Holm
  across findings at `--alpha` (0.05); uncertified findings move to
  `uncertified`. **Result (null simulation, real `Tester` + simulated model, 500
  runs):** with a bundle member at the boundary, `v0.2` reports a false bundle
  in 93% of runs (its leave-one-in check counts "not clearly flipped" as
  "restores"); with the audit 1.6% [0.8, 3.1] ≤ α, at 99% power on a true
  bundle and +60–75 replays per run. *Two-stage audit* (found by `p5-gen`):
  members that do not restore are dropped and the smaller bundle is re-audited
  on new replays (sample splitting), 3.0% [1.8, 4.9] ≤ α.
- [x] **5.4 `cache_control` pinning** (audit #7): on Anthropic requests recorded
  with prompt caching, stale breakpoints after the first changed block are
  removed and one is pinned on the last unchanged block (recorded style kept,
  never on reasoning, ≤ 4). Requests recorded without caching are replayed as
  recorded.
- [x] **5.5 Re-run on GPU** (`experiments/phase5/run_p5.sh`), same oracle-valid
  cases as `v0.2`:
  1. `p5-repro-real`: `--audit-n 0 --no-stabilize` on `real` reproduces `v0.2`
     exactly (92% F1 [77, 100], every seed).
  2. `p5-real` and `p5-gen`: the Phase 5 engine (defaults), 3 seeds. They found
     5.2b (after a stabilizer the suffix probe stopped on an E collapse; fixed by
     probing for the first flip over the same tiers) and the hitchhiker bundles
     that led to the two-stage audit.
  3. `p5c-real` / `p5c-gen`, the final engine: **92% [77, 100]** and
     **93% [84, 100]** (`v0.2`: 92% / 95% [87, 99]), all findings audited.
     `run4/step21` continues past the stabilizer but stays unsolved
     (`triggers_and_steers`: the `bash` description is both precondition and
     carrier). The gen misses are E-coupled bundles where stage 1 drops a
     member on an E-collapsed restore test (→ 6.4).

- [x] **5.6 Audit for coupled bundles** (from `p5c-gen`), offline:
  - Stage 1 drops a bundle member only when E stays intact and the choice is not
    restored.
  - A member whose leave-one-in test stops E is kept as `coupled`, and stage 2
    tests that collapse.
  - Every bundle is re-audited on new replays, so stage 1 is never evidence: the
    v2 design allowed about 2α.
  - Null simulation v3: boundary false-cause rates 1.4% and 3.8% ≤ α; power on
    the `p0` coupled shape 0% → 97%.
  - `triggers_and_steers suspected` is reported when the stabilizer keeps the
    choice.
  - GPU confirmation, done (`p5d-*`):
    - real: 92% [77, 100], unchanged.
    - gen: **97% [92, 100]** (`p5c` 93%, `v0.2` 95%). `p0` and `gen/0-013` are recovered in every seed.
    - The remaining gen miss, `p3/precond_2or_pnpm`, is a design label: its "precondition"
      `edit_pkg` is `triggers_and_steers`, measured by direct replays (→ 6.4).

**Gate:** offline suite green; type-I simulation within α; re-run F1 within
the `v0.2` CI (or a documented reason why not); `run4/step21` finds a carrier or
reports `diffuse_precondition` with the search continuing.

### Phase 6 — Ground truth independent of the method (Tier 1, $0)

- [x] **6.1 Exhaustive coalition tables.** For each case, enumerate all $2^m$
  removals of its planted elements ($m \le 5$: carriers, precondition, plus 1–2
  *neutral probe lines*), fixed $N = 50$ replays each. Truth = the estimated
  Boolean function of $(P(E), P(A \mid E))$; nothing is dropped, cases are
  labelled by regime: single, OR, AND, precondition-gated, E-coupled,
  conflict/override, habit-negative, and *non-monotone / interaction*.
- [x] **6.2 Pilot first.** 10 cases on Qwen3-14B to measure throughput, then
  size the suite (target 200–300 cases; ~1,600 replays per case at $m = 5$).
  *Done (Qwen3-14B and Llama-3.1-8B):* 1,080 replays/case, 76–94 replays/s on one
  RTX 5090, so the tables for 250 cases take about 1 h per model. The suite stays at 250.
  [experiments/phase6/README.md](../experiments/phase6/README.md#62-pilot-2026-11-28).
- [x] **6.3 Settle the Llama question.** The neutral probes say directly whether
  Llama's neutral lines are real interactions (they appear in the table) or
  ctxblame false positives (they do not).
- [x] **6.4 E-coupled cases** (audit #4). Estimate the coupled effect with a
  matched intervention: compare $P(A \mid do(E), do(\neg S))$ against the
  equally forced baseline $P(A \mid do(E))$ — never against unforced
  $P(A \mid E)$. `tool_choice` forces a tool name only, so this applies where
  $E$ is a tool; intent-level $E$ (a Bash command family) is reported as not
  identifiable rather than forced. Then classify `precondition` vs
  `triggers_and_steers` in the engine. The audit's `coupled` members (5.6) and
  `triggers_and_steers suspected` notes are the engine's first, conservative
  version: check them against the 6.1 tables, and add line-level stabilizing for
  the `run4/step21` tool description.
  *Done except `run4/step21` (2026-11-28,
  [experiments/phase6/README.md](../experiments/phase6/README.md#64-e-forced-by-tool_choice-2026-11-28)):*
  - The 5.6 flags, checked against the tables, are unreliable: 9 of 23 planted
    `coupled` members are table-neutral, and `triggers_and_steers suspected` never fired.
  - Engine: a tool-level E is forced. Each precondition is classified as `steers`
    (a forced cause, audited) or a pure precondition. `coupled` members get a
    forced restore test, and a bundle that loses them is audited as a forced
    claim. Stabilizers get a forced line search. Reports say what replaces A.
  - Truth: forced tables of the gated cases, run twice (roles agree in 99%), with
    choice sets read with E forced.
  - Planted edit preconditions often do steer A, mostly by moving the model to
    another step (`git status` instead of `make check`). That is a flip of A among
    `bash` calls, the same estimand as the carrier truth.
  - ctxblame, 3 seeds × 250 cases, paired against the 5.6 engine on the same
    truth: `e_coupled` F1 +8.7 pp [+2.6, +15.0] (Qwen, 53% → 62%) and
    +10.2 pp [+5.0, +15.7] (Llama, 46% → 56%). Oracle-valid +2.2 / +3.2 pp
    (both intervals above 0); negatives unchanged.
  - The choice-set rule was found after the first scoring, so the as-run truth is
    reported too. There, Qwen's `e_coupled` gain is +5.0 pp [−0.8, +10.4].
  - Null simulation v4: the boundary steering null gives 0.2% false claims at
    100% power, and the forced coupled boundary 3.8% (≤ α).
  - `v0.2` cases with forcing on (Qwen, 3 seeds): real 92% [77, 100], as before (E is
    intent-level there, so nothing is forced). Generated 92% [85, 97], within the
    `v0.2` interval: 14 planted edits are now reported as forced causes, which the
    v0.2 oracle counts as preconditions blamed. With forced causes set aside it is
    95%, as `p5d`.
  - Open: `run4/step21` still reports only preconditions. Its E is intent-level
    (`run pytest`), so it cannot be forced: that needs an intent-level matched
    intervention, which `tool_choice` cannot express.

**Gate:** ≥ 200 labelled cases on ≥ 2 models; ctxblame scored on all of them
(per regime), with the oracle-dropped subset reported separately for comparison
with `v0.2`.

*Gate met (2026-11-28).* 250 cases each on Qwen3-14B and Llama-3.1-8B
([experiments/phase6/README.md](../experiments/phase6/README.md#61--63-the-full-suite-2026-11-28)):
- Oracle-valid F1 is 95% / 85%, as in `v0.2`.
- Oracle-dropped F1 is 71% / 44%.
- 6.3: Llama's neutral lines are real interactions. A probe is a carrier in 14%
  of cases, and ctxblame blames table-neutral probes in 1% of rows.
- 6.4 (done, above): `e_coupled` F1 rises to 62% (Qwen) and 56% (Llama).

### Phase 7 — Steelmanned baselines and theory ($0)

- [x] **7.1 Baselines at matched replay budgets** ($M \in \{64, 128, 256\}$):
  - *ContextCite-contrastive*: target-span log-likelihood given the tool-call
    prefix (conditional on $E$), with a permutation-null threshold so it can
    answer "nothing".
  - *Black-box group testing / Lasso / Banzhaf* on binary $\mathbb{I}[A]$ given
    $E$, **sweeping the keep-probability** $q \in \{1/2, 1/4, 1/k\}$. This is the
    decisive comparison: if a tuned non-adaptive design matches ctxblame on
    choice carriers, the contribution is the gate handling, not the search.
  - *Self-explain-full*: no 320-char truncation, $(A, E)$ stated in the prompt.
  - *Done (2026-11-29), 250 cases × 2 models, one baseline seed*
    ([experiments/phase7](../experiments/phase7/README.md#full-run-2026-11-29-250-cases-per-model-seed-0)).
    **The decisive comparison goes against the search.** The forced design with Lasso
    at $M = 256$ scores 95% / 90% F1 (Qwen / Llama) against ctxblame's 83% / 66% at
    about 320–370 replays (−12 / −24 pp, CI excluding 0). On oracle-valid cases it
    ties on Qwen and wins by 10 pp on Llama. The gate is no advantage either: half the
    rows at $q = 1/2$ separate preconditions in 72–90% of cases, against ctxblame's
    54% / 70%. ctxblame answered "nothing" on 80% / 95% of negatives, against
    33–62% for the best baselines.
    - **7.1b (offline, $0): that edge is ctxblame's 10-replay decision check, not
      the search.** Most of the failed negatives are failed plants: the model does
      not take A in the full context, so there is nothing to explain. On the real
      negatives (`habit_negative`) the baselines are about as good as ctxblame
      already. Given the same check on the base rows they already spend, the
      baselines answer "nothing" on 100% / 92–97% of negatives and still lead on F1 by
      9–11 / 15–18 pp. Neither an effect-size floor nor a non-adaptive confirmation
      on near-full-context rows does as well.
    - What ctxblame keeps is unmeasured by the benchmark: each cause is a tested
      removal set with an audited error rate.
    - Next: 7.3 below.
  - As built:
    - Budgets: $M = 512$ added, since ctxblame's median spend on the suite is about
      295 replays.
    - Keep-probabilities: $q \in \{1/4, 1/2, 3/4, 0.9\}$, which covers $1/k$ read
      either as a keep or as a removal probability.
    - A forced design (`fq0.5`, $E$ forced by `tool_choice`) as the strongest
      non-adaptive opponent.
    - Units: lines plus whole tool-call pairs, as ctxblame.
    - Every estimator uses a max-statistic permutation null, so each can answer
      "nothing".
- [x] **7.2 Analysis section** (cut from a theory section after the venue decision).
  *Done (2026-12-01,
  [experiments/phase7](../experiments/phase7/README.md#72-analysis-0)):*
  1. Group testing: the k log2(d/k) lower bound holds for every method, and binary
     splitting meets it adaptively within O(k). Adaptivity buys a constant, not an order.
  2. The gate, measured on the 7.1 rows: share in E = p0 · Π(q + (1 − q) e). The leak e is
     context-dependent. A necessary precondition removed alone stops E, but with most of
     the rest removed the agent acts anyway (e = 3–4% → 44–71% as the row removes more).
     Forcing E with `tool_choice` puts every row in E, which is why the forced designs
     win. Adaptive gate protection only pays where E cannot be forced (intent-level E).
  3. Audit theorem (5.3) and the held-out certification's exactness (7.3).
  4. Diagnostic: 11% of decided cases have a non-monotone choice function. There
     ctxblame drops to 54% / 41% F1 while Lasso keeps 96% / 80%.
- [ ] **7.3 Hybrid: random design → certification** (from 7.1). Replace the
  adaptive search with a forced Bernoulli($1/2$) design plus $q = 1/2$ rows for
  preconditions, rank units by Lasso, and run ctxblame's existing confirmation and
  audit on fresh draws over the top candidates. The ranking step can be tuned
  offline on the 7.1 raw data ($0); the confirmation needs fresh replays (one GPU run).
  After 7.1b this is an engineering step (a better v0.3 tool), not a research
  separation: the opponent is the baseline with the decision check.
  **Gate:** F1 within 2 pp of the best checked baseline at the same $M \le 256$, with
  every reported cause certified, and negatives no worse than the checked baseline's.
  *Offline part done* ([p73-ranking](../experiments/phase7/README.md#73-offline-part-ranking-for-certification-0)):
  64–128 forced rows put 92–98% of the true carriers in the top 6 of ~34 units,
  and 64 unforced rows 89–90% of the preconditions.
  *Engine done offline (2026-12-01,
  [experiments/phase7](../experiments/phase7/README.md#73-the-v03-engine-certification-on-held-out-rows-0)):*
  - Certifying the candidates with the existing search does not work. Tested on a model
    simulated from the truth tables (`sim73.py`), it ties the adaptive search (91% /
    75%), far below Lasso on the same simulation (96% / 92%). Two causes: minimal sets
    that overlap (fixed by `--overlap`, +2 pp), and a minimal-set certificate with too
    little power for moderate effects.
  - `ctxblame why --design random` instead certifies the design's own top units on
    held-out rows. It replays 256 rows (3/4 with E forced), ranks by Lasso on half of
    them, then runs a Fisher exact test on the other half with Holm over all candidates.
    The report is family-wise error controlled (3% false certificates under a null at
    α = 0.05).
  - On the 7.1 replays (`certify73.py`, the engine's own certification code), at 266
    replays, against checked `lasso:fq0.5:M256`:
    - `--forced-share 1`: 95% / 89% F1, −0.8 / −0.2 pp. The gate is met on both models.
    - The default: 94% / 86%, −1.0 / −2.5 pp. It also separates preconditions in 57% /
      79% of cases.
    - Both answer 100% of negatives correctly and beat the adaptive engine by +9 / +16 pp.
  - Next: 7.4 Boolean bundle partitioning below, then the end-to-end GPU confirmation
    (`run_p73.sh`, 3 seeds × 2 models), making `--design random` the v0.3 default and adding
    it to the leaderboard.
- [x] **7.4 Boolean `AND`/`OR` bundle partitioning for `--design random`** ($0 offline +
  optional ≤ 20 sparse-subcell confirmation replays).
  *Motivation (measured 2026-12-01 on deduplicated `bench/data/` v1.1.1):* 1D marginal
  estimators (`Lasso`, `Banzhaf`, and ungrouped `design.py`) output a flat score per unit
  and cannot distinguish redundant `OR` backups (`[['c1', 'c2']]`) from independent `AND`
  causes (`[['c1'], ['c2']]`):
  - Wrapped as a single bundle (`export.py`), `lasso:fq0.5:M256` recovers `OR` sets
    (`92% / 84%` `Set-Exact` on Qwen / Llama) but collapses to **`0.0% / 0.0%`** on
    deduplicated `AND` (`n = 9 / 24`), `mixed` (`n = 25 / 42`), and `multi_set`
    (`n = 34 / 66`), where `ctxblame v0.2.2` scores `70% / 44%` (`and`), `29% / 13%`
    (`mixed`), and `40% / 24%` (`multi_set`).
  - Emitted as separate singletons (`7.3` `design.py`), individual bundles score `0.0%`
    `Set-Exact` on `OR` cases.
  *Done (2026-12-01, `src/ctxblame/design.py:partition_bundles` + `run_design`):*
  Union-preserving minimal-set partitioning over already-certified units `U_cert` (`k ≤ 4`)
  from held-out subcells (`test_rows`), with parent/child pair collapse and at most `≤ 20`
  fresh confirmation replays when a singleton subcell has `< 4` held-out rows (`+0.2`
  replays/case on average). Preserves `Element-F1` (`0.0 pp` delta vs `7.3`) and null
  FWER (`3.3% ≤ 5.0%` over 1,000 runs at `α = 0.05`).
  - `sim73.py` (3 seeds × 250 cases): `random` (`fq3+q1`) reaches `83.8% / 64.9%` `Set-Exact`
    (`89.0% / 75.7%` `Set-F1`), `90.2%` Qwen `or`, `77.8% / 56.9%` `and`, and `31.4% / 28.3%`
    `multi_set`; `random-forced-only` reaches `86.1% / 69.1%` `Set-Exact`, `92.9%` Qwen `or`,
    `74.1% / 63.9%` `and`, and `41.2% / 33.3%` `multi_set`.
  - `7.1` replays (`certify73.py`, seed 0, 0 extra replays): `split:fq3+q1:k4:M256` reaches
    `86.7% / 75.0%` `Set-F1` (beating both `ctxblame v0.2.2` and `lasso:fq0.5:M256`), `83.5%`
    Qwen `or`, `44.4% / 68.1%` Qwen `and` (`Set-Exact / Set-F1`), and `97.5% / 96.6%` of the
    union-preserving oracle `Set-Exact` ceiling of `U_cert` at `M = 256` (`77.2% / 59.9%`
    overall; `79.1% / 62.5%` for `fq:k4:M256`; `83.5% / 66.1%` at `M = 512`).

**Gate:** baseline table on Phase 6 suite; propositions written with proofs and
matched by the measured curves. **Venue & thesis decision (revised 2026-12-01):**
- **Combined A + B thesis:**
  1. *Marginal unit identification (Route A):* Non-adaptive random designs (`fq0.5` +
     Lasso + the 10-replay decision check) beat adaptive `ddmin` by `+10` to `+18 pp`
     `Element-F1` at lower replay cost because `tool_choice` eliminates forceable
     precondition gates and `ddmin` breaks on the `11%` non-monotone cases (`7.1`–`7.2`).
  2. *Combinatorial structure & statistical certification (Route B):* 1D linear surrogates
     are blind to Boolean `AND` vs `OR` minimal carrier sets (`0.0%` `Set-Exact` on all
     deduplicated `AND`, `mixed`, and `multi_set` cases) and lack finite-sample post-selection
     error guarantees, while `self_explain_full` hallucinates `1.02 / 0.63` unplanted units
     per case (`69% / 71%` `Strict-Prec`). `ctxblame v0.3` (`7.3` + `7.4`) unifies randomized
     design, sample-split Fisher/Holm FWER certification, and Boolean bundle partitioning.
- **Preprint & venue target:** Post a public **arXiv** preprint first (`cs.AI` / `cs.SE` /
  `cs.CL`), then submit to arXiv-compatible venues without pre-submission preprint freezes:
  **COLM 2027** (primary spring target) and **NeurIPS 2027 Datasets & Benchmarks** (or
  **ASE 2027** for the software-debugging angle). Avoid ACL ARR's 1-month anonymity freeze
  window. Strip `kekeandzeyu/ctxblame` and identifying paths from double-blind submission
  PDFs and review archives.

### Phase 8 — External validity: compact wild traces and closed-API validation (tight-budget revision, 2026-12-01)

- [x] **8.1 `ctxblame wrap -- <cmd>`** (prerequisite): ephemeral proxy port and
  `ANTHROPIC_BASE_URL` / `OPENAI_BASE_URL` injection. *Done:* one proxy per
  format on a free port, one shared trace; base URLs already set become the
  upstreams; the command's exit code is passed through (`src/ctxblame/wrap.py`,
  `tests/test_wrap.py`).
- [ ] **8.2 Tier 2 wild steps (25–30 steps, est. ¥5–10 RMB domestic API).** Capture
  wire-exact traces via `ctxblame wrap` around a real coding harness (e.g. Aider,
  OpenHands, or multi-task `agent.py` over `DeepSeek-V3` / `Qwen` API) on 10–15 real
  repository / SWE-bench Lite bugs, stratified across **three decision types beyond
  bash test flags**:
  1. *File selection* (`edit_file` target choice);
  2. *Intent-level / unforceable `E`* (e.g. inspect before edit vs. run command, where
     `tool_choice` cannot force `E`, directly testing adaptive gate protection outside
     forceable `bash` templates);
  3. *Repository toolchain convention*.
  *Prep done offline (2026-12-01, [experiments/phase8](../experiments/phase8/README.md)):* 12 mini-repos
  (4 per type), `agent8.py` under `ctxblame wrap`, and `curate8.py`. Nothing has been captured
  yet; the capture needs approval of the paid run.
- [ ] **8.3 Interventional sufficiency (`Fix-Rate`)** evaluated directly on the `9.5`
  wild truth tables and `bench` coalition tables ($0 extra replays once `9.5` is run):
  single-bundle flip rate (↑), precondition collateral damage (↓), and `unplanted` blame.
- [ ] **8.4 `ctxblame verify --replace-text`** *(deferred to post-paper `v0.3` unless
  needed for an SE submission)*.
- [ ] **8.5 Closed-API & cache-billing validation (merged with 9.6; hard cap
  `--budget 7.0`, est. $6–$8 USD out of $10 ceiling — requires explicit user approval
  before launch):** 12–15 stratified steps (including long contexts) replayed on
  **Anthropic Claude 3.5 Haiku** (`/v1/messages`, zero logprobs so `ContextCite` is
  strictly `N/A`), reporting real provider-billed USD and `cache_read_input_tokens`
  share with vs. without `pin_cache_breakpoints` + suffix-first ordering.

**Gate:** wild results reported with CIs; closed-API run stays strictly under `--budget 7.0`
with spend logged in `.ctxblame/spend.jsonl`.

### Phase 9 — `AgentBlame-Bench` (`v1.1` → `v1.2` & paper)

The benchmark + empirical analysis + certified `v0.3` design form one cohesive story:
wire-exact agent requests, interventional $2^m$ truth tables independent of any method,
dual-level evaluation (`Element-F1` for marginal recall/precision and `Set-Exact` /
`Fix-Rate` for Boolean `AND`/`OR` structure), steelmanned baselines (`7.1`/`7.1b`),
group-testing and non-monotonicity diagnostics (`7.2`), wild steps with measured truth
(`8.2`/`9.5`), and one real closed-API validation slice (`8.5`).

- [x] **9.1 Truth labels for release** ($0). A `no_decision` regime: base
  $P(A) < 1/2$ over the 50 full-context replays (ctxblame's own stop rule). The
  correct answer there is to abstain; 7.1b showed these were mixed into
  `negative`. Labels are recomputed from the stored cells; old result directories
  stay as they are. *Done* (`truth.label(stable_min=0.5)`, opt-in): 31 (Qwen) /
  45 (Llama) cases are `no_decision`: 21 / 23 former negatives, and 10 / 22 cases
  with carriers where the full context rarely takes A. Every other case keeps its
  labels exactly.
- [x] **9.2 Release package v1** ($0), under `bench/`. *Done*
  ([bench/README.md](../bench/README.md), [LEADERBOARD.md](../bench/LEADERBOARD.md)):
  14 MB of data; Croissant validates with `mlcroissant` 1.1.1;
  `tests/test_bench.py` checks units, labels and the scorer against the experiment
  code. Found on the way:
  - ctxblame explains the model's *usual* call when the recorded one is atypical
    (11–14% of its reports, almost all on `no_decision` cases). score6 counted those
    causes as answers about A. The release format lets a report declare its
    `target`; a report about another decision blames nothing for A. ctxblame then
    abstains on 98–99% of `no_decision` cases, the checked baselines on 77–94%.
  - ContextCite's 7.1 collection lost 35 / 55 cases to dropped server connections
    (no retry). Its numbers are on the remaining cases; re-run in the GPU session.
  - Open: the data license (CC BY 4.0 proposed, the owner decides), and the
    Hugging Face dataset repository.

  Planned contents, as built:
  - `cases.jsonl`: the wire-exact request, target and given matchers, the planted
    elements with their chunk ids and text, the removable units.
  - `truth/<model>.jsonl`: every cell (n, k_given, k; forced cells), the derived
    labels, the sampling settings and the vLLM version.
  - `reference/<model>/<method>.jsonl`: ctxblame (3 seeds) and the checked baselines
    at M = 64–512, self-explanation.
  - `score.py`: a standard-library-only scorer for any method's reports, which
    reproduces the 7.1b numbers exactly (test).
  - `DATASHEET.md` (Gebru et al.) and Croissant metadata (`croissant.json`), as the
    D&B track requires. Data license: a decision for the user (Llama 3.1 terms
    apply to its outputs).
- [x] **9.3 Truth reliability** ($0, from the stored cells): label stability under
  a parametric bootstrap of every cell, N = 25 vs N = 50 subsampling, ambiguous
  cells per regime, and agreement between the two models' labels per case.
  *Done* ([experiments/phase9](../experiments/phase9/README.md)):
  - Labels agree with resampled truths on 94% (Qwen) / 84% (Llama) of draws, and
    85% / 64% of cases are stable in ≥ 90% of draws. `probe_interaction`,
    `non_monotone`, `mixed` and `e_coupled` are the fragile regimes.
  - Truth noise moves reference F1 by 1–3 points; the 7.1 gaps hold.
  - N = 25 costs 1–4 points of label agreement and nothing in the scores, so 9.4
    tables use N = 25 (half the cost).
  - The two models' labels agree on 54% of the cases both decide: truth is per model.
  - Release v1.1 adds a per-case `stability` field and stable-subset scores. *Done
    (2026-12-01): 212 (Qwen) / 160 (Llama) stable cases. `score.py --stable`. The
    leaderboard has a stable-subset F1 column. Cases, cells, labels and reference
    reports are unchanged. On stable cases, ctxblame minus `lasso:fq0.5:M256` shrinks
    to −5.5 / −10.0 pp.*
- [x] **9.3b Dual-level scorer, `v1.1.1` erratum, `unplanted` specificity, and license ($0, offline):**
  - Erratum release `AgentBlame-Bench v1.1.1`: fixed `_minimal` deduplication across
    unforced + forced flips in `experiments/phase6/truth.py` (previously duplicated minimal
    carrier sets caused 15/12 `single` and 17/3 `or` cases to be labelled `and`/`mixed`),
    recomputed `stability_v1_1_1.json` (`214 / 161` stable cases; overall `Element-F1`
    unchanged at `85.1% / 70.4%` for `ctxblame` and `95.5% / 88.8%` for `lasso:fq0.5:M256`).
  - Upgraded `bench/score.py` and `bench/leaderboard.py` (keeping existing `Element-F1`
    metrics backward-compatible) to add:
    1. **`Set-F1` and `Set-Exact`** over deduplicated `truth["carrier_sets"]` plus a derived
       `multi_set` (`and` ∪ `mixed`) regime group so `AND` vs `OR` recovery is scored directly;
    2. **`unplanted members`** and **`Strict-Prec`** (counting unplanted units as false
       positives) surfaced in `LEADERBOARD.md`, exposing noisy methods (`self_explain_full`:
       `1.02 / 0.63` unplanted/case, `69% / 71%` `Strict-Prec` vs `0.09 / 0.02` for `ctxblame`).
  - Added HTTP retry/backoff logic (with unit tests) to `experiments/phase7/baselines.py`
    (`ContextCite` prefill client) ahead of the GPU session.
  - Finalized license in `bench/DATASHEET.md` and `bench/croissant.json`: code `MIT`;
    benchmark prompt templates/annotations `CC BY 4.0`, plus a standard Llama 3.1 Community
    License (`Built with Llama`) attribution notice covering the Llama-3.1-8B integer
    transition counts `(n, k_given, k)` (no model text is distributed).
- [ ] **9.4 Cross-family breadth** (single GPU session, ~3.5 h on 1× RTX 5090):
  - Re-run only the missing `35` (Qwen) and `55` (Llama) `ContextCite` cases with retries
    (~20 min) so `LEADERBOARD.md` has complete `250/250` coverage.
  - Add **1 open model from a third model family** that fits one 32 GB GPU (e.g.
    `GLM-4-9B`, `Gemma-3-12B`, or `Mistral-Small-24B`): `N = 25` tables (~30 min,
    validated by `9.3`), `ctxblame` (`v0.2.2` + `v0.3` `--design random`), and core
    checked designs (`fq0.5`, `q0.5` at `M ≤ 256`; no 5-`q` × 512 sweep). Ships in
    `bench v1.2`.
  - *Prep done offline (2026-12-01, [experiments/phase9](../experiments/phase9/README.md#step-2b-prep-2026-12-01-offline-0)):*
    `run_cc_resume.sh` + `merge_cc.py`, and `run_p94.sh` with Mistral-Nemo-12B (HF tokenizer
    and a patched template for vLLM 0.34's 9-character tool ids), checked by `preflight.py`.
- [ ] **9.5 Wild steps with measured truth** (same GPU session, ~3 h on 1× RTX 5090):
  on the `25–30` captured wild steps from `8.2`, take candidate elements ($m \le 4$:
  union of reported causes plus annotated rule/context spans, ≤ 16 cells × `N = 25` ≈
  400 replays/step) and measure interventional coalition tables, directly testing
  `intent-level E` and multi-file decisions beyond synthetic `bash` templates.
  *Prep done offline (2026-12-01):* `prescreen95.py`, `candidates95.py`, wild tables in
  `tables.py`, `score95.py` (bench scorer) and `run_p95.sh`. Open: how intent-level E steps
  are scored when an element collapses E (`--intent-e-policy`, for advisor review).
- [ ] **9.6 Closed-API slice:** merged into `8.5` above (`--budget 7.0` hard cap).
- [ ] **9.7 Paper & Preprint ($0):** 8–9 page LaTeX paper (`paper/`) presenting the
  combined A + B story, reproducible table/figure scripts, public **arXiv** release,
  and an anonymized submission package for **COLM 2027 / NeurIPS 2027 D&B**.

**Gate:** the package installs and scores offline from a clean checkout, the
datasheet and Croissant file validate, and every table/figure in `paper/` regenerates
from committed artifacts.

### After the paper — `v0.3` adoption

`ctxblame import` for Claude Code / OpenCode transcripts (best effort, marked
reconstructed), `ctxblame verify --replace-text`, `--chain` case studies, and release notes.

## 4. Budget-Constrained Execution Order (revised 2026-12-01)

Total remaining compute/API target: **~¥45–50 RMB** (domestic API trace capture + one
~8–9 h `1× RTX 5090` session) + **$6–$8 USD** (hard-capped closed-API validation).

1. **Step 1 — `$0` Offline Package (`9.3b` + `7.4`):**
   - Dual-level metrics (`Element-F1` + `Set-Exact` / `Fix-Rate` + `unplanted`) in
     `bench/score.py` and `bench/leaderboard.py`;
   - Boolean `AND`/`OR` bundle partitioning in `src/ctxblame/design.py` (`7.4`), verified
     on `7.1` replays and `sim73.py`;
   - HTTP retries in `experiments/phase7/baselines.py` (`ContextCite` prefill client);
   - `CC BY 4.0` + Llama 3.1 attribution notice in `bench/DATASHEET.md` and `croissant.json`.
2. **Step 2 — Wild Trace Capture + Single GPU Session (~¥45–50 RMB total):**
   - `8.2`: capture `25–30` multi-decision wild steps (`file selection`, `intent-level E`,
     `convention`) via `ctxblame wrap` over cheap domestic API (`¥5–10 RMB`);
   - One `1× RTX 5090` session (~8–9 h, `¥35–40 RMB`) running four jobs back-to-back:
     (a) missing `35 + 55` `ContextCite` cases (~20 min),
     (b) `experiments/phase7/run_p73.sh` end-to-end `v0.3` confirmation (`3 seeds × 2 models`, ~1.5–2 h),
     (c) `9.4` 3rd model family at `N = 25` + core designs (~3 h),
     (d) `9.5` mini coalition tables (`m ≤ 4`, `N = 25`) on the `25–30` wild steps (~3 h);
   - Export `AgentBlame-Bench v1.2` (`bench/export.py`).
3. **Step 3 — Closed-API Validation (`8.5`, `$6–$8 USD`, `--budget 7.0`):**
   - After explicit user approval, run 12–15 stratified steps on Claude 3.5 Haiku
     (`/v1/messages`) to measure black-box attribution (`ContextCite` `N/A`) and real
     billed `cache_control` savings.
4. **Step 4 — Manuscript, arXiv & Submission (`9.7`, `$0`):**
   - Draft `paper/` in LaTeX, verify all numbers against `bench/` and `experiments/`,
     prepare public **arXiv** release first, then build anonymized review artifacts.

## 5. Escalation & Stop Gates (Multi-Agent Protocol)

An executing coding agent MUST **stop immediately, summarize measured evidence, and wait
for user / research-advisor review** rather than improvising changes whenever:

1. **Gate miss or empirical reversal:** any step misses its quantitative gate (e.g. `7.4`
   loses `> 1 pp` `Element-F1` or fails to reach `≥ 80%` Qwen `AND` `Set-Exact`;
   `run_p73.sh` fresh seeds diverge from `certify73.py` by `> 3 pp`; wild `intent-level E`
   results contradict the `7.2` gate hypothesis).
2. **Statistical or benchmark invariance:** a change alters existing `bench v1.1`
   `Element-F1` numbers, breaks `tests/test_bench.py`, or pushes null false-certificate
   rates above `α = 0.05`.
3. **Spend or scope boundary:** before starting **any** paid API command or remote GPU
   job, if projected GPU wall time exceeds `9 h` on `1× RTX 5090`, if paid API spend
   approaches `$7.00`, or if an issue suggests altering the combined A + B paper thesis
   or adding runtime dependencies.
