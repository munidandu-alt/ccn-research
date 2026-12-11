"""Exact log-space binomial acceptance test for fixed M7 samples."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from experiments.m7_constants import DELTA, EPSILON


@dataclass(frozen=True)
class AcceptanceResult:
    accepted: bool
    tail_probability: float | None
    log_tail_probability: float | None
    short_circuited: bool


def _as_float(value: float | Fraction) -> float:
    return float(value)


def log_binomial_cdf(n: int, v: int, epsilon: float | Fraction = EPSILON) -> float:
    """Compute log(P(Binomial(n, epsilon) <= v)) using log-sum-exp."""
    p = _as_float(epsilon)
    if n < 0 or v < -1 or v > n or not 0.0 < p < 1.0:
        if v == -1 and n >= 0 and 0.0 < p < 1.0:
            return -math.inf
        raise ValueError("Require n >= 0, -1 <= v <= n, and 0 < epsilon < 1")
    if v == -1:
        return -math.inf
    if v == n:
        return 0.0
    log_p = math.log(p)
    log_q = math.log1p(-p)
    terms = [
        math.lgamma(n + 1)
        - math.lgamma(k + 1)
        - math.lgamma(n - k + 1)
        + k * log_p
        + (n - k) * log_q
        for k in range(v + 1)
    ]
    peak = max(terms)
    return peak + math.log(sum(math.exp(term - peak) for term in terms))


def acceptance_test(
    n: int,
    v: int,
    epsilon: float | Fraction = EPSILON,
    delta: float | Fraction = DELTA,
) -> AcceptanceResult:
    """Test the registered binomial-tail rule; large violations short-circuit."""
    p = _as_float(epsilon)
    d = _as_float(delta)
    if n < 0 or v < 0 or v > n:
        raise ValueError("Require n >= 0 and 0 <= v <= n")
    if not 0.0 < p < 1.0 or not 0.0 < d < 1.0:
        raise ValueError("Require 0 < epsilon, delta < 1")
    if n > 0 and v >= math.ceil(n * p):
        # For a binomial distribution, the CDF at or above its mean is >= 1/2.
        return AcceptanceResult(False, None, math.log(0.5), True)
    log_probability = log_binomial_cdf(n, v, epsilon)
    probability = math.exp(log_probability) if log_probability > -746 else 0.0
    return AcceptanceResult(log_probability <= math.log(d), probability, log_probability, False)


def minimum_n_for_violations(
    v: int, epsilon: float | Fraction = EPSILON, delta: float | Fraction = DELTA
) -> int:
    """Return the smallest n for which v violations pass the registered test."""
    if v < 0:
        raise ValueError("v must be non-negative")
    high = max(1, v + 1)
    while not acceptance_test(high, v, epsilon, delta).accepted:
        high *= 2
    low = v
    while low + 1 < high:
        middle = (low + high) // 2
        if acceptance_test(middle, v, epsilon, delta).accepted:
            high = middle
        else:
            low = middle
    return high
