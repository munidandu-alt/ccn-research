"""Regulate named integer resources using bounded, explicit requests."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import SignalErrorCode, SignalKind


@dataclass(frozen=True, slots=True)
class Rg:
    """Move a resource toward a requested target by at most the supplied step."""

    output_kinds = frozenset({
        SignalKind.REGULATED.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
    })

    cell_id: str
    bounds: tuple[tuple[int, int, int], ...]
    initial_levels: tuple[tuple[int, int], ...] = ()
    output_target: str | None = None
    initial_persistent_state: tuple = field(init=False)
    initial_transient_state: tuple = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")
        if not isinstance(self.bounds, tuple) or not isinstance(self.initial_levels, tuple):
            raise ValueError("bounds and initial_levels must be tuples")
        normalized_bounds = tuple(sorted(self.bounds))
        if len({resource for resource, _, _ in normalized_bounds}) != len(normalized_bounds):
            raise ValueError("resource bounds must have unique IDs")
        for resource, lower, upper in normalized_bounds:
            if any(not isinstance(value, int) or isinstance(value, bool) or value < 0
                   for value in (resource, lower, upper)) or lower > upper:
                raise ValueError("resource bounds must be non-negative with lower <= upper")
        bounds_by_id = {resource: (lower, upper) for resource, lower, upper in normalized_bounds}
        levels = dict(self.initial_levels)
        if len(levels) != len(self.initial_levels):
            raise ValueError("initial resource levels must have unique IDs")
        if any(resource not in bounds_by_id or not isinstance(level, int) or isinstance(level, bool)
               or not bounds_by_id[resource][0] <= level <= bounds_by_id[resource][1]
               for resource, level in levels.items()):
            raise ValueError("initial levels must be within their declared resource bounds")
        initial = (tuple(sorted(levels.items())), ())
        object.__setattr__(self, "bounds", normalized_bounds)
        object.__setattr__(self, "initial_persistent_state", initial)

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(packet.episode_incomplete or packet.kind == SignalKind.INCOMPLETE.value
               for packet in packets):
            affected = tuple(packet for packet in packets
                             if packet.episode_incomplete or packet.kind == SignalKind.INCOMPLETE.value)
            return CellResult((Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),),
                              max(1, len(packets)), transient_state,
                              packet_causes=(affected,))

        bounds = {resource: (lower, upper) for resource, lower, upper in self.bounds}
        persistent_levels, _invalid_feedback = persistent_state
        levels = dict(persistent_levels)
        levels.update(dict(transient_state))
        requests = []
        malformed = []
        for packet in packets:
            if packet.kind != SignalKind.REGULATE_REQUEST.value:
                continue
            payload = packet.payload
            if (len(payload) != 3 or any(not isinstance(value, int) or isinstance(value, bool)
                                          or value < 0 for value in payload)):
                malformed.append(packet)
                continue
            resource, desired, max_step = payload
            if resource not in bounds or max_step < 1:
                malformed.append(packet)
                continue
            requests.append((resource, desired, max_step, packet))
        required = max(1, len(packets) + len(requests) + len(malformed))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        outputs = [Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                          (SignalErrorCode.MALFORMED_REGULATION.value,))
                   for _ in malformed]
        causes = [(packet,) for packet in malformed]
        next_levels = dict(levels)
        for resource, desired, max_step, packet in requests:
            lower, upper = bounds[resource]
            desired = min(upper, max(lower, desired))
            current = next_levels.get(resource, lower)
            change = min(max_step, abs(desired - current))
            updated = current + (change if desired > current else -change)
            next_levels[resource] = updated
            outputs.append(Packet(self.cell_id, self.target, SignalKind.REGULATED.value,
                                  (resource, updated)))
            causes.append((packet,))
        if len(outputs) > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=len(outputs))
        episode_levels = tuple(sorted(next_levels.items()))
        return CellResult(tuple(outputs), max(required, len(outputs)), episode_levels,
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        if any(packet.episode_incomplete for packet in feedback):
            return CellResult((), max(1, len(feedback)), persistent_state)
        bounds = {resource: (lower, upper) for resource, lower, upper in self.bounds}
        persistent_levels, invalid_feedback = persistent_state
        levels = dict(persistent_levels)
        malformed = 0
        invalid_records = list(invalid_feedback)
        for packet in feedback:
            if packet.kind != SignalKind.REGULATE_LEARNING.value:
                continue
            payload = packet.payload
            if len(payload) != 2 or any(not isinstance(value, int) or isinstance(value, bool)
                                         or value < 0 for value in payload):
                malformed += 1
                invalid_records.append(payload)
                continue
            resource, value = payload
            if resource not in bounds or not bounds[resource][0] <= value <= bounds[resource][1]:
                malformed += 1
                invalid_records.append(payload)
                continue
            levels[resource] = value
        required = max(1, len(feedback) + malformed)
        if required > operation_budget:
            return CellResult((), max(1, len(feedback)), persistent_state,
                              budget_exhausted=True, required_operations=required)
        return CellResult((), required,
                          (tuple(sorted(levels.items())), tuple(invalid_records)))
