"""Small synchronous packet engine for the provisional CCN architecture.

Cells own their state and receive only packets addressed to them. A tick reads
one immutable input buffer and writes to the next buffer, so emitted packets
cannot be consumed until the following tick.
"""
from dataclasses import dataclass, replace
from enum import Enum, auto
from collections import deque
from typing import Iterable, Protocol


class PacketPhase(Enum):
    ACTIVITY = auto()
    FEEDBACK = auto()


@dataclass(frozen=True, slots=True)
class Packet:
    """A typed, directed message. ``source=None`` denotes external input."""

    source: str | None
    target: str
    kind: str
    payload: tuple[int, ...] = ()
    provenance: tuple[str, ...] = ()
    phase: PacketPhase = PacketPhase.ACTIVITY
    source_tick: int | None = None  # stamped by Engine for cell emissions
    emission_index: int | None = None  # stamped by Engine within a cell's tick output
    episode_incomplete: bool | None = None  # stamped when the engine delivers the packet
    eligibility_state: object = None  # attached by Engine to post-episode feedback
    source_type: str | None = None  # engine-stamped fully-qualified cell class
    provenance_types: tuple[str, ...] = ()  # engine-stamped class lineage

    def __post_init__(self):
        if self.source is not None and (not isinstance(self.source, str) or not self.source):
            raise ValueError("Packet source must be a non-empty string or None")
        if not isinstance(self.target, str) or not self.target or not isinstance(self.kind, str) or not self.kind:
            raise ValueError("Packet target and kind must be non-empty strings")
        if not isinstance(self.payload, tuple):
            raise ValueError("Packet payload must be an immutable tuple")
        if not isinstance(self.provenance, tuple):
            raise ValueError("Packet provenance must be an immutable tuple")
        if any(not isinstance(value, int) or isinstance(value, bool) for value in self.payload):
            raise ValueError("Packet payload values must be integers")
        if any(not isinstance(cell_id, str) or not cell_id for cell_id in self.provenance):
            raise ValueError("Packet provenance entries must be non-empty cell IDs")
        if not isinstance(self.phase, PacketPhase):
            raise ValueError("Packet phase must be PacketPhase")
        if self.source_tick is not None and (not isinstance(self.source_tick, int) or isinstance(self.source_tick, bool) or self.source_tick < 1):
            raise ValueError("Packet source_tick must be a positive integer or None")
        if self.emission_index is not None and (
            not isinstance(self.emission_index, int)
            or isinstance(self.emission_index, bool)
            or self.emission_index < 0
        ):
            raise ValueError("Packet emission_index must be a non-negative integer or None")
        if self.episode_incomplete is not None and not isinstance(self.episode_incomplete, bool):
            raise ValueError("Packet episode_incomplete must be bool or None")
        if self.eligibility_state is not None and not _is_immutable_state(self.eligibility_state):
            raise ValueError("Packet eligibility_state must be immutable")
        if self.source_type is not None and (not isinstance(self.source_type, str) or not self.source_type):
            raise ValueError("Packet source_type must be a non-empty string or None")
        if not isinstance(self.provenance_types, tuple) or any(
            not isinstance(value, str) or not value for value in self.provenance_types
        ):
            raise ValueError("Packet provenance_types must be a tuple of non-empty class names")


@dataclass(frozen=True, slots=True)
class CellResult:
    """Cell output, next phase-local state, and declared operation cost.

    At least one operation must be charged for each input packet; implementations
    should include additional work in the reported cost. If an atomic job cannot
    complete within this tick's remaining budget, it can set ``budget_exhausted``
    and report ``required_operations``. The engine charges only ``operations``;
    if the job exceeds the full per-tick budget it fails once instead of retrying.
    """

    packets: tuple[Packet, ...] = ()
    operations: int = 1
    state: object = None
    budget_exhausted: bool = False
    required_operations: int | None = None
    # One tuple of engine-delivered causal packets per output packet. Empty
    # causes mean the output came from the cell's own computation alone. A
    # cause may be from this tick or a prior packet delivered to this cell.
    packet_causes: tuple[tuple[Packet, ...], ...] | None = None


class Cell(Protocol):
    """Local cell contract.

    Cells are stateless processors: they keep no mutable runtime data on the
    cell object. The engine owns immutable per-cell snapshots. ``step`` reads
    transient and persistent state but returns only updated transient state;
    ``learn`` receives feedback and returns only updated persistent state. The
    engine stamps episode context onto delivered packets, including eligibility
    state on feedback packets.
    Learning processes post-episode feedback. Implementations respect budget.
    """

    cell_id: str
    initial_persistent_state: object
    initial_transient_state: object

    def step(
        self, packets: tuple[Packet, ...], transient_state: object, persistent_state: object,
        operation_budget: int,
    ) -> CellResult: ...

    def learn(
        self, feedback: tuple[Packet, ...], persistent_state: object, operation_budget: int,
    ) -> CellResult: ...


class TickStatus(Enum):
    COMPLETE = auto()
    BUDGET_EXHAUSTED = auto()


class RunStatus(Enum):
    QUIESCENT = auto()
    INCOMPLETE = auto()
    BUDGET_EXHAUSTED = auto()
    MAX_TICKS = auto()


@dataclass(frozen=True, slots=True)
class TickResult:
    tick: int
    status: TickStatus
    operations: int
    messages_processed: int
    messages_emitted: int
    pending_messages: int
    quiescent: bool
    messages_dropped: int = 0
    failed_messages: int = 0


@dataclass(frozen=True, slots=True)
class RunResult:
    status: RunStatus
    ticks: int
    pending_messages: int
    incomplete: bool = False
    failed_messages: int = 0


@dataclass(frozen=True, slots=True)
class CausalRecord:
    tick: int
    phase: PacketPhase
    cell_id: str
    received: tuple[Packet, ...]
    emitted: tuple[Packet, ...]
    dropped: tuple[Packet, ...] = ()
    budget_required: int | None = None


class MailboxFullError(RuntimeError):
    """A target mailbox reached its configured per-cell capacity."""


def _is_immutable_state(value: object) -> bool:
    if value is None or isinstance(value, (bool, int, float, str, bytes, Enum)):
        return True
    if isinstance(value, tuple):
        return all(_is_immutable_state(item) for item in value)
    if isinstance(value, frozenset):
        return all(_is_immutable_state(item) for item in value)
    if isinstance(value, Packet):
        return all(_is_immutable_state(item) for item in (
            value.source, value.target, value.kind, value.payload, value.provenance,
            value.phase, value.source_tick, value.emission_index, value.episode_incomplete,
            value.eligibility_state, value.source_type, value.provenance_types,
        ))
    return False


class Engine:
    """Deterministic double-buffered scheduler with a per-tick operation cap.

    Routes are ``(source, target, kind)`` triples. Use ``None`` as the source
    for an external input route. Cell-to-cell routes require an exact kind
    match. The engine exposes no shared semantic store.
    """

    def __init__(
        self,
        cells: Iterable[Cell],
        routes: Iterable[tuple[str | None, str, str]],
        operation_budget: int = 10_000,
        mailbox_capacity: int = 256,
        max_ticks: int = 256,
        provenance_capacity: int = 10_000,
    ):
        cell_list = tuple(cells)
        for cell in cell_list:
            if not all(callable(getattr(cell, method, None)) for method in ("step", "learn")):
                raise TypeError("Cells must implement separate step and learn handlers")
            if not hasattr(cell, "initial_persistent_state") or not hasattr(cell, "initial_transient_state"):
                raise TypeError("Cells must declare separate initial persistent and transient states")
            if not _is_immutable_state(cell.initial_persistent_state) or not _is_immutable_state(cell.initial_transient_state):
                raise TypeError("Cell state snapshots must use immutable values")
        self._cells = {cell.cell_id: cell for cell in cell_list}
        if len(self._cells) != len(cell_list):
            raise ValueError("Cell IDs must be unique")
        if any(not isinstance(cell_id, str) or not cell_id for cell_id in self._cells):
            raise ValueError("Cell IDs must be non-empty strings")
        self._persistent_states = {cell_id: cell.initial_persistent_state for cell_id, cell in self._cells.items()}
        self._transient_states = {cell_id: cell.initial_transient_state for cell_id, cell in self._cells.items()}
        self._packet_history = {cell_id: set() for cell_id in self._cells}
        if not isinstance(operation_budget, int) or isinstance(operation_budget, bool) or operation_budget < 1:
            raise ValueError("Operation budget must be a positive integer")
        if not isinstance(mailbox_capacity, int) or isinstance(mailbox_capacity, bool) or mailbox_capacity < 1:
            raise ValueError("Mailbox capacity must be a positive integer")
        if not isinstance(max_ticks, int) or isinstance(max_ticks, bool) or max_ticks < 1:
            raise ValueError("Maximum ticks must be a positive integer")
        if not isinstance(provenance_capacity, int) or isinstance(provenance_capacity, bool) or provenance_capacity < 1:
            raise ValueError("Provenance capacity must be a positive integer")
        self.operation_budget = operation_budget
        self.mailbox_capacity = mailbox_capacity
        self.max_ticks = max_ticks
        self.provenance_capacity = provenance_capacity
        self._routes = frozenset(routes)
        for source, target, kind in self._routes:
            if source is not None and (not isinstance(source, str) or not source):
                raise ValueError("Route source must be a non-empty cell ID or None")
            if source is not None and source not in self._cells:
                raise ValueError(f"Unknown route source: {source}")
            if not isinstance(target, str) or not target:
                raise ValueError("Route target must be a non-empty cell ID")
            if target not in self._cells:
                raise ValueError(f"Unknown route target: {target}")
            if not isinstance(kind, str) or not kind:
                raise ValueError("Route kind must be a non-empty string")
        for cell in cell_list:
            output_kinds = getattr(cell, "output_kinds", None)
            if output_kinds is None:
                continue
            target = getattr(cell, "target", cell.cell_id)
            missing = {
                (cell.cell_id, target, kind)
                for kind in output_kinds
                if (cell.cell_id, target, kind) not in self._routes
            }
            if missing:
                raise ValueError(f"Missing declared output routes for {cell.cell_id!r}: {sorted(missing)}")
        self._ready: list[Packet] = []
        self.tick_number = 0
        self._last_cell_id: str | None = None
        self._next_tick_priority: str | None = None
        self._episode_ticks = 0
        self._feedback_ticks = 0
        self._episode_active = True
        self._episode_incomplete = False
        self._episode_budget_failures = 0
        self._causal_log: deque[CausalRecord] = deque(maxlen=provenance_capacity)
        self._dropped_causal_records = 0
        self._dropped_messages = 0

    @property
    def pending_messages(self) -> int:
        return len(self._ready)

    @property
    def is_quiescent(self) -> bool:
        return not self._ready

    @property
    def episode_active(self) -> bool:
        return self._episode_active

    @property
    def episode_incomplete(self) -> bool:
        """Whether this episode timed out or lost any activity/feedback packet."""
        return self._episode_incomplete

    @property
    def causal_log(self) -> tuple[CausalRecord, ...]:
        return tuple(self._causal_log)

    def clear_causal_log(self) -> None:
        """Clear retained diagnostic records without changing engine state."""
        self._causal_log.clear()

    @property
    def dropped_messages(self) -> int:
        """Number of internally generated/deferred packets dropped at capacity."""
        return self._dropped_messages

    @property
    def dropped_causal_records(self) -> int:
        return self._dropped_causal_records

    def _append_causal_record(self, record: CausalRecord) -> None:
        if len(self._causal_log) == self.provenance_capacity:
            self._dropped_causal_records += 1
        self._causal_log.append(record)

    def persistent_state(self, cell_id: str) -> object:
        return self._persistent_states[cell_id]

    def transient_state(self, cell_id: str) -> object:
        return self._transient_states[cell_id]

    def submit(self, packet: Packet) -> None:
        """Queue an explicitly sourced packet for the next tick."""
        if not self._episode_active:
            raise RuntimeError("Activity packets can only be submitted during an episode")
        if not isinstance(packet, Packet):
            raise TypeError("submit expects a Packet")
        if packet.phase is not PacketPhase.ACTIVITY:
            raise ValueError("Feedback packets are delivered only by end_episode")
        if (
            packet.source_tick is not None or packet.emission_index is not None
            or packet.episode_incomplete is not None or packet.eligibility_state is not None
            or packet.source_type is not None or packet.provenance_types
        ):
            raise ValueError("Packet emission and episode context are stamped by the engine")
        self._check_route(packet)
        self._enqueue(packet)

    def inject(
        self,
        target: str,
        kind: str,
        payload: tuple[int, ...] = (),
        provenance: tuple[str, ...] = (),
    ) -> None:
        """Queue an external input on a declared ``(None, target, kind)`` route."""
        self.submit(Packet(None, target, kind, payload, provenance))

    def _check_route(self, packet: Packet) -> None:
        if (packet.source, packet.target, packet.kind) not in self._routes:
            raise ValueError(
                f"Undeclared packet route: {packet.source!r} -> "
                f"{packet.target!r} ({packet.kind})"
            )

    def _enqueue(self, packet: Packet) -> None:
        self._enqueue_many((packet,))

    def _enqueue_many(self, packets: Iterable[Packet]) -> None:
        batch = tuple(packets)
        counts: dict[str, int] = {}
        for queued in self._ready:
            counts[queued.target] = counts.get(queued.target, 0) + 1
        for packet in batch:
            counts[packet.target] = counts.get(packet.target, 0) + 1
            if counts[packet.target] > self.mailbox_capacity:
                raise MailboxFullError(f"Mailbox for {packet.target!r} is full")
        self._ready.extend(batch)

    def begin_episode(self) -> None:
        """Start an episode after all activity and feedback queues are empty."""
        if self._episode_active:
            raise RuntimeError("An episode is already active")
        if not self.is_quiescent:
            raise RuntimeError("Cannot begin an episode while messages are pending")
        self._episode_active = True
        self._episode_incomplete = False
        self._episode_budget_failures = 0
        self._episode_ticks = 0
        self._next_tick_priority = None
        self._transient_states = {
            cell_id: cell.initial_transient_state for cell_id, cell in self._cells.items()
        }
        self._packet_history = {cell_id: set() for cell_id in self._cells}

    def end_episode(self, feedback: Iterable[Packet] = ()) -> None:
        """Close activity, then queue typed learning signals for the learn phase.

        If the activity tick limit was reached, remaining activity packets are
        discarded and counted so a timed-out episode can still receive feedback.
        Transient eligibility state is retained until feedback has been delivered.
        """
        if not self._episode_active:
            raise RuntimeError("No episode is active")
        timed_out = self._episode_ticks >= self.max_ticks
        if not self.is_quiescent and not timed_out:
            raise RuntimeError("Run episode activity to quiescence before ending it")
        discarded_activity = self._ready if timed_out else []
        prepared = []
        for packet in feedback:
            if not isinstance(packet, Packet) or packet.source is not None:
                raise ValueError("Feedback must be external Packet values with source=None")
            if packet.phase is not PacketPhase.ACTIVITY:
                raise ValueError("Pass activity packets; the engine marks them as feedback")
            if (
                packet.source_tick is not None or packet.emission_index is not None
                or packet.episode_incomplete is not None or packet.eligibility_state is not None
                or packet.source_type is not None or packet.provenance_types
            ):
                raise ValueError("Packet emission and episode context are stamped by the engine")
            marked = replace(packet, phase=PacketPhase.FEEDBACK)
            self._check_route(marked)
            prepared.append(marked)
        previous_ready = self._ready
        self._ready = []
        try:
            self._enqueue_many(prepared)
        except Exception:
            self._ready = previous_ready
            raise
        self._dropped_messages += len(discarded_activity)
        if discarded_activity:
            self._episode_incomplete = True
            self._append_causal_record(CausalRecord(
                self.tick_number, PacketPhase.ACTIVITY, "__engine__", (), (),
                tuple(discarded_activity),
            ))
        self._episode_active = False
        self._feedback_ticks = 0

    def run_until_quiescent(self, max_ticks: int | None = None) -> RunResult:
        """Run to quiescence or the configured/per-call tick cap."""
        if max_ticks is not None and (
            not isinstance(max_ticks, int) or isinstance(max_ticks, bool) or max_ticks < 0
        ):
            raise ValueError("max_ticks must be a non-negative integer")
        if self.is_quiescent:
            return self._run_result(0)
        phase_ticks = self._episode_ticks if self._episode_active else self._feedback_ticks
        remaining = max(0, self.max_ticks - phase_ticks)
        limit = remaining if max_ticks is None else min(remaining, max_ticks)
        ran = 0
        for _ in range(limit):
            tick_result = self.tick()
            ran += 1
            if self.is_quiescent:
                return self._run_result(ran)
        if self.pending_messages:
            self._episode_incomplete = True
        if not self._episode_active and self._feedback_ticks >= self.max_ticks and self.pending_messages:
            discarded_feedback = len(self._ready)
            discarded = tuple(self._ready)
            self._ready = []
            self._dropped_messages += discarded_feedback
            self._episode_incomplete = True
            self._append_causal_record(CausalRecord(
                self.tick_number, PacketPhase.FEEDBACK, "__engine__", (), (), discarded,
            ))
        return RunResult(
            RunStatus.MAX_TICKS, ran, self.pending_messages,
            self._episode_incomplete, self._episode_budget_failures,
        )

    def _run_result(self, ticks: int) -> RunResult:
        if self._episode_budget_failures:
            status = RunStatus.BUDGET_EXHAUSTED
        elif self._episode_incomplete:
            status = RunStatus.INCOMPLETE
        else:
            status = RunStatus.QUIESCENT
        return RunResult(
            status, ticks, self.pending_messages, self._episode_incomplete,
            self._episode_budget_failures,
        )

    def tick(self) -> TickResult:
        """Run one synchronous tick; staged outputs become available next tick."""
        if self._episode_active:
            if self._episode_ticks >= self.max_ticks:
                raise RuntimeError("Maximum episode tick count reached")
        else:
            if self._feedback_ticks >= self.max_ticks:
                raise RuntimeError("Maximum feedback tick count reached")
        tick_id = self.tick_number + 1
        tick_incomplete = self._episode_incomplete
        current_ready = self._ready
        inboxes: dict[str, list[Packet]] = {}
        for packet in current_ready:
            inboxes.setdefault(packet.target, []).append(packet)
        self._ready = []

        operations = processed = 0
        exhausted = False
        last_cell_id = self._last_cell_id
        transient_updates = {}
        persistent_updates = {}
        deferred_packets: list[Packet] = []
        emitted_by_cell: dict[str, list[Packet]] = {}
        dropped_by_cell: dict[str, list[Packet]] = {}
        record_inputs: list[tuple[PacketPhase, str, tuple[Packet, ...], int | None]] = []
        delivered_inputs: dict[str, set[Packet]] = {}
        failed_messages = 0
        scheduled = sorted(inboxes)
        priority_cell = self._next_tick_priority
        self._next_tick_priority = None
        if priority_cell in scheduled:
            split = scheduled.index(priority_cell)
            scheduled = scheduled[split:] + scheduled[:split]
        elif last_cell_id is not None:
            split = next((i for i, cell_id in enumerate(scheduled) if cell_id > last_cell_id), 0)
            scheduled = scheduled[split:] + scheduled[:split]
        try:
            for cell_id in scheduled:
                incoming = tuple(inboxes[cell_id])
                remaining = self.operation_budget - operations
                if remaining < 1:
                    deferred_packets.extend(incoming)
                    if self._next_tick_priority is None:
                        self._next_tick_priority = cell_id
                    exhausted = True
                    continue
                if len(incoming) > remaining:
                    deferred_packets.extend(incoming[remaining:])
                    incoming = incoming[:remaining]
                    if self._next_tick_priority is None:
                        self._next_tick_priority = cell_id
                    exhausted = True

                phase = incoming[0].phase
                if any(packet.phase is not phase for packet in incoming):
                    raise RuntimeError("Activity and feedback packets cannot share a mailbox tick")
                if phase is PacketPhase.FEEDBACK and self._episode_active:
                    raise RuntimeError("Feedback cannot be delivered during an active episode")
                if phase is PacketPhase.ACTIVITY and not self._episode_active:
                    raise RuntimeError("Activity cannot be delivered after an episode")
                eligibility = self._transient_states[cell_id] if phase is PacketPhase.FEEDBACK else None
                incoming = tuple(
                    replace(
                        packet, episode_incomplete=tick_incomplete,
                        eligibility_state=eligibility,
                    )
                    for packet in incoming
                )
                delivered_inputs.setdefault(cell_id, set()).update(incoming)
                if phase is PacketPhase.ACTIVITY:
                    result = self._cells[cell_id].step(
                        incoming, self._transient_states[cell_id],
                        self._persistent_states[cell_id], remaining,
                    )
                else:
                    result = self._cells[cell_id].learn(
                        incoming, self._persistent_states[cell_id], remaining,
                    )
                if not isinstance(result, CellResult):
                    raise TypeError(f"Cell {cell_id!r} must return CellResult")
                if not isinstance(result.budget_exhausted, bool):
                    raise TypeError(f"Cell {cell_id!r} budget_exhausted must be bool")
                if result.required_operations is not None and (
                    not isinstance(result.required_operations, int)
                    or isinstance(result.required_operations, bool)
                    or result.required_operations < 1
                ):
                    raise ValueError(f"Cell {cell_id!r} reported invalid required_operations")
                if (
                    not isinstance(result.operations, int)
                    or isinstance(result.operations, bool)
                    or result.operations < 1
                    or result.operations > remaining
                ):
                    raise ValueError(f"Cell {cell_id!r} reported an invalid operation cost")
                if result.operations < len(incoming):
                    raise ValueError(f"Cell {cell_id!r} undercounted the cost of its input packets")
                if not _is_immutable_state(result.state):
                    raise TypeError(f"Cell {cell_id!r} returned mutable state")
                if not isinstance(result.packets, tuple) or any(not isinstance(p, Packet) for p in result.packets):
                    raise TypeError(f"Cell {cell_id!r} must return a tuple of Packets")
                if result.packet_causes is not None and (
                    not isinstance(result.packet_causes, tuple)
                    or len(result.packet_causes) != len(result.packets)
                ):
                    raise ValueError(f"Cell {cell_id!r} packet_causes must align with its outputs")
                if len(result.packets) > result.operations:
                    raise ValueError(f"Cell {cell_id!r} emitted more packets than its operation cost")
                if result.budget_exhausted:
                    if result.packets:
                        raise ValueError("Budget-exhausted cells cannot emit partial results")
                    required = result.required_operations
                    record_inputs.append((phase, cell_id, incoming, required))
                    emitted_by_cell[cell_id] = []
                    operations += result.operations
                    exhausted = True
                    if required is not None and required > self.operation_budget:
                        # This atomic job can never fit. Consume and report it once.
                        failed_messages += len(incoming)
                        processed += len(incoming)
                        last_cell_id = cell_id
                    else:
                        deferred_packets.extend(incoming)
                        if self._next_tick_priority is None:
                            self._next_tick_priority = cell_id
                    continue
                if phase is PacketPhase.FEEDBACK and result.packets:
                    raise ValueError("Learning feedback handlers cannot emit packets")
                if any(output.phase is not PacketPhase.ACTIVITY for output in result.packets):
                    raise ValueError("Cells cannot create post-episode feedback packets")
                cell_type = f"{type(self._cells[cell_id]).__module__}.{type(self._cells[cell_id]).__qualname__}"
                stamped_items = []
                allowed_causes = self._packet_history[cell_id] | set(incoming)
                for index, output in enumerate(result.packets):
                    causes = (() if result.packet_causes is None
                              else result.packet_causes[index])
                    if not isinstance(causes, tuple) or any(
                        not isinstance(cause, Packet) or cause not in allowed_causes
                        for cause in causes
                    ):
                        raise ValueError(
                            f"Cell {cell_id!r} output {index} cites a packet it never received"
                        )
                    lineage = tuple(dict.fromkeys(
                        value for packet in causes for value in packet.provenance
                    )) + (cell_id,)
                    type_lineage = tuple(dict.fromkeys(
                        value for packet in causes for value in packet.provenance_types
                    )) + (cell_type,)
                    stamped_items.append(replace(
                        output, source=cell_id, source_tick=tick_id,
                        emission_index=index, provenance=lineage,
                        episode_incomplete=None, eligibility_state=None,
                        source_type=cell_type, provenance_types=type_lineage,
                    ))
                stamped = tuple(stamped_items)
                for output in stamped:
                    self._check_route(output)

                emitted_by_cell[cell_id] = list(stamped)
                record_inputs.append((phase, cell_id, incoming, None))
                operations += result.operations
                processed += len(incoming)
                if phase is PacketPhase.ACTIVITY:
                    transient_updates[cell_id] = result.state
                else:
                    persistent_updates[cell_id] = result.state
                last_cell_id = cell_id
        except Exception:
            self._ready = current_ready
            self._next_tick_priority = priority_cell
            raise

        # Preserve older deferred traffic first, then arbitrate this tick's new
        # outputs in a canonical order independent of cell scheduling/rotation.
        mailbox_counts: dict[str, int] = {}
        accepted_deferred = []
        dropped_deferred = []
        for packet in deferred_packets:
            count = mailbox_counts.get(packet.target, 0)
            if count >= self.mailbox_capacity:
                dropped_deferred.append(packet)
            else:
                accepted_deferred.append(packet)
                mailbox_counts[packet.target] = count + 1

        accepted_new = []
        dropped_new = []
        new_outputs = sorted(
            (packet for packets in emitted_by_cell.values() for packet in packets),
            key=lambda packet: (packet.source or "", packet.emission_index if packet.emission_index is not None else -1),
        )
        for packet in new_outputs:
            count = mailbox_counts.get(packet.target, 0)
            if count >= self.mailbox_capacity:
                dropped_new.append(packet)
                dropped_by_cell.setdefault(packet.source, []).append(packet)
            else:
                accepted_new.append(packet)
                mailbox_counts[packet.target] = count + 1
        accepted_by_cell = {cell_id: [] for cell_id in emitted_by_cell}
        for packet in accepted_new:
            accepted_by_cell[packet.source].append(packet)
        self._ready = accepted_deferred + accepted_new

        records = [
            CausalRecord(
                tick_id, phase, cell_id, incoming,
                tuple(accepted_by_cell.get(cell_id, ())),
                tuple(dropped_by_cell.get(cell_id, ())), budget_required,
            )
            for phase, cell_id, incoming, budget_required in record_inputs
        ]
        if dropped_deferred:
            drop_phase = dropped_deferred[0].phase
            records.append(CausalRecord(
                tick_id, drop_phase, "__engine__", (), (), tuple(dropped_deferred),
            ))
        records.sort(key=lambda record: (record.phase.value, record.cell_id))
        dropped_messages = len(dropped_new) + len(dropped_deferred)

        self.tick_number = tick_id
        if self._episode_active:
            self._episode_ticks += 1
        else:
            self._feedback_ticks += 1
        if self.pending_messages and (
            (self._episode_active and self._episode_ticks >= self.max_ticks)
            or (not self._episode_active and self._feedback_ticks >= self.max_ticks)
        ):
            self._episode_incomplete = True
        self._last_cell_id = last_cell_id
        for cell_id, delivered in delivered_inputs.items():
            self._packet_history[cell_id].update(delivered)
        self._transient_states.update(transient_updates)
        self._persistent_states.update(persistent_updates)
        self._dropped_messages += dropped_messages
        if dropped_messages:
            self._episode_incomplete = True
        self._episode_budget_failures += failed_messages
        if failed_messages:
            self._episode_incomplete = True
        for record in records:
            self._append_causal_record(record)

        return TickResult(
            tick=self.tick_number,
            status=TickStatus.BUDGET_EXHAUSTED if exhausted or failed_messages else TickStatus.COMPLETE,
            operations=operations,
            messages_processed=processed,
            messages_emitted=len(accepted_new),
            pending_messages=len(self._ready),
            quiescent=self.is_quiescent,
            messages_dropped=dropped_messages,
            failed_messages=failed_messages,
        )
