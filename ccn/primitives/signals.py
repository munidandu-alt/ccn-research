"""Typed, integer-only signal vocabulary for the M3 primitives.

The codecs describe symbols, structural patterns, candidates, matches, and
stored facts. They contain no mathematical-world data or answer oracle.
"""
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256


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
    GATE_REQUEST = "gate_request"
    GATE_OPEN = "gate_open"
    GATE_CLOSED = "gate_closed"
    REGULATE_REQUEST = "regulate_request"
    REGULATED = "regulated"
    REGULATE_LEARNING = "regulate_learning"
    CHAIN_REQUEST = "chain_request"
    LAW_OBSERVATION = "law_observation"
    LAW_STATUS_REQUEST = "law_status_request"
    LAW_STATUS = "law_status"
    LAW_BACKED = "law_backed"
    LAW_COMPLETE_REQUEST = "law_complete_request"
    LAW_PROOF = "law_proof"
    HYPOTHESIS_ENUMERATE = "hypothesis_enumerate"
    CANDIDATE_PROPOSAL = "candidate_proposal"


def pair_key(a: int, b: int, n: int) -> int:
    """Encode an ordered pair using the explicitly supplied alphabet size."""
    for value, label in ((a, "a"), (b, "b")):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f"{label} must be a non-negative integer")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError("n must be a positive integer")
    if a >= n or b >= n:
        raise ValueError("pair component is outside the configured alphabet")
    return a * n + b


class LawGateStatus(int, Enum):
    UNAVAILABLE = 0
    ACCEPTED = 1
    REJECTED = 2
    RETRACTED = 3
    INCONSISTENT = 4


class SignalErrorCode(int, Enum):
    INVALID_ENTITY = 1
    MALFORMED_MATCH_REQUEST = 2
    MALFORMED_COMPOSE_REQUEST = 3
    MALFORMED_EVALUATION = 4
    MALFORMED_GATE_REQUEST = 5
    MALFORMED_REGULATION = 6
    MALFORMED_LAW_BACKED = 7
    MALFORMED_LAW_STATUS = 8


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
    premises: tuple[tuple[int, tuple[int, ...]], ...] = ()

    MAX_TERMS = 256
    MAX_BINDINGS = 256
    MAX_DEPTH = 1  # Flat substitution templates have no recursive children.

    def __post_init__(self) -> None:
        if not isinstance(self.terms, tuple) or not isinstance(self.bindings, tuple) or not isinstance(self.premises, tuple):
            raise ValueError("Composition terms, bindings and premises must be tuples")
        if (len(self.terms) > self.MAX_TERMS or len(self.bindings) > self.MAX_BINDINGS
                or len(self.premises) > self.MAX_BINDINGS):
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
        for premise in self.premises:
            if not isinstance(premise, tuple) or len(premise) != 2:
                raise ValueError("Each premise must be a (kind_code, values) pair")
            allowed_premises = {
                _EVIDENCE_KINDS[SignalKind.SYMBOL.value],
                _EVIDENCE_KINDS[SignalKind.MATCH.value],
                _EVIDENCE_KINDS[SignalKind.FACT.value],
                _EVIDENCE_KINDS[SignalKind.FACT_CONFLICT.value],
                _EVIDENCE_KINDS[SignalKind.COMPOSITION.value],
            }
            if premise[0] not in allowed_premises or not isinstance(premise[1], tuple):
                raise ValueError("Premise kind or values are invalid")
            for value in premise[1]:
                _require_nonnegative(value, "premise value")


_EVIDENCE_KINDS = {
    SignalKind.SYMBOL.value: 1,
    SignalKind.MATCH.value: 2,
    SignalKind.FACT.value: 3,
    SignalKind.FACT_CONFLICT.value: 4,
    SignalKind.COMPOSITION.value: 5,
    SignalKind.ERROR.value: 6,
    SignalKind.NOT_FOUND.value: 7,
    SignalKind.INCOMPLETE.value: 8,
    SignalKind.INCONSISTENT.value: 9,
    SignalKind.AMBIGUOUS.value: 10,
    SignalKind.LAW_PROOF.value: 11,
    SignalKind.UNKNOWN.value: 12,
}
_EVIDENCE_KINDS_BY_ID = {code: kind for kind, code in _EVIDENCE_KINDS.items()}
_SIGNAL_KIND_CODES = {kind.value: index + 1 for index, kind in enumerate(SignalKind)}
_SIGNAL_KINDS_BY_CODE = {code: kind for kind, code in _SIGNAL_KIND_CODES.items()}


def encode_gate_request(gate_id: int, allowed_kind: str) -> tuple[int, int]:
    _require_nonnegative(gate_id, "gate ID")
    if allowed_kind not in _SIGNAL_KIND_CODES or allowed_kind == SignalKind.GATE_REQUEST.value:
        raise ValueError("Unknown or invalid gate signal kind")
    return gate_id, _SIGNAL_KIND_CODES[allowed_kind]


def decode_gate_request(payload: tuple[int, ...]) -> tuple[int, str]:
    if not isinstance(payload, tuple) or len(payload) != 2:
        raise ValueError("Malformed gate request")
    gate_id, kind_code = payload
    _require_nonnegative(gate_id, "gate ID")
    _require_nonnegative(kind_code, "gate signal code")
    kind = _SIGNAL_KINDS_BY_CODE.get(kind_code)
    if kind is None or kind == SignalKind.GATE_REQUEST.value:
        raise ValueError("Unknown or invalid gate signal kind")
    return gate_id, kind


def _encode_text(value: str | None) -> tuple[int, ...]:
    encoded = b"" if value is None else value.encode("utf-8")
    return (len(encoded), *encoded)


def _decode_text(payload: tuple[int, ...], cursor: int) -> tuple[str | None, int]:
    if cursor >= len(payload):
        raise ValueError("Missing text length")
    size = payload[cursor]
    _require_nonnegative(size, "text length")
    cursor += 1
    if cursor + size > len(payload):
        raise ValueError("Incomplete text payload")
    raw = bytes(payload[cursor:cursor + size])
    cursor += size
    return (raw.decode("utf-8") if raw else None), cursor


def encode_evidence(records: tuple[tuple, ...]) -> tuple[int, ...]:
    """Encode records with immutable engine-stamped provenance metadata."""
    payload = [len(records)]
    for kind_code, values, source, source_type, source_tick, emission_index, lineage, lineage_types in records:
        payload.extend((kind_code, len(values), *values))
        payload.extend(_encode_text(source))
        payload.extend(_encode_text(source_type))
        payload.extend((source_tick or 0, 0 if emission_index is None else emission_index + 1))
        payload.append(len(lineage))
        for cell_id in lineage:
            payload.extend(_encode_text(cell_id))
        payload.append(len(lineage_types))
        for cell_type in lineage_types:
            payload.extend(_encode_text(cell_type))
    return tuple(payload)


def decode_evidence(payload: tuple[int, ...]) -> tuple[tuple, ...]:
    """Decode In records, including the engine-stamped lineage of each record."""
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
        cursor += 2 + value_count
        source, cursor = _decode_text(payload, cursor)
        source_type, cursor = _decode_text(payload, cursor)
        if cursor + 3 > len(payload):
            raise ValueError("Missing evidence provenance stamps")
        source_tick, emission_code = payload[cursor:cursor + 2]
        _require_nonnegative(source_tick, "evidence source tick")
        _require_nonnegative(emission_code, "evidence emission code")
        cursor += 2
        lineage_count = payload[cursor]
        _require_nonnegative(lineage_count, "evidence lineage count")
        cursor += 1
        lineage = []
        for _ in range(lineage_count):
            cell_id, cursor = _decode_text(payload, cursor)
            if cell_id is None:
                raise ValueError("Evidence lineage cell IDs cannot be empty")
            lineage.append(cell_id)
        if cursor >= len(payload):
            raise ValueError("Missing evidence type lineage")
        type_count = payload[cursor]
        _require_nonnegative(type_count, "evidence type lineage count")
        cursor += 1
        lineage_types = []
        for _ in range(type_count):
            cell_type, cursor = _decode_text(payload, cursor)
            if cell_type is None:
                raise ValueError("Evidence lineage types cannot be empty")
            lineage_types.append(cell_type)
        records.append((kind_code, values, source, source_type, source_tick or None,
                        None if emission_code == 0 else emission_code - 1,
                        tuple(lineage), tuple(lineage_types)))
    if cursor != len(payload):
        raise ValueError("Unexpected trailing evidence values")
    return tuple(records)


def encode_compose_request(request: ComposeRequest) -> tuple[int, ...]:
    terms = tuple(-term.index - 1 if isinstance(term, Variable) else term for term in request.terms)
    return (len(terms), *terms, len(request.bindings),
            *(value for pair in request.bindings for value in pair),
            len(request.premises), *(value for code, values in request.premises
                                     for value in (code, len(values), *values)))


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
    if cursor + binding_count * 2 >= len(payload):
        raise ValueError("Malformed composition bindings")
    bindings = tuple((payload[cursor + index * 2], payload[cursor + index * 2 + 1])
                     for index in range(binding_count))
    cursor += binding_count * 2
    premise_count = payload[cursor]
    _require_nonnegative(premise_count, "composition premise count")
    if premise_count > ComposeRequest.MAX_BINDINGS:
        raise ValueError("Composition premises exceed bound")
    cursor += 1
    premises = []
    for _ in range(premise_count):
        if cursor + 2 > len(payload):
            raise ValueError("Malformed composition premise header")
        kind_code, value_count = payload[cursor:cursor + 2]
        _require_nonnegative(kind_code, "premise kind")
        _require_nonnegative(value_count, "premise length")
        if kind_code not in _EVIDENCE_KINDS_BY_ID or cursor + 2 + value_count > len(payload):
            raise ValueError("Invalid or incomplete composition premise")
        values = payload[cursor + 2:cursor + 2 + value_count]
        for value in values:
            _require_nonnegative(value, "premise value")
        premises.append((kind_code, values))
        cursor += 2 + value_count
    if cursor != len(payload):
        raise ValueError("Unexpected trailing composition request values")
    return ComposeRequest(terms, bindings, tuple(premises))


def encode_composition_proof(
    values: tuple[int, ...], premises: tuple[tuple[int, tuple[int, ...]], ...],
) -> tuple[int, ...]:
    return (len(values), *values, len(premises),
            *(value for code, row in premises for value in (code, len(row), *row)))


def decode_composition_proof(payload: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[tuple[int, tuple[int, ...]], ...]]:
    if not isinstance(payload, tuple) or not payload:
        raise ValueError("Malformed composition proof")
    value_count = payload[0]
    _require_nonnegative(value_count, "composition proof value count")
    if value_count + 1 >= len(payload):
        raise ValueError("Missing composition proof premise count")
    values = payload[1:value_count + 1]
    for value in values:
        _require_nonnegative(value, "composition proof value")
    cursor = value_count + 1
    if cursor >= len(payload):
        raise ValueError("Missing composition proof premises")
    count = payload[cursor]
    _require_nonnegative(count, "composition proof premise count")
    cursor += 1
    premises = []
    for _ in range(count):
        if cursor + 2 > len(payload):
            raise ValueError("Malformed composition proof premise")
        kind_code, value_count = payload[cursor:cursor + 2]
        _require_nonnegative(kind_code, "composition proof kind")
        _require_nonnegative(value_count, "composition proof premise length")
        if kind_code not in _EVIDENCE_KINDS_BY_ID or cursor + 2 + value_count > len(payload):
            raise ValueError("Invalid composition proof premise")
        row = payload[cursor + 2:cursor + 2 + value_count]
        for value in row:
            _require_nonnegative(value, "composition proof premise value")
        premises.append((kind_code, row))
        cursor += 2 + value_count
    if cursor != len(payload):
        raise ValueError("Unexpected trailing composition proof values")
    return values, tuple(premises)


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


def encode_law_observation(left: int, right: int, value: int, support_count: int = 1) -> tuple[int, ...]:
    """Encode one observed operation fact and its training support count."""
    for item, label in ((left, "left operand"), (right, "right operand"), (value, "fact value")):
        _require_nonnegative(item, label)
    if not isinstance(support_count, int) or isinstance(support_count, bool) or support_count < 1:
        raise ValueError("Law-observation support count must be a positive integer")
    return left, right, value, support_count


def decode_law_observation(payload: tuple[int, ...]) -> tuple[int, int, int, int]:
    """Decode one fact-only M5 learning observation."""
    if not isinstance(payload, tuple) or len(payload) != 4:
        raise ValueError("Malformed law observation")
    left, right, value, support_count = payload
    for item, label in ((left, "left operand"), (right, "right operand"), (value, "fact value")):
        _require_nonnegative(item, label)
    if not isinstance(support_count, int) or isinstance(support_count, bool) or support_count < 1:
        raise ValueError("Law-observation support count must be a positive integer")
    return left, right, value, support_count


def encode_law_status(version: int, status: LawGateStatus | int) -> tuple[int, int]:
    _require_nonnegative(version, "law version")
    if isinstance(status, bool):
        raise ValueError("Invalid law-gate status")
    try:
        status_code = LawGateStatus(status)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid law-gate status") from exc
    return version, int(status_code)


def decode_law_status(payload: tuple[int, ...]) -> tuple[int, LawGateStatus]:
    if not isinstance(payload, tuple) or len(payload) != 2:
        raise ValueError("Malformed law-gate update")
    version, status_code = payload
    _require_nonnegative(version, "law version")
    _require_nonnegative(status_code, "law-gate status")
    try:
        return version, LawGateStatus(status_code)
    except ValueError as exc:
        raise ValueError("Unknown law-gate status") from exc


def encode_law_status_context(
    version: int, status: LawGateStatus | int, law_id: str,
    policy_digest: str, excluded_keys: tuple[tuple[int, int], ...],
) -> tuple[int, ...]:
    """Encode Ev's current law identity and noisy-evidence exclusions."""
    base = encode_law_status(version, status)
    if not isinstance(law_id, str) or not law_id:
        raise ValueError("law_id must be non-empty")
    if not isinstance(policy_digest, str) or len(policy_digest) != 64:
        raise ValueError("policy_digest must be a SHA-256 hex digest")
    try:
        digest_bytes = bytes.fromhex(policy_digest)
    except ValueError as exc:
        raise ValueError("policy_digest must be hexadecimal") from exc
    if not isinstance(excluded_keys, tuple):
        raise ValueError("excluded_keys must be a tuple")
    flat = []
    for key in excluded_keys:
        if not isinstance(key, tuple) or len(key) != 2:
            raise ValueError("Each excluded key must be a pair")
        for value in key:
            _require_nonnegative(value, "excluded-key component")
        flat.extend(key)
    return (*base, *_encode_text(law_id), len(digest_bytes), *digest_bytes,
            len(excluded_keys), *flat)


def decode_law_status_context(payload: tuple[int, ...]):
    if not isinstance(payload, tuple) or len(payload) < 2:
        raise ValueError("Malformed law status context")
    version, status = decode_law_status(payload[:2])
    cursor = 2
    law_id, cursor = _decode_text(payload, cursor)
    if not law_id or cursor >= len(payload):
        raise ValueError("Missing law identity or policy digest")
    digest_size = payload[cursor]
    _require_nonnegative(digest_size, "policy digest size")
    cursor += 1
    if digest_size != 32 or cursor + digest_size > len(payload):
        raise ValueError("Malformed policy digest")
    digest = bytes(payload[cursor:cursor + digest_size]).hex()
    cursor += digest_size
    if cursor >= len(payload):
        raise ValueError("Missing excluded-key count")
    count = payload[cursor]
    _require_nonnegative(count, "excluded-key count")
    cursor += 1
    if cursor + count * 2 != len(payload):
        raise ValueError("Malformed excluded keys")
    keys = tuple((payload[cursor + 2 * i], payload[cursor + 2 * i + 1])
                 for i in range(count))
    for key in keys:
        for value in key:
            _require_nonnegative(value, "excluded-key component")
    return version, status, law_id, digest, keys


def encode_law_completion_request(
    version: int, law_id: str, policy_digest: str,
    excluded_keys: tuple[tuple[int, int], ...], domain_size: int,
    a: int, b: int,
) -> tuple[int, ...]:
    context = encode_law_status_context(
        version, LawGateStatus.ACCEPTED, law_id, policy_digest, excluded_keys,
    )
    for value, label in ((domain_size, "domain size"), (a, "query left"), (b, "query right")):
        _require_nonnegative(value, label)
    if domain_size < 1 or a >= domain_size or b >= domain_size:
        raise ValueError("Invalid law-completion query")
    return (*context, domain_size, a, b)


def decode_law_completion_request(payload: tuple[int, ...]):
    if not isinstance(payload, tuple) or len(payload) < 5:
        raise ValueError("Malformed law-completion request")
    context_len = len(payload) - 3
    version, status, law_id, digest, excluded = decode_law_status_context(payload[:context_len])
    domain_size, a, b = payload[context_len:]
    for value, label in ((domain_size, "domain size"), (a, "query left"), (b, "query right")):
        _require_nonnegative(value, label)
    if (status is not LawGateStatus.ACCEPTED or domain_size < 1
            or a >= domain_size or b >= domain_size):
        raise ValueError("Invalid law-completion context")
    return version, law_id, digest, excluded, domain_size, a, b


def fact_identifier(key: int, value: int, source_id: str, source_type: str) -> tuple[int, ...]:
    """Stable logical ID for an engine-stamped observed FACT and its origin."""
    _require_nonnegative(key, "fact key")
    _require_nonnegative(value, "fact value")
    if not source_id or not source_type:
        raise ValueError("Fact identifiers require an engine-stamped source")
    raw = (f"{source_id}\0{source_type}\0{key}\0{value}").encode("utf-8")
    return tuple(sha256(raw).digest())


def encode_law_proof(
    law_id: str, version: int, policy_digest: str, value: int,
    premise_ids: tuple[tuple[int, ...], ...],
    search_trace: tuple[tuple[int, int, int], ...],
) -> tuple[int, ...]:
    if not isinstance(law_id, str) or not law_id:
        raise ValueError("law_id must be non-empty")
    _require_nonnegative(version, "law version")
    _require_nonnegative(value, "law-backed value")
    if not isinstance(policy_digest, str) or len(policy_digest) != 64:
        raise ValueError("policy_digest must be a SHA-256 hex digest")
    digest = bytes.fromhex(policy_digest)
    payload = [1, *_encode_text(law_id), version, len(digest), *digest, value,
               len(premise_ids)]
    for identifier in premise_ids:
        if not isinstance(identifier, tuple) or len(identifier) != 32:
            raise ValueError("Each premise ID must be a 32-byte digest")
        payload.extend(identifier)
    payload.append(len(search_trace))
    for candidate, operations, satisfiable in search_trace:
        for item, label in ((candidate, "candidate value"), (operations, "search operations"),
                            (satisfiable, "satisfiable flag")):
            _require_nonnegative(item, label)
        if satisfiable not in (0, 1):
            raise ValueError("satisfiable flag must be 0 or 1")
        payload.extend((candidate, operations, satisfiable))
    return tuple(payload)


def decode_law_proof(payload: tuple[int, ...]):
    if not isinstance(payload, tuple) or not payload or payload[0] != 1:
        raise ValueError("Malformed law proof")
    law_id, cursor = _decode_text(payload, 1)
    if not law_id or cursor + 2 > len(payload):
        raise ValueError("Missing law proof identity")
    version, digest_size = payload[cursor:cursor + 2]
    _require_nonnegative(version, "law version")
    _require_nonnegative(digest_size, "policy digest size")
    cursor += 2
    if digest_size != 32 or cursor + digest_size + 2 > len(payload):
        raise ValueError("Malformed law proof digest")
    digest = bytes(payload[cursor:cursor + digest_size]).hex()
    cursor += digest_size
    value, premise_count = payload[cursor:cursor + 2]
    _require_nonnegative(value, "law-backed value")
    _require_nonnegative(premise_count, "premise ID count")
    cursor += 2
    if cursor + premise_count * 32 + 1 > len(payload):
        raise ValueError("Truncated premise IDs")
    identifiers = tuple(tuple(payload[cursor + i * 32:cursor + (i + 1) * 32])
                        for i in range(premise_count))
    cursor += premise_count * 32
    trace_count = payload[cursor]
    _require_nonnegative(trace_count, "search trace count")
    cursor += 1
    if cursor + trace_count * 3 != len(payload):
        raise ValueError("Malformed search trace")
    trace = tuple(tuple(payload[cursor + i * 3:cursor + (i + 1) * 3])
                  for i in range(trace_count))
    for candidate, operations, satisfiable in trace:
        if satisfiable not in (0, 1):
            raise ValueError("Malformed search trace outcome")
        _require_nonnegative(candidate, "candidate value")
        _require_nonnegative(operations, "search operations")
    return law_id, version, digest, value, identifiers, trace


_LAW_BACKABLE_KINDS = frozenset({
    SignalKind.COMPOSE_REQUEST.value,
    SignalKind.COMPOSITION.value,
    SignalKind.FACT_QUERY.value,
    SignalKind.LAW_COMPLETE_REQUEST.value,
})


def encode_law_backed(
    version: int, kind: str, payload: tuple[int, ...] = (),
) -> tuple[int, ...]:
    _require_nonnegative(version, "law version")
    if kind not in _LAW_BACKABLE_KINDS:
        raise ValueError("Signal kind is not a law-backed work item")
    if not isinstance(payload, tuple):
        raise ValueError("Law-backed payload must be a tuple")
    for item in payload:
        _require_nonnegative(item, "law-backed payload item")
    return version, _SIGNAL_KIND_CODES[kind], *payload


def decode_law_backed(payload: tuple[int, ...]) -> tuple[int, str, tuple[int, ...]]:
    if not isinstance(payload, tuple) or len(payload) < 2:
        raise ValueError("Malformed law-backed work item")
    version, kind_code, *inner_payload = payload
    _require_nonnegative(version, "law version")
    _require_nonnegative(kind_code, "law-backed signal code")
    kind = _SIGNAL_KINDS_BY_CODE.get(kind_code)
    if kind not in _LAW_BACKABLE_KINDS:
        raise ValueError("Invalid law-backed signal kind")
    for item in inner_payload:
        _require_nonnegative(item, "law-backed payload item")
    return version, kind, tuple(inner_payload)
