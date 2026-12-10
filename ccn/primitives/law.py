"""Evidence-only checks and immutable record values for the M5 law tissue.

This module receives observed operation facts. It has no access to generators,
world names, hidden tables, or answer labels.
"""
from dataclasses import dataclass

PENDING = "PENDING"
ACCEPTED = "ACCEPTED"
REJECTED = "REJECTED"
RETRACTED = "RETRACTED"
INCONSISTENT = "INCONSISTENT"
LAW_ID = "ASSOCIATIVITY"
STATE_TAG = "m5-associativity-v2"
LEGACY_STATE_TAG = "m5-associativity-v1"


@dataclass(frozen=True, slots=True)
class AssociativityCheck:
    triple: tuple[int, int, int]
    keys: tuple[tuple[int, int], tuple[int, int], tuple[int, int], tuple[int, int]]
    left_value: int
    right_value: int

    @property
    def violates(self) -> bool:
        return self.left_value != self.right_value


@dataclass(frozen=True, slots=True)
class EvidenceEvaluation:
    mode: str
    domain_size: int
    resolved_facts: tuple[tuple[int, int, int], ...]
    checks: tuple[AssociativityCheck, ...]
    independent_checks: tuple[AssociativityCheck, ...]
    strict_checks: tuple[AssociativityCheck, ...]
    strict_independent_checks: tuple[AssociativityCheck, ...]

    @property
    def violations(self) -> int:
        return sum(check.violates for check in self.checks)

    @property
    def independent_zero_violations(self) -> int:
        return sum(not check.violates for check in self.independent_checks)


def _validate_mode(mode: str) -> None:
    if mode not in ("clean", "noisy"):
        raise ValueError("mode must be 'clean' or 'noisy'")


def _aggregate_supports(
    fact_supports: tuple[tuple[int, int, int, int], ...], domain_size: int,
) -> tuple[tuple[int, int, int, int], ...]:
    if not isinstance(fact_supports, (tuple, list)):
        raise TypeError("fact_supports must be an immutable sequence")
    totals: dict[tuple[int, int, int], int] = {}
    for row in fact_supports:
        if not isinstance(row, (tuple, list)) or len(row) != 4:
            raise ValueError("Each fact support must be (left, right, value, count)")
        left, right, value, count = row
        if any(not isinstance(v, int) or isinstance(v, bool) for v in row):
            raise ValueError("Fact support fields must be integers")
        if not all(0 <= v < domain_size for v in (left, right, value)):
            raise ValueError("Fact support value is outside the configured domain")
        if count < 1:
            raise ValueError("Fact support count must be positive")
        key = (left, right, value)
        totals[key] = totals.get(key, 0) + count
    return tuple((*key, count) for key, count in sorted(totals.items()))


def merge_fact_supports(
    existing: tuple[tuple[int, int, int, int], ...],
    incoming: tuple[tuple[int, int, int, int], ...],
    domain_size: int,
) -> tuple[tuple[int, int, int, int], ...]:
    return _aggregate_supports((*existing, *incoming), domain_size)


def _resolved_facts(
    supports: tuple[tuple[int, int, int, int], ...], mode: str,
) -> dict[tuple[int, int], int]:
    values: dict[tuple[int, int], dict[int, int]] = {}
    for left, right, value, count in supports:
        by_value = values.setdefault((left, right), {})
        by_value[value] = by_value.get(value, 0) + count
    resolved = {}
    for key, counts in values.items():
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        if mode == "clean":
            if len(ranked) == 1:
                resolved[key] = ranked[0][0]
            continue
        top_value, top_count = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0
        total_count = sum(counts.values())
        minimum_support = (total_count + 1) // 2
        minimum_margin = (3 * total_count + 15) // 16
        if top_count >= minimum_support and top_count - runner_up >= minimum_margin:
            resolved[key] = top_value
    return resolved


def _premise_determined(k1: tuple[int, int], k2: tuple[int, int],
                        k3: tuple[int, int], k4: tuple[int, int]) -> bool:
    premises = {k1, k2}
    return k3 in premises and k4 in premises


def _independent_greedy(
    checks: tuple[AssociativityCheck, ...],
) -> tuple[AssociativityCheck, ...]:
    selected = []
    used_keys: set[tuple[int, int]] = set()
    # Checks are already in lexicographic triple order. Check keys may overlap
    # within a check; only key reuse across selected checks is disallowed.
    for check in checks:
        keys = set(check.keys)
        if keys.isdisjoint(used_keys):
            selected.append(check)
            used_keys.update(keys)
    return tuple(selected)


def evaluate_associativity(
    fact_supports: tuple[tuple[int, int, int, int], ...],
    *, domain_size: int = 8, mode: str = "clean",
) -> EvidenceEvaluation:
    """Enumerate resolved, non-tautological checks in lexicographic order."""
    _validate_mode(mode)
    if not isinstance(domain_size, int) or isinstance(domain_size, bool) or domain_size < 1:
        raise ValueError("domain_size must be a positive integer")
    supports = _aggregate_supports(fact_supports, domain_size)
    facts = _resolved_facts(supports, mode)
    checks = []
    strict_checks = []
    for a in range(domain_size):
        for b in range(domain_size):
            k1 = (a, b)
            if k1 not in facts:
                continue
            x = facts[k1]
            for c in range(domain_size):
                k2 = (b, c)
                if k2 not in facts:
                    continue
                y = facts[k2]
                k3 = (x, c)
                k4 = (a, y)
                if k3 == k4 or k3 not in facts or k4 not in facts:
                    continue
                if _premise_determined(k1, k2, k3, k4):
                    continue
                check = AssociativityCheck(
                    (a, b, c), (k1, k2, k3, k4), facts[k3], facts[k4],
                )
                checks.append(check)
                if len(set(check.keys)) == 4:
                    strict_checks.append(check)
    check_tuple = tuple(checks)
    strict_tuple = tuple(strict_checks)
    return EvidenceEvaluation(
        mode, domain_size,
        tuple((a, b, value) for (a, b), value in sorted(facts.items())),
        check_tuple, _independent_greedy(check_tuple), strict_tuple,
        _independent_greedy(strict_tuple),
    )


def violations_within_noise_budget(eligible_count: int, violations: int) -> bool:
    if (not isinstance(eligible_count, int) or isinstance(eligible_count, bool)
            or eligible_count < 0 or not isinstance(violations, int)
            or isinstance(violations, bool) or violations < 0):
        raise ValueError("check and violation counts must be non-negative integers")
    return violations <= (eligible_count * 5) // 100


def acceptance_status(
    mode: str, eligible_count: int, independent_zero_violations: int,
    violations: int,
) -> str:
    """Apply the preregistered clean/noisy acceptance boundaries."""
    _validate_mode(mode)
    if min(eligible_count, independent_zero_violations, violations) < 0:
        raise ValueError("evidence counts must be non-negative")
    if mode == "clean":
        if violations:
            return REJECTED
        return ACCEPTED if independent_zero_violations >= 3 else PENDING
    if eligible_count < 20:
        return PENDING
    if not violations_within_noise_budget(eligible_count, violations):
        return REJECTED
    return ACCEPTED if independent_zero_violations >= 3 else PENDING


@dataclass(frozen=True, slots=True)
class LawRecord:
    """Immutable associative-law state serialized into engine-owned tuples."""

    version: int
    status: str
    mode: str
    domain_size: int
    fact_supports: tuple[tuple[int, int, int, int], ...]
    checks: tuple[AssociativityCheck, ...]
    independent_triples: tuple[tuple[int, int, int], ...]
    violations: int
    retractions: int = 0
    conflicting_keys: tuple[tuple[int, int], ...] = ()
    incomplete_feedback_drops: int = 0

    @property
    def law_id(self) -> str:
        return LAW_ID

    def to_state(self) -> tuple:
        check_state = tuple(
            (check.triple, check.keys, check.left_value, check.right_value)
            for check in self.checks
        )
        return (
            STATE_TAG, self.version, self.status, self.mode, self.domain_size,
            self.fact_supports, check_state, self.independent_triples,
            self.violations, self.retractions, self.conflicting_keys,
            self.incomplete_feedback_drops,
        )

    @classmethod
    def from_state(cls, state: tuple) -> "LawRecord | None":
        if not state:
            return None
        if not isinstance(state, tuple) or state[0] not in (STATE_TAG, LEGACY_STATE_TAG):
            raise ValueError("Invalid M5 law-record state")
        if state[0] == LEGACY_STATE_TAG and len(state) == 10:
            (_, version, status, mode, domain_size, supports, checks_raw,
             independent, violations, retractions) = state
            conflicts, incomplete_drops = (), 0
        elif state[0] == STATE_TAG and len(state) == 12:
            (_, version, status, mode, domain_size, supports, checks_raw,
             independent, violations, retractions, conflicts,
             incomplete_drops) = state
        else:
            raise ValueError("Invalid M5 law-record state")
        checks = tuple(
            AssociativityCheck(tuple(triple), tuple(tuple(key) for key in keys), left, right)
            for triple, keys, left, right in checks_raw
        )
        return cls(version, status, mode, domain_size, supports, checks,
                   independent, violations, retractions,
                   tuple(tuple(key) for key in conflicts), incomplete_drops)


def update_law_record(
    previous: LawRecord | None,
    fact_supports: tuple[tuple[int, int, int, int], ...],
    *, mode: str, domain_size: int,
) -> LawRecord:
    """Merge evidence, preserve terminal decisions, and version content changes."""
    prior_supports = () if previous is None else previous.fact_supports
    merged = merge_fact_supports(prior_supports, fact_supports, domain_size)
    result = evaluate_associativity(merged, domain_size=domain_size, mode=mode)
    candidate_status = acceptance_status(
        mode, len(result.checks), result.independent_zero_violations,
        result.violations,
    )
    by_key: dict[tuple[int, int], set[int]] = {}
    for left, right, value, _ in merged:
        by_key.setdefault((left, right), set()).add(value)
    conflicts = tuple(key for key, values in sorted(by_key.items()) if len(values) > 1)
    if mode == "clean" and conflicts:
        candidate_status = INCONSISTENT

    was_accepted = previous is not None and previous.status == ACCEPTED
    retractions = 0 if previous is None else previous.retractions
    terminal = {REJECTED, INCONSISTENT, RETRACTED}
    if previous is not None and previous.status in terminal:
        status = previous.status
    elif was_accepted and candidate_status != ACCEPTED:
        status = candidate_status if candidate_status == INCONSISTENT else RETRACTED
        retractions += 1
    else:
        status = candidate_status
    updated = LawRecord(
        0 if previous is None else previous.version, status, mode, domain_size,
        merged, result.checks,
        tuple(check.triple for check in result.independent_checks),
        result.violations, retractions, conflicts,
        0 if previous is None else previous.incomplete_feedback_drops,
    )
    if previous is not None and _record_content(updated) == _record_content(previous):
        return previous
    return LawRecord(
        1 if previous is None else previous.version + 1,
        updated.status, updated.mode, updated.domain_size, updated.fact_supports,
        updated.checks, updated.independent_triples, updated.violations,
        updated.retractions, updated.conflicting_keys,
        updated.incomplete_feedback_drops,
    )


def _record_content(record: LawRecord) -> tuple:
    return (
        record.status, record.mode, record.domain_size, record.fact_supports,
        record.checks, record.independent_triples, record.violations,
        record.retractions, record.conflicting_keys,
        record.incomplete_feedback_drops,
    )


def record_incomplete_feedback(
    previous: LawRecord | None, dropped_observations: int, *, mode: str,
    domain_size: int,
) -> LawRecord:
    """Keep evidence unchanged and record how many learning observations were dropped."""
    if not isinstance(dropped_observations, int) or isinstance(dropped_observations, bool) or dropped_observations < 1:
        raise ValueError("dropped_observations must be a positive integer")
    is_new_record = previous is None
    if previous is None:
        updated = update_law_record(None, (), mode=mode, domain_size=domain_size)
        previous = updated
    count = previous.incomplete_feedback_drops + dropped_observations
    if count == previous.incomplete_feedback_drops:
        return previous
    return LawRecord(
        previous.version + (0 if is_new_record else 1), previous.status, previous.mode,
        previous.domain_size, previous.fact_supports, previous.checks,
        previous.independent_triples, previous.violations, previous.retractions,
        previous.conflicting_keys, count,
    )
