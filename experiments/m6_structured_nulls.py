"""Deterministic structured near-law generators for the M6 calibration only.

This evaluator-side module is intentionally separate from ``ccn.primitives``;
cells receive observations, never these tables or their source labels.
"""
from dataclasses import dataclass
from hashlib import sha256
import random

from ccn.primitives.hypothesis import (
    AssociativityLaw, CommutativityLaw, ConstantLaw,
    IdentityLaw, IdempotenceLaw, ProjectionLaw,
)

DOMAIN_SIZE = 8
NEAR_LAW_MUTATION_COUNTS = (1, 2, 4)
GROUP_KINDS = ("D4", "C8", "Q8")


@dataclass(frozen=True, slots=True)
class GeneratedStructuredNull:
    source_id: str
    table: tuple[tuple[int, int, int], ...]
    parent_table: tuple[tuple[int, int, int], ...]
    changed_keys: tuple[tuple[int, int], ...]

    def as_mapping(self) -> dict[tuple[int, int], int]:
        return {(a, b): value for a, b, value in self.table}

    def parent_mapping(self) -> dict[tuple[int, int], int]:
        return {(a, b): value for a, b, value in self.parent_table}


@dataclass(frozen=True, slots=True)
class StructuredNullSource:
    source_id: str
    family: str
    parameter: int | str | None = None
    mutation_count: int = 0

    def generate(self, candidate, seed: int) -> GeneratedStructuredNull:
        seed_material = f"{seed}|{self.source_id}|generator".encode("utf-8")
        generator_seed = int.from_bytes(sha256(seed_material).digest()[:8], "big")
        rng = random.Random(generator_seed)
        if self.family == "nonabelian-relabel":
            parent = _relabel_group(_group_table(str(self.parameter)), rng)
            changed = ()
            table = parent
        elif self.family in ("group-one-entry", "abelian-group-one-entry"):
            if isinstance(candidate, IdentityLaw):
                parent = _relabel_group(
                    _group_table(str(self.parameter)), rng,
                    target_identity=candidate.element,
                )
            else:
                parent = _relabel_group(_group_table(str(self.parameter)), rng)
            table, changed = _mutate_until_false(
                parent, candidate, self.mutation_count, rng,
            )
        elif self.family in ("near-idempotent", "near-projection", "near-constant"):
            parent = _law_parent(candidate)
            table, changed = _mutate_until_false(
                parent, candidate, self.mutation_count, rng,
            )
        else:
            raise ValueError(f"unknown structured-null family {self.family!r}")
        if law_holds(table, candidate):
            raise RuntimeError(f"generator failed to falsify {candidate.law_id}")
        return GeneratedStructuredNull(
            self.source_id, _table_rows(table), _table_rows(parent), tuple(changed),
        )


def structured_null_sources(candidate) -> tuple[StructuredNullSource, ...]:
    if isinstance(candidate, CommutativityLaw):
        return (
            *(StructuredNullSource(
                f"nonabelian-relabel:{group}", "nonabelian-relabel", group,
            ) for group in ("D4", "Q8")),
            *(StructuredNullSource(
                f"abelian-group-one-entry:{group}",
                "abelian-group-one-entry", group, 1,
            ) for group in ("C8", "Z2^3")),
        )
    if isinstance(candidate, AssociativityLaw):
        return tuple(StructuredNullSource(
            f"group-one-entry:{group}", "group-one-entry", group, 1,
        ) for group in GROUP_KINDS)
    if isinstance(candidate, IdentityLaw):
        return tuple(StructuredNullSource(
            f"group-one-entry:{group}:identity-{candidate.element}",
            "group-one-entry", group, 1,
        ) for group in GROUP_KINDS)
    if isinstance(candidate, IdempotenceLaw):
        return tuple(StructuredNullSource(
            f"near-idempotent:m{count}", "near-idempotent", None, count,
        ) for count in NEAR_LAW_MUTATION_COUNTS)
    if isinstance(candidate, ProjectionLaw):
        return tuple(StructuredNullSource(
            f"near-projection:{candidate.side}:m{count}",
            "near-projection", candidate.side, count,
        ) for count in NEAR_LAW_MUTATION_COUNTS)
    if isinstance(candidate, ConstantLaw):
        return tuple(StructuredNullSource(
            f"near-constant:{candidate.value}:m{count}",
            "near-constant", candidate.value, count,
        ) for count in NEAR_LAW_MUTATION_COUNTS)
    raise TypeError("candidate is outside the M6 law grammar")


def law_holds(table: dict[tuple[int, int], int], candidate) -> bool:
    f = lambda a, b: table[(a, b)]
    if isinstance(candidate, AssociativityLaw):
        return all(f(f(a, b), c) == f(a, f(b, c))
                   for a in range(8) for b in range(8) for c in range(8))
    if isinstance(candidate, CommutativityLaw):
        return all(f(a, b) == f(b, a)
                   for a in range(8) for b in range(a + 1, 8))
    if isinstance(candidate, IdentityLaw):
        e = candidate.element
        return all(f(e, x) == x and f(x, e) == x for x in range(8))
    if isinstance(candidate, IdempotenceLaw):
        return all(f(x, x) == x for x in range(8))
    if isinstance(candidate, ProjectionLaw):
        return all(f(a, b) == (a if candidate.side == "left" else b)
                   for a in range(8) for b in range(8))
    if isinstance(candidate, ConstantLaw):
        return all(value == candidate.value for value in table.values())
    raise TypeError("candidate is outside the M6 law grammar")


def _group_table(group: str) -> dict[tuple[int, int], int]:
    if group == "C8":
        return {(a, b): (a + b) % 8 for a in range(8) for b in range(8)}
    if group == "Z2^3":
        return {(a, b): a ^ b for a in range(8) for b in range(8)}
    if group == "D4":
        def multiply(a: int, b: int) -> int:
            i, j = a % 4, b % 4
            flip_a, flip_b = a // 4, b // 4
            rotation = (i + (-1 if flip_a else 1) * j) % 4
            return rotation + 4 * (flip_a ^ flip_b)
        return {(a, b): multiply(a, b) for a in range(8) for b in range(8)}
    if group == "Q8":
        def multiply(a: int, b: int) -> int:
            i, j = a % 4, b % 4
            sign = (a // 4) ^ (b // 4)
            if i == 0:
                value = j
            elif j == 0:
                value = i
            elif i == j:
                value = 0
                sign ^= 1
            else:
                value = 6 - i - j
                sign ^= int((i, j) not in ((1, 2), (2, 3), (3, 1)))
            return value + 4 * sign
        return {(a, b): multiply(a, b) for a in range(8) for b in range(8)}
    raise ValueError(f"unsupported group {group!r}")


def _relabel_group(
    table: dict[tuple[int, int], int], rng: random.Random,
    *, target_identity: int | None = None,
) -> dict[tuple[int, int], int]:
    labels = list(range(8))
    rng.shuffle(labels)
    if target_identity is not None:
        at_zero = labels.index(target_identity)
        labels[0], labels[at_zero] = labels[at_zero], labels[0]
    return {
        (labels[a], labels[b]): labels[value]
        for (a, b), value in table.items()
    }


def _law_parent(candidate) -> dict[tuple[int, int], int]:
    if isinstance(candidate, IdempotenceLaw):
        return {(a, b): a for a in range(8) for b in range(8)}
    if isinstance(candidate, ProjectionLaw):
        return {(a, b): (a if candidate.side == "left" else b)
                for a in range(8) for b in range(8)}
    if isinstance(candidate, ConstantLaw):
        return {(a, b): candidate.value for a in range(8) for b in range(8)}
    raise TypeError("candidate has no near-law parent")


def _mutate_until_false(table, candidate, mutation_count, rng):
    if mutation_count < 1:
        raise ValueError("mutation_count must be positive")
    all_keys = tuple((a, b) for a in range(8) for b in range(8))
    for _attempt in range(2_000):
        changed = []
        if isinstance(candidate, IdentityLaw):
            e = candidate.element
            required = ((e, rng.randrange(8)) if rng.random() < 0.5
                        else (rng.randrange(8), e),)
            forced = required[0]
            pool = [key for key in all_keys if key != forced]
            changed = [forced, *rng.sample(pool, mutation_count - 1)]
        elif isinstance(candidate, IdempotenceLaw):
            changed = rng.sample(tuple((x, x) for x in range(8)), mutation_count)
        else:
            changed = rng.sample(all_keys, mutation_count)

        mutated = dict(table)
        for key in changed:
            old = mutated[key]
            expected = None
            if isinstance(candidate, IdentityLaw):
                e = candidate.element
                expected = key[1] if key[0] == e else key[0]
            elif isinstance(candidate, IdempotenceLaw):
                expected = key[0]
            elif isinstance(candidate, ProjectionLaw):
                expected = key[0] if candidate.side == "left" else key[1]
            elif isinstance(candidate, ConstantLaw):
                expected = candidate.value
            choices = [value for value in range(8) if value != old and value != expected]
            if not choices:
                choices = [value for value in range(8) if value != old]
            mutated[key] = rng.choice(choices)
        if not law_holds(mutated, candidate):
            return mutated, tuple(changed)
    raise RuntimeError(f"could not generate false near-law table for {candidate.law_id}")


def _table_rows(table: dict[tuple[int, int], int]) -> tuple[tuple[int, int, int], ...]:
    return tuple((a, b, table[(a, b)]) for a in range(8) for b in range(8))
