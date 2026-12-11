"""Opaque, label-free block encoding for the M7 invariant grammar."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from experiments.m7_constants import EVENT_IDS
from experiments.m7_data import SourceBlock


_EVENT_INDEX = {event_id: index for index, event_id in enumerate(EVENT_IDS)}


@dataclass(frozen=True)
class BlockObs:
    block_ref: int
    event_id: str
    count: int
    first_rank: int | None


@dataclass(frozen=True)
class EncodedBlock:
    block_ref: int
    observations: tuple[BlockObs, ...]
    _counts: tuple[int, ...]
    _first_ranks: tuple[int | None, ...]

    def count(self, event_id: str) -> int:
        return self._counts[_EVENT_INDEX[event_id]]

    def first_rank(self, event_id: str) -> int | None:
        return self._first_ranks[_EVENT_INDEX[event_id]]


def encode_sample(blocks: Sequence[SourceBlock]) -> tuple[EncodedBlock, ...]:
    """Encode one sample; source IDs and labels are intentionally discarded."""
    encoded: list[EncodedBlock] = []
    for block_ref, source in enumerate(blocks):
        counts = [0] * len(EVENT_IDS)
        first_ranks: list[int | None] = [None] * len(EVENT_IDS)
        for rank, event_id in enumerate(source.events):
            if event_id not in _EVENT_INDEX:
                raise ValueError(f"Unknown event ID in source block: {event_id!r}")
            index = _EVENT_INDEX[event_id]
            counts[index] += 1
            if first_ranks[index] is None:
                first_ranks[index] = rank
        facts = tuple(
            BlockObs(block_ref, event_id, counts[index], first_ranks[index])
            for index, event_id in enumerate(EVENT_IDS)
            if counts[index] > 0
        )
        encoded.append(EncodedBlock(block_ref, facts, tuple(counts), tuple(first_ranks)))
    return tuple(encoded)
