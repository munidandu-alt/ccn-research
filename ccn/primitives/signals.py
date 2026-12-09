"""Typed, integer-only signal vocabulary for the M3 primitives.

The codecs describe symbols, structural patterns, candidates, matches, and
stored facts. They contain no mathematical-world data or answer oracle.
"""
from dataclasses import dataclass
from enum import Enum


class SignalKind(str, Enum):
    RAW_ENTITY = "raw_entity"
    SYMBOL = "symbol"
    MATCH_REQUEST = "match_request"
    MATCH = "match"
    FACT = "fact"
    FACT_QUERY = "fact_query"
    FACT_PROMOTION = "fact_promotion"
    FACT_CONFLICT = "fact_conflict"
    STORE_FULL = "store_full"
    NOT_FOUND = "not_found"
    INCOMPLETE = "incomplete"
    ERROR = "error"
    EVIDENCE = "evidence"
    COMPOSE_REQUEST = "compose_request"
    COMPOSITION = "composition"
    EVALUATE = "evaluate"
    ANSWER = "answer"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"
    UNKNOWN = "unknown"


class SignalErrorCode(int, Enum):
    INVALID_ENTITY = 1
    MALFORMED_MATCH_REQUEST = 2
    MALFORMED_COMPOSE_REQUEST = 3
    MALFORMED_EVALUATION = 4


@dataclass(frozen=True, slots=True)
class Variable:
    index: int

    def __post_init__(self) -> None:
        _require_nonnegative(self.index, "variable index")


PatternTerm = int | Variable


def _require_nonnegative(value: int, label: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class Pattern:
    pattern_id: int
    terms: tuple[PatternTerm, ...]

    def __post_init__(self) -> None:
        _require_nonnegative(self.pattern_id, "pattern ID")
        if not isinstance(self.terms, tuple):
            raise ValueError("Pattern terms must be a tuple")
        for term in self.terms:
            if isinstance(term, Variable):
                continue
            _require_nonnegative(term, "pattern literal")


@dataclass(frozen=True, slots=True)
class Candidate:
    candidate_id: int
    values: tuple[int, ...]

    def __post_init__(self) -> None:
        _require_nonnegative(self.candidate_id, "candidate ID")
        if not isinstance(self.values, tuple):
            raise ValueError("Candidate values must be a tuple")
        for value in self.values:
            _require_nonnegative(value, "candidate value")


@dataclass(frozen=True, slots=True)
class MatchRequest:
    pattern: Pattern
    candidates: tuple[Candidate, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.pattern, Pattern):
            raise ValueError("MatchRequest pattern must be a Pattern")
        if not isinstance(self.candidates, tuple) or any(
            not isinstance(candidate, Candidate) for candidate in self.candidates
        ):
            raise ValueError("Match candidates must be a tuple of Candidate values")


@dataclass(frozen=True, slots=True)
class ComposeRequest:
    """A supplied output grammar and explicit variable bindings."""

    terms: tuple[PatternTerm, ...]
    bindings: tuple[tuple[int, int], ...]

    MAX_TERMS = 256
    MAX_BINDINGS = 256
    MAX_DEPTH = 1  # Flat substitution templates have no recursive children.

    def __post_init__(self) -> None:
        if not isinstance(self.terms, tuple) or not isinstance(self.bindings, tuple):
            raise ValueError("Composition terms and bindings must be tuples")
        if len(self.terms) > self.MAX_TERMS or len(self.bindings) > self.MAX_BINDINGS:
            raise ValueError("Composition request exceeds its bounded grammar limits")
        for term in self.terms:
            if isinstance(term, Variable):
                continue
            _require_nonnegative(term, "composition literal")
        for binding in self.bindings:
            if not isinstance(binding, tuple) or len(binding) != 2:
                raise ValueError("Each composition binding must be an (index, value) pair")
            _require_nonnegative(binding[0], "binding index")
            _require_nonnegative(binding[1], "binding value")
        if len({index for index, _ in self.bindings}) != len(self.bindings):
            raise ValueError("Composition binding indices must be unique")


_EVIDENCE_KINDS = {
    SignalKind.SYMBOL.value: 1,
    SignalKind.MATCH.value: 2,
    SignalKind.FACT.value: 3,
    SignalKind.FACT_CONFLICT.value: 4,
    SignalKind.COMPOSITION.value: 5,
}
_EVIDENCE_KINDS_BY_ID = {code: kind for kind, code in _EVIDENCE_KINDS.items()}


def decode_evidence(payload: tuple[int, ...]) -> tuple[tuple[int, tuple[int, ...]], ...]:
    """Decode an In bundle into ``(kind_code, values)`` evidence records."""
    if not isinstance(payload, tuple) or not payload:
        raise ValueError("Malformed evidence bundle")
    count = payload[0]
    _require_nonnegative(count, "evidence record count")
    cursor = 1
    records = []
    for _ in range(count):
        if cursor + 2 > len(payload):
            raise ValueError("Malformed evidence record header")
        kind_code, value_count = payload[cursor:cursor + 2]
        _require_nonnegative(kind_code, "evidence kind")
        _require_nonnegative(value_count, "evidence value count")
        if kind_code not in _EVIDENCE_KINDS_BY_ID or cursor + 2 + value_count > len(payload):
            raise ValueError("Unknown evidence kind or incomplete evidence record")
        values = payload[cursor + 2:cursor + 2 + value_count]
        for value in values:
            _require_nonnegative(value, "evidence value")
        records.append((kind_code, values))
        cursor += 2 + value_count
    if cursor != len(payload):
        raise ValueError("Unexpected trailing evidence values")
    return tuple(records)


def encode_compose_request(request: ComposeRequest) -> tuple[int, ...]:
    terms = tuple(-term.index - 1 if isinstance(term, Variable) else term for term in request.terms)
    return (len(terms), *terms, len(request.bindings), *(value for pair in request.bindings for value in pair))


def decode_compose_request(payload: tuple[int, ...]) -> ComposeRequest:
    if not isinstance(payload, tuple) or not payload:
        raise ValueError("Malformed composition request")
    term_count = payload[0]
    _require_nonnegative(term_count, "composition term count")
    if term_count > ComposeRequest.MAX_TERMS:
        raise ValueError("Composition grammar exceeds maximum depth/term bound")
    cursor = 1
    if cursor + term_count >= len(payload):
        raise ValueError("Malformed composition terms")
    terms = tuple(Variable(-value - 1) if value < 0 else value
                  for value in payload[cursor:cursor + term_count])
    cursor += term_count
    binding_count = payload[cursor]
    _require_nonnegative(binding_count, "composition binding count")
    if binding_count > ComposeRequest.MAX_BINDINGS:
        raise ValueError("Composition substitution exceeds binding bound")
    cursor += 1
    if cursor + binding_count * 2 != len(payload):
        raise ValueError("Malformed composition bindings")
    bindings = tuple((payload[cursor + index * 2], payload[cursor + index * 2 + 1])
                     for index in range(binding_count))
    return ComposeRequest(terms, bindings)


def encode_values(values: tuple[int, ...]) -> tuple[int, ...]:
    for value in values:
        _require_nonnegative(value, "value")
    return (len(values), *values)


def decode_values(payload: tuple[int, ...]) -> tuple[int, ...]:
    if not isinstance(payload, tuple) or not payload:
        raise ValueError("Malformed values payload")
    count = payload[0]
    _require_nonnegative(count, "value count")
    if len(payload) != count + 1:
        raise ValueError("Malformed values payload")
    values = payload[1:]
    for value in values:
        _require_nonnegative(value, "value")
    return values


def encode_match_request(request: MatchRequest) -> tuple[int, ...]:
    """Encode one complete match batch in an immutable integer payload.

    Non-negative terms are literals. A variable ``v`` is encoded as ``-v-1``.
    Each candidate is encoded as candidate ID, arity, then values.
    """
    terms = tuple(
        -term.index - 1 if isinstance(term, Variable) else term
        for term in request.pattern.terms
    )
    values = [request.pattern.pattern_id, len(terms), *terms, len(request.candidates)]
    for candidate in request.candidates:
        values.extend((candidate.candidate_id, len(candidate.values), *candidate.values))
    return tuple(values)


def decode_match_request(payload: tuple[int, ...]) -> MatchRequest:
    if not isinstance(payload, tuple) or len(payload) < 3:
        raise ValueError("Malformed match request")
    pattern_id, term_count = payload[0], payload[1]
    _require_nonnegative(pattern_id, "pattern ID")
    _require_nonnegative(term_count, "pattern arity")
    cursor = 2
    if cursor + term_count >= len(payload):
        raise ValueError("Malformed match request terms")
    raw_terms = payload[cursor:cursor + term_count]
    cursor += term_count
    terms: list[PatternTerm] = []
    for term in raw_terms:
        if term < 0:
            terms.append(Variable(-term - 1))
        else:
            terms.append(term)
    candidate_count = payload[cursor]
    _require_nonnegative(candidate_count, "candidate count")
    cursor += 1
    candidates = []
    for _ in range(candidate_count):
        if cursor + 2 > len(payload):
            raise ValueError("Malformed candidate header")
        candidate_id, arity = payload[cursor], payload[cursor + 1]
        _require_nonnegative(candidate_id, "candidate ID")
        _require_nonnegative(arity, "candidate arity")
        cursor += 2
        if cursor + arity > len(payload):
            raise ValueError("Malformed candidate values")
        candidates.append(Candidate(candidate_id, payload[cursor:cursor + arity]))
        cursor += arity
    if cursor != len(payload):
        raise ValueError("Unexpected trailing match request values")
    return MatchRequest(Pattern(pattern_id, tuple(terms)), tuple(candidates))


def encode_match(candidate_id: int, bindings: tuple[tuple[int, int], ...]) -> tuple[int, ...]:
    _require_nonnegative(candidate_id, "candidate ID")
    values = [candidate_id, len(bindings)]
    for variable_id, value in bindings:
        _require_nonnegative(variable_id, "variable ID")
        _require_nonnegative(value, "binding value")
        values.extend((variable_id, value))
    return tuple(values)


def decode_match(payload: tuple[int, ...]) -> tuple[int, tuple[tuple[int, int], ...]]:
    if not isinstance(payload, tuple) or len(payload) < 2:
        raise ValueError("Malformed match payload")
    candidate_id, count = payload[:2]
    _require_nonnegative(candidate_id, "candidate ID")
    _require_nonnegative(count, "binding count")
    if len(payload) != 2 + count * 2:
        raise ValueError("Malformed match bindings")
    bindings = tuple((payload[2 + i * 2], payload[3 + i * 2]) for i in range(count))
    for variable_id, value in bindings:
        _require_nonnegative(variable_id, "variable ID")
        _require_nonnegative(value, "binding value")
    return candidate_id, bindings


def decode_fact(payload: tuple[int, ...]) -> tuple[int, int]:
    if not isinstance(payload, tuple) or len(payload) != 2:
        raise ValueError("Fact payload must contain a key and value")
    key, value = payload
    _require_nonnegative(key, "fact key")
    _require_nonnegative(value, "fact value")
    return key, value
