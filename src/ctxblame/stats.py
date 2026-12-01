"""Exact binomial and hypergeometric tails and Holm's step-down adjustment (for the audit stage)."""

from __future__ import annotations

import math


def binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p); 1.0 when there are no trials."""
    if n <= 0 or k >= n:
        return 1.0
    if k < 0:
        return 0.0
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    return min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1)))


def binom_sf(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p); 1.0 when there are no trials. Summed
    directly (not 1 - cdf) so small tail probabilities keep their precision."""
    if n <= 0 or k <= 0:
        return 1.0
    if k > n or p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    return min(1.0, sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def fisher_greater(a: int, b: int, c: int, d: int) -> float:
    """One-sided Fisher exact p-value for the 2x2 table [[a, b], [c, d]]: P(X >= a)
    for X hypergeometric with the table's margins (rows: unit removed / kept; columns:
    outcome bad / good). Small when "bad" is more frequent with the unit removed."""
    n1, k, n = a + b, a + c, a + b + c + d
    if n1 == 0 or k == 0:
        return 1.0
    lo, hi = max(0, n1 + k - n), min(n1, k)
    denom = math.comb(n, n1)
    return min(1.0, sum(math.comb(k, x) * math.comb(n - k, n1 - x) for x in range(max(a, lo), hi + 1)) / denom)


def holm(pvals: list[float]) -> list[float]:
    """Holm step-down adjusted p-values (same order as given); controls FWER."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [1.0] * m
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * pvals[i]))
        adj[i] = run
    return adj
