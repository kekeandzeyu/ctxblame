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
  - Next: the end-to-end GPU confirmation (`run_p73.sh`, 3 seeds × 2 models). Then make
    `--design random` the v0.3 default and add it to the leaderboard.

**Gate:** baseline table on Phase 6 suite; propositions written with proofs and
matched by the measured curves. **Venue decision here:** if the gate separation
holds against tuned group testing → main track (method + theory); otherwise →
NeurIPS Datasets & Benchmarks with `AgentBlame-Bench` as the contribution.
*After 7.1 and 7.1b the separation does not hold: a checked non-adaptive design
matches or beats the v0.2 search on every measured axis. The default route is now
Datasets & Benchmarks, unless certification can be shown to matter (e.g. false
causes on wild traces, Phase 8) in a way the benchmark does not yet measure.*
*7.3 (2026-12-01): with held-out certification, certified reports no longer cost F1
(within 1 pp of the best checked baseline on the 7.1 replays with `--forced-share 1`,
2.5 pp with precondition separation). ctxblame v0.3 is
therefore a design plus certification tool, not a search. The paper stays D&B.*

### Phase 8 — External validity: wild traces and one closed API

- [x] **8.1 `ctxblame wrap -- <cmd>`** (prerequisite): ephemeral proxy port and
  `ANTHROPIC_BASE_URL` / `OPENAI_BASE_URL` injection. *Done:* one proxy per
  format on a free port, one shared trace; base URLs already set become the
  upstreams; the command's exit code is passed through (`src/ctxblame/wrap.py`,
  `tests/test_wrap.py`).
- [ ] **8.2 Tier 2 wild steps.** 50–100 wire-captured steps from 2 harnesses
  (start with one open-model harness, e.g. OpenHands, then Claude Code) on a
  SWE-bench Verified subset, with **decision types beyond the test command**:
  which file to edit, whether to run a check before a risky command, which tool
  to use.
- [ ] **8.3 Ground-truth-free metrics** on held-out fresh replays: conditional
  flip rate of the blamed set (↑), precondition collateral damage (↓),
  leave-one-in member sufficiency (↑), flips vs. replays/tokens.
- [ ] **8.4 `ctxblame verify --replace-text`** and the single-shot fix study:
  editing the full minimal OR bundle vs. the top-1 LOO / surrogate chunk.
- [ ] **8.5 Closed API (needs explicit approval, est. $25–40 under `--budget`):**
  30 stratified steps on one Claude model with `cache_control` pinning and one
  OpenAI/DeepSeek model; real billed cost and cache-read share.

**Gate:** wild results reported with CIs; paid spend logged in the ledger.

### Phase 9 — `AgentBlame-Bench` (Datasets & Benchmarks route, decided 2026-11-30)

The contribution is the benchmark: wire-exact agent requests with planted elements,
truth measured by exhaustive coalition tables (independent of any method), the
regimes that break attribution methods (OR, AND, precondition gate, `e_coupled`,
no stable decision), and reference results for ctxblame and steelmanned baselines
at matched replay budgets. 7.1/7.1b become the paper's main baseline study. 7.2 is
cut to an analysis section: the group-testing framing and the measured gate curve
(with the $P(E \mid \text{precondition removed}) > 0$ term), no separation theorem.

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
- [ ] **9.4 Breadth** (GPU, one VM session): 2–3 more open models from other
  families or sizes that fit one 32 GB GPU. Per model: tables (~1 h at N = 50,
  ~30 min at N = 25, which 9.3 shows is enough), ctxblame
  3 seeds (~1.2 h), checked baselines at the best designs only (`fq0.5`, `q0.5`;
  ~2 h). Ships as release v1.2, with the ContextCite re-run of the cases 7.1 lost and
  the v0.3 engine (`--design random`) as a reference method.
- [ ] **9.5 Real steps with measured truth** (GPU): from 8.2's wild steps, choose
  candidate elements (the union of what ctxblame and the baselines report, plus
  annotated rule lines) and run coalition tables over them. This answers "synthetic
  only".
- [ ] **9.6 Closed API** (paid, needs approval): a small truth subset on one Claude
  model, with fewer cells or a smaller N, priced before any spend.
- [ ] **9.7 Paper:** D&B draft from WRITEUP, Phase 6 and Phases 7.1/7.1b.

**Gate:** the package installs and scores offline from a clean checkout, the
datasheet and Croissant file validate, and the reference numbers reproduce.

### After the paper — `v0.3` adoption

`ctxblame import` for Claude Code / OpenCode transcripts (best effort, marked
reconstructed), `--chain` case studies, and release notes.

## 4. Order of work

Phase 5 first: 5.1 corrupts every Claude Code trace, and 5.3 is required
before any accuracy number can carry an error guarantee. Phases 6 and 7 can
overlap once the Phase 6 pilot fixes the case format. Phase 8 waits for the
Phase 7 venue decision, because it is the most expensive and its framing
depends on it.

*After the venue decision (2026-11-30, D&B):* 9.1 → 9.2 → 9.3 offline first. Then
one GPU session for 9.4, the 7.3 confirmation run, the ContextCite re-run of the
cases 7.1 lost (with retries) and 8.2/9.5 together. 9.6 is
priced and needs approval. 7.3 (the v0.3 engine) runs alongside as engineering.

*Offline work done (2026-12-01):* 7.2, the 7.3 engine, and bench v1.1. Next is the GPU
session:
1. 7.3 confirmation (`experiments/phase7/run_p73.sh`).
2. 9.4 models (→ bench v1.2).
3. The ContextCite re-run.
4. 8.2/9.5.

The ContextCite re-run still needs retries added to its prefill client. 9.6 and 9.7
follow.
