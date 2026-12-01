"""Random design with held-out certification: ``ctxblame why --design random`` (Phase 7.3).

Phase 7.1 found that a non-adaptive random design (each unit removed with probability
1 - q, one replay per row, E forced by ``tool_choice``) ranked by Lasso beats the adaptive
search at matched budgets, but its reports carry no error guarantee. This is the v0.3
engine: the same design, with every reported unit certified on rows the ranking never saw.

1. Units: every line, with each tool call + result pair as one unit (as 7.1).
2. ``rows`` random rows, one replay each. When E is a tool that can be forced, 3/4 of
   them force it (they measure the choice, P(A | do(E))) and 1/4 do not (they measure
   E itself, for preconditions). Otherwise every row is unforced and serves both: the
   choice among the rows in E, preconditions over all rows.
3. Each design is split in half. On the first half, units are ranked by Lasso (or
   Banzhaf) on "not A" (choice) or "not E" (preconditions); the top ``k`` of each
   ranking are the candidates.
4. On the second half, each candidate gets a one-sided Fisher exact test of "not A"
   (or "not E") between the rows that removed it and the rows that kept it. A row's
   removals are independent of each other and of the model's sampling, so under the
   null "removing u does not raise the rate on average over the design" the 2x2 table
   is a table of independent pairs and the test is exact. Holm across all candidates
   of both rankings controls the family-wise error of the report at ``alpha``,
   conditional on the first half (sample splitting).

A certified unit is an *average* effect over random contexts (its Banzhaf value), not
the v0.2 claim "removing this minimal set flips the choice below half": one member of a
3-way OR bundle has a small average effect, but a positive one.

Offline, on the 7.1 replays (``experiments/phase7/certify73.py``), 256 rows with k = 4
score 94% / 87% F1 (Qwen3-14B / Llama-3.1-8B; the checked Lasso baseline 95% / 89%,
the adaptive search 85% / 70%), with every reported unit certified.

Pure Python: the estimators run on at most a few hundred rows, so no numpy.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from itertools import combinations
from typing import TYPE_CHECKING

from .stats import fisher_greater, holm

if TYPE_CHECKING:  # blame imports this module
    from .blame import Chunk

MIN_ROWS = 10  # fewer usable rows than this: the ranking says nothing
RANKERS = ("lasso", "banzhaf")
FORCED_SHARE = 0.75  # of the rows, when E can be forced (7.3: certify73.py)
MAX_PARTITION_PROBES = 20  # hard cap on optional fresh confirmation replays for sparse subcells (7.4)
SPARSE_SUBCELL_MIN = 4  # trigger sparse confirmation probes only when a singleton/empty subcell has < this many rows


def design_units(coarse: list[Chunk]) -> tuple[list[Chunk], list[int]]:
    """The units a design row may remove, and each unit's parent pair (-1 if none).

    Every line, and every tool call + result pair as one unit next to its own lines
    (a pair can only be removed whole: its call and its result go together)."""
    units: list[Chunk] = []
    parent: list[int] = []
    for c in coarse:
        if c.id.startswith("pair:"):
            units.append(c)
            parent.append(-1)
            p = len(units) - 1
            for ch in c.children:
                units.append(ch)
                parent.append(p)
        else:
            for ch in c.children or [c]:
                units.append(ch)
                parent.append(-1)
    return units, parent


def masks(d: int, q: float, m: int, rng: random.Random) -> list[list[int]]:
    """``m`` rows of removed unit indices, each unit removed with probability 1 - q."""
    return [[i for i in range(d) if rng.random() >= q] for _ in range(m)]


def removal_ids(removed: list[int], units: list[Chunk], parent: list[int]) -> frozenset[str]:
    """Chunk ids to remove for one row (a removed pair's lines go with it)."""
    r = set(removed)
    return frozenset(units[i].id for i in removed if parent[i] not in r)


def effective(removed: list[int], parent: list[int]) -> set[int]:
    """Units gone from the request: the removed ones and the lines of a removed pair."""
    r = set(removed)
    return {i for i in range(len(parent)) if i in r or parent[i] in r}


def banzhaf(rows: list[set[int]], y: list[float], d: int, min_n: int = 2) -> list[float]:
    """mean(y | unit removed) - mean(y | unit kept) per unit; 0 where either side has
    fewer than ``min_n`` rows (maximum-sample-reuse Banzhaf, as 7.1)."""
    n, total = len(rows), sum(y)
    s1, n1 = [0.0] * d, [0] * d
    for r, v in zip(rows, y):
        for j in r:
            s1[j] += v
            n1[j] += 1
    out = []
    for j in range(d):
        if n1[j] < min_n or n - n1[j] < min_n:
            out.append(0.0)
        else:
            out.append(s1[j] / n1[j] - (total - s1[j]) / (n - n1[j]))
    return out


def lasso(rows: list[set[int]], y: list[float], d: int, alpha: float = 0.01,
          sweeps: int = 500, tol: float = 1e-7) -> list[float]:
    """Lasso coefficients of y on the standardized removal indicators (7.1's
    ``lasso_stats``: objective (1/2n)·||y - ȳ - Zw||² + alpha·||w||₁, population sd).

    Cyclic coordinate descent on sparse binary columns. The residual is kept as
    ``rb[i] + off``: a centred column changes every row by the same amount
    (``off``) plus its own rows, so a sweep costs the number of removals."""
    n = len(rows)
    w = [0.0] * d
    if n == 0:
        return w
    col: list[list[int]] = [[] for _ in range(d)]
    for i, r in enumerate(rows):
        for j in r:
            col[j].append(i)
    ybar = sum(y) / n
    rb = [v - ybar for v in y]
    sum_rb = sum(rb)
    off = 0.0
    stats = []
    for j in range(d):
        m = len(col[j]) / n
        sd = math.sqrt(m * (1 - m))
        stats.append((m, sd))
    for _ in range(sweeps):
        biggest = 0.0
        for j in range(d):
            m, sd = stats[j]
            if sd == 0.0:
                continue
            # (1/n) Σ_i z_ij r_i, with Σ over the column's rows; the ``off`` terms cancel
            rho = (sum(rb[i] for i in col[j]) - m * sum_rb) / (sd * n) + w[j]
            new = math.copysign(max(abs(rho) - alpha, 0.0), rho)
            delta = new - w[j]
            if delta:
                w[j] = new
                off += delta * m / sd
                step = delta / sd
                for i in col[j]:
                    rb[i] -= step
                sum_rb -= step * len(col[j])
                biggest = max(biggest, abs(delta))
        if biggest < tol:
            break
    return w


def rank(est: str, rows: list[set[int]], y: list[float], d: int) -> list[int] | None:
    """Unit indices, most harmful to remove first (ties by position); None when the
    rows cannot rank anything (too few, or the outcome never or always happens)."""
    if len(y) < MIN_ROWS or min(y) == max(y):
        return None
    s = lasso(rows, y, d) if est == "lasso" else banzhaf(rows, y, d)
    return sorted(range(d), key=lambda j: (-s[j], j))


Row = tuple[set[int], bool, bool, bool]  # (units gone, ok, in E, A)


def outcome_rows(rows: list[Row], what: str) -> tuple[list[set[int]], list[float]]:
    """(units gone, bad) per usable row: ``choice``, bad = not A among the rows in E;
    ``action``, bad = not E among the ok rows."""
    xs, ys = [], []
    for eff, ok, in_e, a in rows:
        if not ok or (what == "choice" and not in_e):
            continue
        xs.append(set(eff))
        ys.append(0.0 if (a if what == "choice" else in_e) else 1.0)
    return xs, ys


@dataclass
class Claim:
    """One candidate unit and its test on the held-out rows."""
    unit: int
    what: str  # choice | action
    forced: bool  # measured with E forced
    removed: tuple[int, int]  # (bad, rows) with the unit removed
    kept: tuple[int, int]  # (bad, rows) with the unit kept
    p_value: float = 1.0
    p_adjusted: float = 1.0
    certified: bool = False
    rank: int = 0  # position in its ranking (0 = first)

    @property
    def effect(self) -> float | None:
        """Rise in the "bad" rate when the unit is removed (held-out rows)."""
        (a, n1), (c, n0) = self.removed, self.kept
        return a / n1 - c / n0 if n1 and n0 else None


def split_certify(families: list[tuple[str, bool, list[Row], list[Row]]], d: int, k: int = 4,
                  est: str = "lasso", alpha: float = 0.05) -> tuple[list[Claim], dict[str, bool]]:
    """Rank on the first rows, test the top ``k`` on the held-out rows, Holm over all.

    ``families``: (``choice`` | ``action``, forced, ranking rows, held-out rows). Returns
    every tested candidate (certified or not), and per family whether its ranking was
    informative (enough rows, and the outcome both happened and did not)."""
    claims: list[Claim] = []
    informative: dict[str, bool] = {}
    for what, forced, rank_rows, test_rows in families:
        order = rank(est, *outcome_rows(rank_rows, what), d)
        informative[what] = order is not None
        tx, ty = outcome_rows(test_rows, what)
        for r, u in enumerate((order or [])[:k]):
            a = sum(1 for x, y in zip(tx, ty) if u in x and y)
            n1 = sum(1 for x in tx if u in x)
            c = sum(1 for x, y in zip(tx, ty) if u not in x and y)
            n0 = len(tx) - n1
            claims.append(Claim(u, what, forced, (a, n1), (c, n0), fisher_greater(a, n1 - a, c, n0 - c), rank=r))
    for c, p in zip(claims, holm([c.p_value for c in claims])):
        c.p_adjusted, c.certified = p, p <= alpha
    return claims, informative


def _collapse_children(certified_units: list[int], parent: list[int] | None) -> tuple[list[int], dict[int, list[int]]]:
    """Attach certified child lines to their certified parent pair so a pair and its own
    line are partitioned as one entity and re-attached to the same bundle afterwards."""
    uniq = list(dict.fromkeys(certified_units))
    if not parent:
        return uniq, {}
    u_set = set(uniq)
    attached: dict[int, list[int]] = {}
    core: list[int] = []
    for u in uniq:
        p = parent[u] if 0 <= u < len(parent) else -1
        if p >= 0 and p in u_set:
            attached.setdefault(p, []).append(u)
        else:
            core.append(u)
    return core, attached


def _expand_children(bundles: list[list[int]], attached: dict[int, list[int]]) -> list[list[int]]:
    if not attached:
        return bundles
    out = []
    for grp in bundles:
        expanded = list(grp)
        for u in grp:
            expanded.extend(attached.get(u, ()))
        out.append(expanded)
    return out


def subcell_counts(core: list[int], test_rows: list[Row], what: str = "choice") -> dict[frozenset[int], tuple[int, int]]:
    """Aggregate ``(bad, n)`` on held-out ``test_rows`` for every subset S <= ``core``."""
    xs, ys = outcome_rows(test_rows, what)
    cset = set(core)
    counts: dict[frozenset[int], list[int]] = {
        frozenset(c): [0, 0] for r in range(len(core) + 1) for c in combinations(core, r)
    }
    for x, y in zip(xs, ys):
        sub = frozenset(x & cset)
        counts[sub][0] += int(y > 0.5)
        counts[sub][1] += 1
    return {k: (v[0], v[1]) for k, v in counts.items()}


def partition_bundles(certified_units: list[int], test_rows: list[Row], parent: list[int] | None = None,
                      what: str = "choice", min_subcell: int = 2,
                      singleton_probes: dict[int, tuple[int, int]] | None = None,
                      base_keep: float | None = None) -> tuple[list[list[int]], dict[frozenset[int], tuple[int, int]]]:
    """Partition/cover already-certified units into minimal AND/OR bundles (Phase 7.4).

    Uses ONLY the held-out ``test_rows`` (plus optional fresh full-context singleton probes
    ``singleton_probes[u] = (bad, n)`` when held-out subcells are sparse). Never adds
    uncertified units and never drops certified units: the union of returned bundles
    always equals ``set(certified_units)``, preserving unit-level FWER <= alpha and
    Element-F1 identically to 7.3.
    """
    uniq = list(dict.fromkeys(certified_units))
    if not uniq:
        return [], {}
    if len(uniq) == 1:
        return [[uniq[0]]], {}
    core, attached = _collapse_children(uniq, parent)
    if len(core) == 1:
        return _expand_children([[core[0]]], attached), {}
    if len(core) > 6:  # guard against exponential blowup for huge --top-k
        return _expand_children([list(core)], attached), {}

    counts = subcell_counts(core, test_rows, what)
    b0, n0 = counts[frozenset()]
    if n0 == 0 and base_keep is None:
        return _expand_children([list(core)], attached), counts
    p0_keep = ((n0 - b0) / n0) if n0 > 0 else float(base_keep or 0.0)
    tau_keep = 0.5 * p0_keep

    # Optional fresh singleton-removal probes override sparse held-out singleton subcells
    eff_counts = dict(counts)
    if singleton_probes:
        for u, (pb, pn) in singleton_probes.items():
            if pn > 0 and frozenset({u}) in eff_counts:
                eff_counts[frozenset({u})] = (pb, pn)

    flips: list[frozenset[int]] = []
    for sub, (bad, n) in eff_counts.items():
        if not sub or n == 0:
            continue
        p_keep = (n - bad) / n
        if p_keep <= tau_keep and (n >= min_subcell or p_keep == 0.0):
            flips.append(sub)
    if not flips:
        return _expand_children([list(core)], attached), eff_counts
    mins = sorted((s for s in flips if not any(t < s for t in flips)), key=lambda s: (len(s), sorted(s)))
    covered = set().union(*mins)
    rem = [u for u in core if u not in covered]
    bundles = [sorted(s) for s in mins]
    if rem:
        bundles.append(rem)
    return _expand_children(bundles, attached), eff_counts


@dataclass
class DesignResult:
    claims: list[Claim]
    units: list  # Chunk per unit index
    info: dict = field(default_factory=dict)
    cause_bundles: list[list[int]] = field(default_factory=list)
    precondition_bundles: list[list[int]] = field(default_factory=list)
    bundle_stats: dict[tuple[int, ...], tuple[tuple[int, int], tuple[int, int]]] = field(default_factory=dict)


async def run_design(test, coarse: list[Chunk], rows: int = 256, q: float = 0.5, k: int = 4, est: str = "lasso",
                     force: bool = True, seed: int = 0, alpha: float = 0.05,
                     forced_share: float = FORCED_SHARE,
                     max_partition_probes: int = MAX_PARTITION_PROBES) -> DesignResult:
    """Replay the design (``test`` is a ``blame.Tester``; its ``rows`` replays one
    request per row), certify its top units on the held-out half, and partition the
    certified units into minimal AND/OR bundles (Phase 7.4)."""
    units, parent = design_units(coarse)
    d = len(units)
    conditional = test.given_matcher is not None and test.given_target is not None
    forced = bool(force and conditional and getattr(test, "force_tool", None) is not None
                  and await test.can_force())
    n_forced = round(rows * min(max(forced_share, 0.0), 1.0)) if forced else 0
    plan_f = masks(d, q, n_forced, random.Random(f"ctxblame-design-{seed}-fq{q}"))
    plan_u = masks(d, q, rows - n_forced, random.Random(f"ctxblame-design-{seed}-q{q}"))
    # one after the other: each call has its own replayer, so in parallel they would
    # double the --concurrency the user set
    got_f = await test.rows([removal_ids(r, units, parent) for r in plan_f], forced=True) if plan_f else []
    got_u = await test.rows([removal_ids(r, units, parent) for r in plan_u])
    rows_f: list[Row] = [(effective(r, parent), *o) for r, o in zip(plan_f, got_f)]
    rows_u: list[Row] = [(effective(r, parent), *o) for r, o in zip(plan_u, got_u)]
    hf, hu = len(rows_f) // 2, len(rows_u) // 2
    choice_test = rows_f[hf:] if forced else rows_u[hu:]
    families = [("choice", True, rows_f[:hf], rows_f[hf:])] if forced else [("choice", False, rows_u[:hu], rows_u[hu:])]
    if conditional and rows_u:
        families.append(("action", False, rows_u[:hu], rows_u[hu:]))
    claims, informative = split_certify(families, d, k, est, alpha)

    # 7.4: Boolean AND/OR bundle partitioning over certified units (union-preserving)
    cert_choice = [c.unit for c in claims if c.certified and c.what == "choice"]
    cert_pre = [c.unit for c in claims if c.certified and c.what == "action"]
    probes_used = 0
    singleton_probes: dict[int, tuple[int, int]] = {}
    core_choice, _ = _collapse_children(cert_choice, parent)
    if 2 <= len(core_choice) <= 6 and max_partition_probes > 0:
        raw_counts = subcell_counts(core_choice, choice_test, "choice")
        sparse_units = [u for u in core_choice if raw_counts[frozenset({u})][1] < SPARSE_SUBCELL_MIN]
        if sparse_units:
            per_unit = min(5, max_partition_probes // len(sparse_units))
            if per_unit >= 1:
                probe_plan = [u for u in sparse_units for _ in range(per_unit)]
                probe_got = await test.rows([removal_ids([u], units, parent) for u in probe_plan], forced=forced)
                probes_used = len(probe_plan)
                acc: dict[int, list[int]] = {u: [0, 0] for u in sparse_units}
                for u, (ok, in_e, a) in zip(probe_plan, probe_got):
                    if ok and in_e:
                        acc[u][0] += int(not a)
                        acc[u][1] += 1
                singleton_probes = {u: (v[0], v[1]) for u, v in acc.items() if v[1] > 0}

    base_keep = getattr(test, "baseline_rate", None)
    cause_bundles, choice_counts = partition_bundles(
        cert_choice, choice_test, parent, what="choice",
        singleton_probes=singleton_probes or None, base_keep=base_keep,
    )
    pre_bundles, _ = partition_bundles(cert_pre, rows_u[hu:], parent, what="action") if cert_pre and rows_u else (
        [[u] for u in cert_pre], {}
    )
    bundle_stats: dict[tuple[int, ...], tuple[tuple[int, int], tuple[int, int]]] = {}
    if choice_counts:
        kept_all = choice_counts.get(frozenset(), (0, 0))
        core_set = set(core_choice)
        for grp in cause_bundles:
            key = frozenset(u for u in grp if u in core_set)
            if key in choice_counts:
                bundle_stats[tuple(grp)] = (choice_counts[key], kept_all)

    usable = {what: len(outcome_rows(rows_f if f else rows_u, what)[0]) for what, f, _, _ in families}
    info = {"rows": rows, "q": q, "rank": est, "top_k": k, "units": d, "alpha": alpha,
            "forced_rows": len(rows_f), "unforced_rows": len(rows_u), "usable_rows": usable,
            "informative": informative,
            "cause_bundles": [[units[u].id for u in grp] for grp in cause_bundles],
            "precondition_bundles": [[units[u].id for u in grp] for grp in pre_bundles],
            "partition_probes": probes_used,
            "tested": [{"id": units[c.unit].id, "what": c.what, "forced": c.forced, "rank": c.rank,
                        "removed": list(c.removed), "kept": list(c.kept), "effect": c.effect,
                        "p_value": c.p_value, "p_adjusted": c.p_adjusted, "certified": c.certified}
                       for c in claims]}
    return DesignResult(claims, units, info, cause_bundles=cause_bundles,
                        precondition_bundles=pre_bundles, bundle_stats=bundle_stats)
