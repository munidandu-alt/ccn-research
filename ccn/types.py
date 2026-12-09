from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional

class PredictionStatus(Enum):
    ANSWER = auto()
    UNKNOWN = auto()
    AMBIGUOUS = auto()
    BUDGET_EXHAUSTED = auto()
    INCONSISTENT = auto()
    INCOMPLETE = auto()
    ERROR = auto()

@dataclass(frozen=True, slots=True)
class Relation:
    subject: int
    predicate: int
    object: int

@dataclass(frozen=True, slots=True)
class Query:
    premises: tuple[Relation, ...]
    subject: int
    object: int

@dataclass(frozen=True, slots=True)
class Example:
    premises: tuple[Relation, ...]
    target: Relation
    def to_query(self):
        return Query(self.premises, self.target.subject, self.target.object)

@dataclass(frozen=True, slots=True)
class PairPrediction:
    predicate: Optional[int]
    confidence: float
    status: PredictionStatus

@dataclass(frozen=True, slots=True)
class Prediction:
    predicate: Optional[int]
    confidence: float
    status: PredictionStatus
    operations: int = 0
    ticks: int = 0
    messages: int = 0
    proof: tuple[int, ...] = ()
