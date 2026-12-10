"""M6 candidate evidence records and frozen law-specific thresholds."""
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from bisect import bisect_left
from typing import Iterable

from .hypothesis import (
    M6_CANDIDATES, ConstantLaw, IdentityLaw, IdempotenceLaw,
    ProjectionLaw, independent_checks,
)
from .law import (
    ACCEPTED, DEFAULT_EVIDENCE_POLICY, INCONSISTENT, PENDING, REJECTED,
    RETRACTED, Candidate, EvidencePolicy, LawCheck, ObservedFact,
    ViolationPredicate,
    _resolved_facts, merge_fact_supports,
)

M6_LAW_STATE_TAG = "m6-candidate-law-v1"
M6_MIN_CHECKS = 4
M6_FAMILY_SIZE = 21
M6_FAMILY_ALPHA = 0.01
M6_PER_LAW_ALPHA = M6_FAMILY_ALPHA / M6_FAMILY_SIZE
TERMINAL_STATUSES = frozenset({REJECTED, INCONSISTENT, RETRACTED})


@dataclass(frozen=True, slots=True)
class FrozenKTable:
    """Immutable, complete law_id -> k_L table produced before benchmark runs."""

    entries: tuple[tuple[str, int | None], ...]
    calibration_digest: str

    def __post_init__(self) -> None:
        if not isinstance(self.entries, tuple):
            raise TypeError("k_L entries must be an immutable tuple")
        expected = tuple(candidate.law_id for candidate in M6_CANDIDATES)
        ids = tuple(law_id for law_id, _ in self.entries)
        if ids != expected:
            raise ValueError("k_L entries must cover the 21 candidates in canonical order")
        if not isinstance(self.calibration_digest, str) or not self.calibration_digest:
            raise ValueError("calibration_digest must be non-empty")
        if any(k is not None and (not isinstance(k, int) or isinstance(k, bool)
                                  or k < M6_MIN_CHECKS)
               for _, k in self.entries):
            raise ValueError("each accepting k_L must respect the four-check floor")

    @classmethod
    def from_mapping(cls, values: dict[str, int | None], calibration_digest: str):
        expected = tuple(candidate.law_id for candidate in M6_CANDIDATES)
        if set(values) != set(expected):
            raise ValueError("k_L mapping must contain exactly the M6 candidate IDs")
        return cls(tuple((law_id, values[law_id]) for law_id in expected),
                   calibration_digest)

    def get(self, law_id: str) -> int | None:
        for candidate_id, k_l in self.entries:
            if candidate_id == law_id:
                return k_l
        raise KeyError(law_id)

    @property
    def digest(self) -> str:
        payload = json.dumps((self.entries, self.calibration_digest),
                             separators=(",", ":")).encode("utf-8")
        return sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class CalibrationCell:
    """Per-run outcomes for one candidate and structured-null condition."""

    law_id: str
    condition_id: str
    independent_counts: tuple[int, ...]
    violations: tuple[int, ...]
    detectable: tuple[bool, ...] = ()

    def __post_init__(self) -> None:
        if (not self.law_id or not self.condition_id
                or not isinstance(self.independent_counts, tuple)
                or not isinstance(self.violations, tuple)
                or len(self.independent_counts) != len(self.violations)
                or not self.independent_counts):
            raise ValueError("malformed calibration cell")
        if not self.detectable:
            object.__setattr__(self, "detectable", (True,) * len(self.independent_counts))
        if (not isinstance(self.detectable, tuple)
                or len(self.detectable) != len(self.independent_counts)
                or any(not isinstance(value, bool) for value in self.detectable)):
            raise ValueError("detectable flags must match calibration runs")
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 0
               for value in (*self.independent_counts, *self.violations)):
            raise ValueError("calibration counts must be non-negative integers")


def _binomial_cdf(k: int, n: int, p: float) -> float:
    """Stable lower-tail binomial probability used for exact CP inversion."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    log_p = math.log(p)
    log_q = math.log1p(-p)
    logs = [
        math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
        + i * log_p + (n - i) * log_q
        for i in range(k + 1)
    ]
    peak = max(logs)
    return min(1.0, math.exp(peak) * math.fsum(math.exp(value - peak) for value in logs))


def clopper_pearson_upper(hits: int, runs: int, *, confidence: float = 0.95) -> float:
    """One-sided exact Clopper-Pearson upper confidence limit."""
    if (not isinstance(hits, int) or isinstance(hits, bool)
            or not isinstance(runs, int) or isinstance(runs, bool)
            or runs < 1 or hits < 0 or hits > runs
            or not 0.0 < confidence < 1.0):
        raise ValueError("invalid binomial interval arguments")
    if hits == runs:
        return 1.0
    alpha = 1.0 - confidence
    if hits == 0:
        return 1.0 - alpha ** (1.0 / runs)
    low, high = hits / runs, 1.0
    for _ in range(60):
        mid = (low + high) / 2.0
        # CDF decreases as p increases; its alpha crossing is the CP upper end.
        if _binomial_cdf(hits, runs, mid) > alpha:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


def select_k_l_table(
    cells: Iterable[CalibrationCell], *, minimum_runs: int = 10_000,
    per_law_alpha: float = M6_PER_LAW_ALPHA,
) -> FrozenKTable:
    """Choose the smallest k whose upper CP bound passes every null condition."""
    grouped: dict[str, list[CalibrationCell]] = {}
    for cell in cells:
        grouped.setdefault(cell.law_id, []).append(cell)
    expected_ids = tuple(candidate.law_id for candidate in M6_CANDIDATES)
    if set(grouped) != set(expected_ids):
        raise ValueError("calibration must include each candidate ID")
    if minimum_runs < 1 or not 0.0 < per_law_alpha < 1.0:
        raise ValueError("invalid calibration selection limits")

    selected: dict[str, int | None] = {}
    digest_rows = []
    candidate_by_id = {candidate.law_id: candidate for candidate in M6_CANDIDATES}
    for law_id in expected_ids:
        conditions = sorted(grouped[law_id], key=lambda cell: cell.condition_id)
        if len({cell.condition_id for cell in conditions}) != len(conditions):
            raise ValueError(f"duplicate calibration condition for {law_id}")
        insufficient = any(sum(cell.detectable) < minimum_runs for cell in conditions)
        if insufficient:
            selected[law_id] = None
            digest_rows.extend(
                (law_id, cell.condition_id, len(cell.independent_counts),
                 sha256(json.dumps(
                     (cell.independent_counts, cell.violations, cell.detectable),
                     separators=(",", ":"),
                 ).encode("utf-8")).hexdigest())
                for cell in conditions
            )
            continue
        chosen = None
        detected_by_condition = tuple(
            (cell, tuple(
                (count, violation_count)
                for count, violation_count, detectable in zip(
                    cell.independent_counts, cell.violations, cell.detectable,
                ) if detectable
            ))
            for cell in conditions
        )
        candidate = candidate_by_id[law_id]
        if isinstance(candidate, (IdentityLaw, IdempotenceLaw,
                                  ProjectionLaw, ConstantLaw)):
            if any(count >= M6_MIN_CHECKS and violations == 0
                   for _cell, outcomes in detected_by_condition
                   for count, violations in outcomes):
                raise ValueError(
                    f"single-key law {law_id} had a zero-violation detectable null run"
                )
            selected[law_id] = M6_MIN_CHECKS
            digest_rows.extend(
                (law_id, cell.condition_id, len(cell.independent_counts),
                 sha256(json.dumps(
                     (cell.independent_counts, cell.violations, cell.detectable),
                     separators=(",", ":"),
                 ).encode("utf-8")).hexdigest())
                for cell in conditions
            )
            continue
        max_available = max(max(count for count, _ in outcomes)
                            for _, outcomes in detected_by_condition)
        if max_available < M6_MIN_CHECKS:
            selected[law_id] = None
            digest_rows.extend(
                (law_id, cell.condition_id, len(cell.independent_counts),
                 sha256(json.dumps(
                     (cell.independent_counts, cell.violations, cell.detectable),
                     separators=(",", ":"),
                 ).encode("utf-8")).hexdigest())
                for cell in conditions
            )
            continue
        possible_ks = {M6_MIN_CHECKS}
        possible_ks.update(
            count + 1 for _cell, outcomes in detected_by_condition
            for count, _violations in outcomes
            if M6_MIN_CHECKS <= count < max_available
        )
        condition_zero_counts = tuple(
            (cell, tuple(sorted(
                count for count, violation_count in outcomes
                if violation_count == 0
            )))
            for cell, outcomes in detected_by_condition
        )
        for k_l in sorted(possible_ks):
            passes = True
            for cell, accepted_counts in condition_zero_counts:
                false_accepts = len(accepted_counts) - bisect_left(accepted_counts, k_l)
                if clopper_pearson_upper(false_accepts, sum(cell.detectable)) > per_law_alpha:
                    passes = False
                    break
            if passes:
                chosen = k_l
                break
        selected[law_id] = chosen
        digest_rows.extend(
            (law_id, cell.condition_id, len(cell.independent_counts),
             sha256(json.dumps(
                 (cell.independent_counts, cell.violations, cell.detectable),
                 separators=(",", ":"),
             ).encode("utf-8")).hexdigest())
            for cell in conditions
        )
    calibration_digest = sha256(json.dumps(digest_rows, separators=(",", ":"))
                                 .encode("utf-8")).hexdigest()
    return FrozenKTable.from_mapping(selected, calibration_digest)


@dataclass(frozen=True, slots=True)
class CandidateLawRecord:
    """Per-candidate immutable terminal evidence record for M6."""

    version: int
    law_id: str
    status: str
    mode: str
    domain_size: int
    k_l: int | None
    threshold_digest: str
    fact_supports: tuple[tuple[int, int, int, int], ...]
    checks: tuple[LawCheck, ...]
    independent_fact_sets: tuple[tuple[tuple[int, int], ...], ...]
    violations: int
    conflicting_keys: tuple[tuple[int, int], ...]
    retractions: int = 0
    evidence_policy: EvidencePolicy = DEFAULT_EVIDENCE_POLICY

    @property
    def independent_count(self) -> int:
        return len(self.independent_fact_sets)

    def to_state(self) -> tuple:
        check_state = tuple((
            check.law_id, check.assignment,
            tuple((fact.key, fact.value) for fact in check.premises),
            check.conclusion, check.fact_keys, check.conclusion_sources,
            check.violation_predicate.value,
        ) for check in self.checks)
        return (
            M6_LAW_STATE_TAG, self.version, self.law_id, self.status, self.mode,
            self.domain_size, self.k_l, self.threshold_digest, self.fact_supports,
            check_state, self.independent_fact_sets, self.violations,
            self.conflicting_keys, self.retractions,
            self.evidence_policy.to_tuple(), self.evidence_policy.digest,
        )

    @classmethod
    def from_state(cls, state: tuple) -> "CandidateLawRecord | None":
        if not state:
            return None
        if not isinstance(state, tuple) or len(state) != 16 or state[0] != M6_LAW_STATE_TAG:
            raise ValueError("invalid M6 candidate law state")
        (_, version, law_id, status, mode, domain_size, k_l, threshold_digest,
         supports, raw_checks, independent_sets, violations, conflicts,
         retractions, policy_values, policy_digest) = state
        policy = EvidencePolicy.from_tuple(tuple(policy_values))
        if policy.digest != policy_digest:
            raise ValueError("M6 evidence-policy digest mismatch")
        checks = tuple(LawCheck(
            law_id=law, assignment=tuple(assignment),
            premises=tuple(ObservedFact(tuple(key), value) for key, value in premises),
            conclusion=tuple(conclusion), fact_keys=tuple(tuple(key) for key in keys),
            conclusion_sources=tuple(None if key is None else tuple(key)
                                     for key in sources),
            violation_predicate=ViolationPredicate(predicate),
        ) for law, assignment, premises, conclusion, keys, sources, predicate in raw_checks)
        return cls(version, law_id, status, mode, domain_size, k_l, threshold_digest,
                   tuple(tuple(row) for row in supports), checks,
                   tuple(tuple(tuple(key) for key in group) for group in independent_sets),
                   violations, tuple(tuple(key) for key in conflicts), retractions, policy)


def update_candidate_record(
    previous: CandidateLawRecord | None,
    incoming_supports: tuple[tuple[int, int, int, int], ...], *,
    candidate: Candidate, mode: str, domain_size: int,
    threshold_table: FrozenKTable,
    evidence_policy: EvidencePolicy = DEFAULT_EVIDENCE_POLICY,
) -> CandidateLawRecord:
    """Merge candidate evidence with zero-violation and terminal-state rules."""
    if mode not in ("clean", "noisy"):
        raise ValueError("mode must be 'clean' or 'noisy'")
    law_id = candidate.law_id
    k_l = threshold_table.get(law_id)
    if previous is not None:
        if previous.law_id != law_id:
            raise ValueError("a law record cannot be reused for a different candidate ID")
        if (previous.mode != mode or previous.domain_size != domain_size
                or previous.k_l != k_l or previous.threshold_digest != threshold_table.digest
                or previous.evidence_policy != evidence_policy):
            raise ValueError("candidate record configuration changed within a run")
    prior = () if previous is None else previous.fact_supports
    supports = merge_fact_supports(prior, incoming_supports, domain_size)
    facts = _resolved_facts(supports, mode, evidence_policy)
    checks = candidate.enumerate_checks(facts, domain_size)
    independent = independent_checks(checks)
    violations = sum(check.violates for check in checks)
    by_key: dict[tuple[int, int], set[int]] = {}
    for a, b, value, _count in supports:
        by_key.setdefault((a, b), set()).add(value)
    conflicts = tuple(key for key, values in sorted(by_key.items()) if len(values) > 1)

    if mode == "clean" and conflicts:
        proposed_status = INCONSISTENT
    elif violations:
        proposed_status = REJECTED
    elif k_l is not None and len(independent) >= max(M6_MIN_CHECKS, k_l):
        proposed_status = ACCEPTED
    else:
        proposed_status = PENDING

    retractions = 0 if previous is None else previous.retractions
    if previous is not None and previous.status in TERMINAL_STATUSES:
        status = previous.status
    elif previous is not None and previous.status == ACCEPTED and proposed_status != ACCEPTED:
        if proposed_status == INCONSISTENT:
            status = INCONSISTENT
        else:
            status = RETRACTED
            retractions += 1
    else:
        status = proposed_status

    record = CandidateLawRecord(
        0 if previous is None else previous.version, law_id, status, mode,
        domain_size, k_l, threshold_table.digest, supports, checks,
        tuple(tuple(check.fact_keys) for check in independent), violations,
        conflicts, retractions, evidence_policy,
    )
    if previous is not None and _record_content(record) == _record_content(previous):
        return previous
    return CandidateLawRecord(
        1 if previous is None else previous.version + 1,
        record.law_id, record.status, record.mode, record.domain_size, record.k_l,
        record.threshold_digest, record.fact_supports, record.checks,
        record.independent_fact_sets, record.violations, record.conflicting_keys,
        record.retractions, record.evidence_policy,
    )


def _record_content(record: CandidateLawRecord) -> tuple:
    return (
        record.law_id, record.status, record.mode, record.domain_size, record.k_l,
        record.threshold_digest, record.fact_supports, record.checks,
        record.independent_fact_sets, record.violations, record.conflicting_keys,
        record.retractions, record.evidence_policy,
    )
