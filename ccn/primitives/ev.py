"""Evaluate supplied candidate evidence with explicit abstention outcomes."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    LawGateStatus, SignalErrorCode, SignalKind, _EVIDENCE_KINDS,
    decode_composition_proof, decode_evidence, decode_law_observation,
    decode_law_proof, encode_law_status_context, fact_identifier,
)
from .law import (
    ASSOCIATIVITY_CANDIDATE, DEFAULT_EVIDENCE_POLICY, Candidate, EvidencePolicy,
    LawRecord, record_incomplete_feedback, update_law_record,
)

CP_CELL_TYPE = "ccn.primitives.cp.Cp"
GT_CELL_TYPE = "ccn.primitives.gt.Gt"
IN_CELL_TYPE = "ccn.primitives.integrate.In"

@dataclass(frozen=True, slots=True)
class Ev:
    """Return a unique Cp proof, or optionally a stamped direct fact.

    ``accept_direct_facts`` is an explicit mode for tasks whose contract is
    exact key/value retrieval. The default remains proof-only: a plain FACT
    cannot answer unless this option is enabled.
    """

    output_kinds = frozenset({
        SignalKind.ANSWER.value, SignalKind.UNKNOWN.value, SignalKind.AMBIGUOUS.value,
        SignalKind.INCONSISTENT.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
        SignalKind.LAW_STATUS.value,
    })

    cell_id: str
    output_target: str | None = None
    accept_direct_facts: bool = False
    law_mode: str | None = None
    law_domain_size: int = 8
    law_status_targets: tuple[str, ...] = ()
    candidate: Candidate = ASSOCIATIVITY_CANDIDATE
    policy: EvidencePolicy = DEFAULT_EVIDENCE_POLICY
    trusted_provenance_types: tuple[str, ...] = (CP_CELL_TYPE, GT_CELL_TYPE)
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")
        if not isinstance(self.accept_direct_facts, bool):
            raise ValueError("accept_direct_facts must be a bool")
        if self.law_mode not in (None, "clean", "noisy"):
            raise ValueError("law_mode must be None, 'clean', or 'noisy'")
        if (not isinstance(self.law_domain_size, int) or isinstance(self.law_domain_size, bool)
                or self.law_domain_size < 1):
            raise ValueError("law_domain_size must be a positive integer")
        if (not isinstance(self.law_status_targets, tuple)
                or any(not isinstance(target, str) or not target
                       for target in self.law_status_targets)):
            raise ValueError("law_status_targets must be a tuple of non-empty cell IDs")
        if not isinstance(self.policy, EvidencePolicy):
            raise ValueError("policy must be an EvidencePolicy")
        if (not callable(getattr(self.candidate, "enumerate_checks", None))
                or not callable(getattr(self.candidate, "premise_determined", None))
                or not isinstance(getattr(self.candidate, "law_id", None), str)
                or not self.candidate.law_id):
            raise ValueError("candidate must implement the Candidate interface")
        if (not isinstance(self.trusted_provenance_types, tuple)
                or not self.trusted_provenance_types
                or any(not isinstance(value, str) or not value
                       for value in self.trusted_provenance_types)
                or len(set(self.trusted_provenance_types)) != len(self.trusted_provenance_types)):
            raise ValueError("trusted_provenance_types must be unique non-empty type names")

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(packet.episode_incomplete or packet.kind == SignalKind.INCOMPLETE.value
               for packet in packets):
            return CellResult(
                (Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),),
                max(1, len(packets)), transient_state,
            )
        requests = [packet for packet in packets if packet.kind == SignalKind.EVALUATE.value]
        status_requests = [packet for packet in packets
                           if packet.kind == SignalKind.LAW_STATUS_REQUEST.value]
        def valid_evaluation(packet):
            payload = packet.payload
            return (not payload or (len(payload) == 2 and payload[0] == 0)
                    or (len(payload) == 3 and payload[0] == 1))

        invalid_requests = sum(not valid_evaluation(packet) for packet in requests)
        query_mode = requests[-1].payload[0] if requests and requests[-1].payload else None
        query_key = requests[-1].payload[1] if query_mode in (0, 1) else None
        prior_records, prior_error, prior_inconsistent = self._unpack_state(transient_state)
        evidence_records = set(prior_records)
        has_error = prior_error
        has_inconsistent = prior_inconsistent
        invalid_records = 0
        for packet in packets:
            if packet.kind == SignalKind.EVIDENCE.value:
                if not self._has_engine_provenance(packet, IN_CELL_TYPE):
                    invalid_records += 1
                    has_error = True
                    continue
                try:
                    evidence_records.update(decode_evidence(packet.payload))
                except (TypeError, ValueError, IndexError):
                    invalid_records += 1
                    has_error = True
                continue
            if packet.kind == SignalKind.COMPOSITION.value:
                evidence_records.add((
                    _EVIDENCE_KINDS[SignalKind.COMPOSITION.value], packet.payload,
                    packet.source, packet.source_type, packet.source_tick,
                    packet.emission_index, packet.provenance, packet.provenance_types,
                ))
            elif packet.kind in _EVIDENCE_KINDS:
                evidence_records.add((
                    _EVIDENCE_KINDS[packet.kind], packet.payload,
                    packet.source, packet.source_type, packet.source_tick,
                    packet.emission_index, packet.provenance, packet.provenance_types,
                ))
                if packet.kind in (SignalKind.ERROR.value, SignalKind.NOT_FOUND.value):
                    has_error = True
            elif packet.kind in (SignalKind.INCONSISTENT.value, SignalKind.FACT_CONFLICT.value):
                has_inconsistent = True
        ordered_records = tuple(sorted(evidence_records, key=repr))
        has_ambiguous = any(
            kind_code == _EVIDENCE_KINDS[SignalKind.AMBIGUOUS.value]
            for kind_code, *_ in ordered_records
        )
        record_cost = sum(1 + len(values) + len(lineage) + len(lineage_types)
                          + sum(len(text.encode("utf-8")) for text in (source, source_type) if text)
                          + sum(len(text.encode("utf-8")) for text in (*lineage, *lineage_types))
                          for _, values, source, source_type, _, _, lineage, lineage_types in ordered_records)
        required = max(
            1, len(packets) + record_cost + invalid_requests + invalid_records
            + len(status_requests) * max(1, len(self.law_status_targets)),
        )
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        outputs = []
        fact_values: dict[int, set[int]] = {}
        has_error = has_error or any(
            kind_code in (_EVIDENCE_KINDS[SignalKind.ERROR.value],
                          _EVIDENCE_KINDS[SignalKind.NOT_FOUND.value])
            for kind_code, *_ in ordered_records
        )
        has_explicit_error = invalid_records > 0 or any(
            kind_code == _EVIDENCE_KINDS[SignalKind.ERROR.value]
            for kind_code, *_ in ordered_records
        )
        for record in ordered_records:
            kind_code, values = record[:2]
            if kind_code == _EVIDENCE_KINDS[SignalKind.FACT.value] and len(values) == 2:
                fact_values.setdefault(values[0], set()).add(values[1])
            elif kind_code == _EVIDENCE_KINDS[SignalKind.FACT_CONFLICT.value]:
                has_inconsistent = True
            elif kind_code == _EVIDENCE_KINDS[SignalKind.INCONSISTENT.value]:
                has_inconsistent = True
        if any(len(values) > 1 for values in fact_values.values()):
            has_inconsistent = True

        if requests:
            if invalid_requests:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                                      (SignalErrorCode.MALFORMED_EVALUATION.value,)))
                outputs.append(Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value))
            elif has_inconsistent:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.INCONSISTENT.value))
            elif has_explicit_error:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.ERROR.value))
            elif has_error or invalid_records:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value))
            elif has_ambiguous:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.AMBIGUOUS.value))
            else:
                law_record = LawRecord.from_state(persistent_state)
                candidates, untrusted = self._candidates(
                    ordered_records, law_record, operation_budget,
                )
                if (self.accept_direct_facts and query_mode == 0
                        and query_key is not None):
                    candidates.update(self._direct_fact_candidates(ordered_records, query_key))
                if untrusted:
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value))
                elif not candidates:
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value))
                elif len(candidates) == 1:
                    answer = next(iter(candidates))
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.ANSWER.value,
                                          (len(answer), *answer)))
                else:
                    rows = tuple(sorted(candidates))
                    payload = (len(rows), *(value for row in rows for value in (len(row), *row)))
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.AMBIGUOUS.value,
                                          payload))
        if status_requests and self.law_status_targets:
            law_record = LawRecord.from_state(persistent_state)
            version = 0 if law_record is None else law_record.version
            status = LawGateStatus.UNAVAILABLE
            if law_record is not None:
                status = {
                    "ACCEPTED": LawGateStatus.ACCEPTED,
                    "REJECTED": LawGateStatus.REJECTED,
                    "RETRACTED": LawGateStatus.RETRACTED,
                    "INCONSISTENT": LawGateStatus.INCONSISTENT,
                }.get(law_record.status, LawGateStatus.UNAVAILABLE)
            if any(packet.episode_incomplete for packet in status_requests):
                status = LawGateStatus.UNAVAILABLE
            law_id = "" if law_record is None else law_record.law_id
            policy_digest = (self.policy.digest if law_record is None
                             else law_record.policy_digest)
            excluded = () if law_record is None else tuple(sorted({
                key for check in law_record.checks if check.violates
                for key in check.keys
            }))
            payload = encode_law_status_context(
                version, status, law_id or "UNAVAILABLE", policy_digest, excluded,
            )
            outputs.extend(
                Packet(self.cell_id, target, SignalKind.LAW_STATUS.value, payload)
                for target in self.law_status_targets
            )
        operations = max(required, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        new_state = (ordered_records, has_error, has_inconsistent)
        return CellResult(tuple(outputs), operations, new_state)

    @staticmethod
    def _direct_fact_candidates(records, query_key):
        """Accept exact-key FACTs only with valid engine stamps."""
        candidates = set()
        for record in records:
            kind_code, values, source, source_type, source_tick, emission_index, lineage, lineage_types = record
            if (kind_code != _EVIDENCE_KINDS[SignalKind.FACT.value]
                    or len(values) != 2 or values[0] != query_key
                    or source is None or source_tick is None or emission_index is None
                    or not lineage or lineage[-1] != source
                    or source_type not in lineage_types):
                continue
            candidates.add((values[1],))
        return candidates

    @staticmethod
    def _unpack_state(state):
        if not state:
            return (), False, False
        return state

    def _candidates(self, records, law_record=None, operation_budget=0):
        evidence = {
            (kind_code, values)
            for kind_code, values, *_ in records
            if kind_code != _EVIDENCE_KINDS[SignalKind.COMPOSITION.value]
        }
        candidates = set()
        untrusted = False
        fact_ids = set()
        fact_keys = {}
        fact_values = {}
        fact_domain_size = (self.law_domain_size if law_record is None
                            else law_record.domain_size)
        for kind_code, values, source, source_type, source_tick, emission_index, lineage, lineage_types in records:
            if (kind_code != _EVIDENCE_KINDS[SignalKind.FACT.value]
                    or len(values) != 2):
                continue
            if (source is None or source_type is None or source_tick is None
                    or emission_index is None or not lineage
                    or len(lineage) != len(lineage_types)
                    or lineage[-1] != source or lineage_types[-1] != source_type):
                continue
            try:
                identifier = fact_identifier(values[0], values[1],
                                             lineage[0], lineage_types[0])
            except (TypeError, ValueError):
                continue
            fact_ids.add(identifier)
            fact_keys[identifier] = (
                values[0] // fact_domain_size, values[0] % fact_domain_size,
            )
            fact_values[identifier] = (
                values[0] // fact_domain_size, values[0] % fact_domain_size,
                values[1],
            )
        for record in records:
            kind_code, payload, source, source_type, source_tick, emission_index, lineage, lineage_types = record
            if kind_code == _EVIDENCE_KINDS[SignalKind.LAW_PROOF.value]:
                try:
                    law_id, version, policy_digest, value, premise_ids, trace = decode_law_proof(payload)
                except (TypeError, ValueError, IndexError):
                    untrusted = True
                    continue
                valid_proof_origin = self._is_trusted_cp_lineage(source_type, lineage_types) and (
                    source is not None and source_tick is not None
                    and emission_index is not None and bool(lineage)
                    and lineage[-1] == source and lineage_types[-1] == source_type
                )
                excluded = set()
                if law_record is not None:
                    excluded = {
                        key for check in law_record.checks if check.violates
                        for key in check.keys
                    }
                expected_fact_ids = {
                    identifier for identifier in fact_ids
                    if fact_keys.get(identifier) not in excluded
                }
                if law_record is not None and law_record.mode == "noisy":
                    resolved = set(law_record.resolved_facts)
                    expected_fact_ids = {
                        identifier for identifier in expected_fact_ids
                        if fact_values.get(identifier) in resolved
                    }
                trace_values = tuple(item[0] for item in trace)
                supported = tuple(item[0] for item in trace if item[2] == 1)
                valid_proof = (
                    law_record is not None and law_record.status == "ACCEPTED"
                    and law_id == law_record.law_id
                    and version == law_record.version
                    and policy_digest == law_record.policy_digest
                    and valid_proof_origin
                    and bool(premise_ids)
                    and len(set(premise_ids)) == len(premise_ids)
                    and set(premise_ids) == expected_fact_ids
                    and all(fact_keys.get(identifier) not in excluded
                            for identifier in premise_ids)
                    and trace_values == tuple(range(law_record.domain_size))
                    and supported == (value,)
                    and sum(item[1] for item in trace) <= operation_budget
                )
                if valid_proof:
                    candidates.add((value,))
                else:
                    untrusted = True
                continue
            if kind_code != _EVIDENCE_KINDS[SignalKind.COMPOSITION.value]:
                continue
            try:
                values, premises = decode_composition_proof(payload)
            except (TypeError, ValueError, IndexError):
                untrusted = True
                continue
            valid_origin = self._is_trusted_cp_lineage(source_type, lineage_types) and (
                source is not None
                and source_tick is not None
                and emission_index is not None
                and bool(lineage)
                and lineage[-1] == source
            )
            if not valid_origin or not premises or any(premise not in evidence for premise in premises):
                untrusted = True
                continue
            candidates.add(values)
        return candidates, untrusted

    def _is_trusted_cp_lineage(self, source_type, lineage_types) -> bool:
        """Trust Cp proofs only through configured relay cell types."""
        cp_positions = [index for index, value in enumerate(lineage_types)
                        if value == CP_CELL_TYPE]
        return (
            source_type in self.trusted_provenance_types
            and bool(cp_positions)
            and all(value in self.trusted_provenance_types
                    for value in lineage_types[cp_positions[-1]:])
        )

    @staticmethod
    def _has_engine_provenance(packet: Packet, expected_type: str | None = None) -> bool:
        """Require the engine's tick/emission stamps and source lineage marker."""
        return (
            packet.source is not None
            and packet.source_tick is not None
            and packet.emission_index is not None
            and packet.source_type is not None
            and (expected_type is None or packet.source_type == expected_type)
            and bool(packet.provenance)
            and packet.provenance[-1] == packet.source
            and packet.source_type in packet.provenance_types
        )

    def get_law_record(self, persistent_state) -> LawRecord | None:
        """Read the immutable law record held in engine-owned persistent state."""
        return LawRecord.from_state(persistent_state)

    def learn(self, feedback, persistent_state, operation_budget):
        """Update the associativity record only from post-episode observations."""
        if self.law_mode is None or not feedback:
            return CellResult((), max(1, len(feedback)), persistent_state)
        previous = LawRecord.from_state(persistent_state)
        if any(packet.episode_incomplete for packet in feedback):
            dropped = sum(
                packet.kind == SignalKind.LAW_OBSERVATION.value for packet in feedback
            )
            if not dropped:
                return CellResult((), max(1, len(feedback)), persistent_state)
            record = record_incomplete_feedback(
                previous, dropped, mode=self.law_mode,
                domain_size=self.law_domain_size,
                candidate=self.candidate, policy=self.policy,
            )
            return CellResult((), max(1, len(feedback)), record.to_state())
        incoming = []
        for packet in feedback:
            if packet.kind != SignalKind.LAW_OBSERVATION.value:
                continue
            try:
                left, right, value, support_count = decode_law_observation(packet.payload)
            except (TypeError, ValueError, IndexError):
                continue
            if max(left, right, value) >= self.law_domain_size:
                continue
            incoming.append((left, right, value, support_count))
        if not incoming:
            return CellResult((), max(1, len(feedback)), persistent_state)

        record = update_law_record(
            previous, tuple(incoming), mode=self.law_mode,
            domain_size=self.law_domain_size,
            candidate=self.candidate, policy=self.policy,
        )
        # Charge fact aggregation and the full bounded triple scan as well as
        # the checks/provenance records materialized in this learning update.
        required = max(
            1, len(feedback) + len(record.fact_supports) + self.law_domain_size ** 3
            + len(record.checks),
        )
        if required > operation_budget:
            return CellResult(
                (), max(1, len(feedback)), persistent_state,
                budget_exhausted=True, required_operations=required,
            )
        return CellResult((), required, record.to_state())
