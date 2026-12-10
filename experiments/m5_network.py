"""M5 hypothesis-tissue wiring around the tested M4 CCN-µ network."""
from __future__ import annotations

from time import perf_counter

from ccn.engine import RunStatus
from ccn.primitives.law import LawRecord
from ccn.primitives.signals import (
    LawGateStatus, SignalKind, encode_law_backed, pair_key,
)
from ccn.types import PairPrediction, PredictionStatus as S
from .m4_network import CCNMicroBenchmark


class M5CCNMicroBenchmark(CCNMicroBenchmark):
    """Fresh evidence network whose law-backed answers come through Cp/Gt/In/Ev."""

    def __init__(self, *, law_mode: str = "clean", **options):
        if law_mode not in ("clean", "noisy"):
            raise ValueError("law_mode must be 'clean' or 'noisy'")
        super().__init__(law_mode=law_mode, **options)

    @classmethod
    def new_case(cls, *, law_mode: str = "clean", **options) -> "M5CCNMicroBenchmark":
        """Construct an isolated engine and law record for one case/model."""
        return cls(law_mode=law_mode, **options)

    @property
    def law_record(self) -> LawRecord | None:
        """Expose Ev's immutable record for diagnostics and tests."""
        return LawRecord.from_state(self.engine.persistent_state("ev0"))

    def predict_pair(self, a, b):
        """Use Store first, then request bounded associative completion in-network."""
        observed = super().predict_pair(a, b)
        if observed.status is not S.UNKNOWN:
            return observed

        started = perf_counter()
        engine = self.engine
        if not engine.episode_active:
            engine.begin_episode()
        if not self.retain_causal_log:
            engine.clear_causal_log()
        self._query_log_start = len(engine.causal_log)
        drops_before = engine.dropped_messages

        status_ops, status_packets, status_ticks = self._request_law_status()
        gate_state = engine.transient_state("gt0")
        if len(gate_state) < 4 or gate_state[3] != int(LawGateStatus.ACCEPTED):
            self.operations = status_ops
            self.total_operations += self.operations
            self.ticks += status_ticks
            self.messages += status_packets
            self.drops += engine.dropped_messages - drops_before
            self.evaluation_ms += (perf_counter() - started) * 1000
            self._record_trace_digest()
            engine.end_episode()
            engine.run_until_quiescent()
            engine.begin_episode()
            return PairPrediction(None, 0.0, S.UNKNOWN)

        for store_id in range(8):
            engine.inject(f"st{store_id}", SignalKind.FACT_QUERY.value)
        engine.inject(
            "gt0", SignalKind.LAW_BACKED.value,
            encode_law_backed(
                0, SignalKind.LAW_COMPLETE_REQUEST.value,
                (8, a, b),
            ),
        )
        activity, activity_ops, activity_packets, activity_ticks = self._drive()
        engine.inject("ev0", SignalKind.EVALUATE.value,
                      (0, pair_key(a, b, 8)))
        evaluation, eval_ops, eval_packets, eval_ticks = self._drive()

        sink = engine.transient_state("m4-result")
        outcome = next((record for record in reversed(sink)
                        if record[2] == "ev0"), None)
        status, value = S.UNKNOWN, None
        if outcome is not None:
            kind, payload = outcome[0], outcome[1]
            status = {
                SignalKind.ANSWER.value: S.ANSWER,
                SignalKind.UNKNOWN.value: S.UNKNOWN,
                SignalKind.AMBIGUOUS.value: S.AMBIGUOUS,
                SignalKind.INCONSISTENT.value: S.INCONSISTENT,
                SignalKind.ERROR.value: S.ERROR,
                SignalKind.INCOMPLETE.value: S.INCOMPLETE,
            }.get(kind, S.UNKNOWN)
            value = payload[1] if status is S.ANSWER and len(payload) == 2 else None

        self.operations = status_ops + activity_ops + eval_ops
        self.total_operations += self.operations
        self.ticks += status_ticks + activity_ticks + eval_ticks
        self.messages += status_packets + activity_packets + eval_packets
        self.drops += engine.dropped_messages - drops_before
        self.evaluation_ms += (perf_counter() - started) * 1000
        self._record_trace_digest()
        incomplete = engine.episode_incomplete or activity.incomplete or evaluation.incomplete
        engine.end_episode()
        engine.run_until_quiescent()
        engine.begin_episode()

        if any(result.status is RunStatus.BUDGET_EXHAUSTED
               for result in (activity, evaluation)):
            return PairPrediction(None, 0.0, S.BUDGET_EXHAUSTED)
        if incomplete or activity.status not in (RunStatus.QUIESCENT, RunStatus.INCOMPLETE) \
                or evaluation.status not in (RunStatus.QUIESCENT, RunStatus.INCOMPLETE):
            return PairPrediction(None, 0.0, S.INCOMPLETE)
        return PairPrediction(value, 1.0 if value is not None else 0.0, status)

    def predict_chain(self, *predicates, key_stride=8):
        """Follow an M1 predicate path through repeated in-network pair queries."""
        if not 2 <= len(predicates) <= 8:
            raise ValueError("A chain query must contain 2–8 predicates")
        if key_stride != 8:
            raise ValueError("M5's operation domain uses key stride 8")
        current = predicates[0]
        for next_predicate in predicates[1:]:
            prediction = self.predict_pair(current, next_predicate)
            if prediction.status is not S.ANSWER:
                return prediction
            current = prediction.predicate
        return PairPrediction(current, 1.0, S.ANSWER)
