from dataclasses import FrozenInstanceError, dataclass, fields
import inspect

import pytest

from ccn.engine import CellResult, Packet


@dataclass(frozen=True, slots=True)
class OverflowSource:
    """Test-only cell that deterministically overflows one target mailbox."""

    cell_id: str
    target: str
    kind: str = "overflow"
    initial_persistent_state: tuple = ()
    initial_transient_state: tuple = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        outputs = tuple(
            Packet(self.cell_id, self.target, self.kind, (index,))
            for index in (1, 2, 3)
        )
        return CellResult(outputs, 3, transient_state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult(state=persistent_state)


@dataclass(frozen=True, slots=True)
class ProbeCell:
    """Minimal immutable sink that records packet fields in engine-owned state."""

    cell_id: str = "probe"
    initial_persistent_state: tuple = ()
    initial_transient_state: tuple = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        snapshots = tuple(
            (packet.source, packet.target, packet.kind, packet.payload,
             packet.provenance, packet.source_tick, packet.emission_index)
            for packet in packets
        )
        return CellResult((), max(1, len(packets)), transient_state + snapshots)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@pytest.fixture
def probe():
    return ProbeCell()


def assert_no_world_generator_access(cell) -> None:
    module = inspect.getmodule(type(cell))
    source = inspect.getsource(module)
    assert "experiments.world" not in source
    assert "worlds_m12" not in source
    assert "world_generator" not in source
    assert "oracle" not in source.lower()
    for field in fields(cell):
        assert not any(token in field.name.lower() for token in ("world", "generator", "oracle", "table"))
        assert not isinstance(getattr(cell, field.name), (list, dict, set))
    with pytest.raises((FrozenInstanceError, AttributeError, TypeError)):
        setattr(cell, "world_generator", object())
