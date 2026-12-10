"""M5 hypothesis-tissue wiring around the tested M4 CCN-µ network."""
from __future__ import annotations

from ccn.primitives.law import ACCEPTED, LawRecord
from .m4_network import CCNMicroBenchmark


class M5CCNMicroBenchmark(CCNMicroBenchmark):
    """Fresh per-case network with an Ev-owned law record and versioned cache."""

    def __init__(self, *, law_mode: str = "clean", **options):
        if law_mode not in ("clean", "noisy"):
            raise ValueError("law_mode must be 'clean' or 'noisy'")
        super().__init__(law_mode=law_mode, **options)
        self._law_answer_cache: dict[int, tuple[int, int]] = {}

    @classmethod
    def new_case(cls, *, law_mode: str = "clean", **options) -> "M5CCNMicroBenchmark":
        """Construct an isolated engine and law record for one case/model."""
        return cls(law_mode=law_mode, **options)

    @property
    def law_record(self) -> LawRecord | None:
        evaluator = self.engine._cells["ev0"]
        return evaluator.get_law_record(self.engine.persistent_state("ev0"))

    def fit(self, observations):
        result = super().fit(observations)
        self._refresh_law_answer_cache()
        return result

    def partial_fit(self, observations):
        result = super().partial_fit(observations)
        self._refresh_law_answer_cache()
        return result

    def cache_law_answer(self, query_key: int, value: int) -> None:
        record = self.law_record
        if record is None or record.status != ACCEPTED:
            raise ValueError("Law-backed cache entries require an accepted law")
        if (not isinstance(query_key, int) or isinstance(query_key, bool) or query_key < 0
                or not isinstance(value, int) or isinstance(value, bool) or value < 0):
            raise ValueError("Cache query key and value must be non-negative integers")
        self._law_answer_cache[query_key] = (record.version, value)

    def cached_law_answer(self, query_key: int) -> int | None:
        self._refresh_law_answer_cache()
        entry = self._law_answer_cache.get(query_key)
        return None if entry is None else entry[1]

    def _refresh_law_answer_cache(self) -> None:
        record = self.law_record
        if record is None or record.status != ACCEPTED:
            self._law_answer_cache.clear()
            return
        self._law_answer_cache = {
            key: entry for key, entry in self._law_answer_cache.items()
            if entry[0] == record.version
        }
