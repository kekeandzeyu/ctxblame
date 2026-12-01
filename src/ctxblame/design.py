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
from typing import TYPE_CHECKING

from .stats import fisher_greater, holm

if TYPE_CHECKING:  # blame imports this module
    from .blame import Chunk

MIN_ROWS = 10  # fewer usable rows than this: the ranking says nothing
RANKERS = ("lasso", "banzhaf")
FORCED_SHARE = 0.75  # of the rows, when E can be forced (7.3: certify73.py)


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


@dataclass
class DesignResult:
    claims: list[Claim]
    units: list  # Chunk per unit index
    info: dict = field(default_factory=dict)


async def run_design(test, coarse: list[Chunk], rows: int = 256, q: float = 0.5, k: int = 4, est: str = "lasso",
                     force: bool = True, seed: int = 0, alpha: float = 0.05,
                     forced_share: float = FORCED_SHARE) -> DesignResult:
    """Replay the design (``test`` is a ``blame.Tester``; its ``rows`` replays one
    request per row) and certify its top units on the held-out half."""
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
    families = [("choice", True, rows_f[:hf], rows_f[hf:])] if forced else [("choice", False, rows_u[:hu], rows_u[hu:])]
    if conditional and rows_u:
        families.append(("action", False, rows_u[:hu], rows_u[hu:]))
    claims, informative = split_certify(families, d, k, est, alpha)
    usable = {what: len(outcome_rows(rows_f if f else rows_u, what)[0]) for what, f, _, _ in families}
    info = {"rows": rows, "q": q, "rank": est, "top_k": k, "units": d, "alpha": alpha,
            "forced_rows": len(rows_f), "unforced_rows": len(rows_u), "usable_rows": usable,
            "informative": informative,
            "tested": [{"id": units[c.unit].id, "what": c.what, "forced": c.forced, "rank": c.rank,
                        "removed": list(c.removed), "kept": list(c.kept), "effect": c.effect,
                        "p_value": c.p_value, "p_adjusted": c.p_adjusted, "certified": c.certified}
                       for c in claims]}
    return DesignResult(claims, units, info)
