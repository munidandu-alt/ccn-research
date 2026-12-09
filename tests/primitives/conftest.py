from dataclasses import FrozenInstanceError, dataclass, fields
import subprocess
import sys
from pathlib import Path

import pytest

from ccn.engine import CellResult, Engine, Packet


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


def primitive_engine(cells, routes, **options):
    """Build a primitive graph with all of its declared output routes wired."""
    cell_list = tuple(cells)
    route_set = set(routes)
    for cell in cell_list:
        target = getattr(cell, "target", cell.cell_id)
        route_set.update(
            (cell.cell_id, target, kind)
            for kind in getattr(cell, "output_kinds", ())
        )
    return Engine(cell_list, route_set, **options)


def assert_no_world_generator_access(cell) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    check = (
        "import sys; import ccn.primitives; "
        "assert not any(name == 'experiments' or name.startswith('experiments.') "
        "for name in sys.modules), [name for name in sys.modules "
        "if name == 'experiments' or name.startswith('experiments.')]"
    )
    subprocess.run(
        [sys.executable, "-c", check], cwd=repo_root, check=True,
        capture_output=True, text=True,
    )
    for field in fields(cell):
        assert not any(token in field.name.lower() for token in ("world", "generator", "oracle", "table"))
        assert not isinstance(getattr(cell, field.name), (list, dict, set))
    with pytest.raises((FrozenInstanceError, AttributeError, TypeError)):
        setattr(cell, "world_generator", object())
