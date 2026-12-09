import random
from dataclasses import dataclass

RELATION_NAMES = ("dax", "wug", "zep", "mip", "tor", "vel", "nok", "lum")
NUM_RELATIONS = 8
ALL_PAIRS = tuple((a,b) for a in range(8) for b in range(8))

@dataclass(frozen=True, slots=True)
class Element:
    rotation: int
    reflection: int

class HiddenWorld:
    """Generator-only D4 algebra; never passed to a model."""
    def __init__(self, seed):
        self.seed = seed
        elements = [Element(r,f) for f in range(2) for r in range(4)]
        random.Random(seed).shuffle(elements)
        self._decode = dict(enumerate(elements))
        self._encode = {v:k for k,v in self._decode.items()}

    def compose(self, left, right):
        a, b = self._decode[left], self._decode[right]
        rotation = (a.rotation + (-1 if a.reflection else 1) * b.rotation) % 4
        reflection = (a.reflection + b.reflection) % 2
        return self._encode[Element(rotation, reflection)]

    def compose_chain(self, predicates):
        if not predicates:
            raise ValueError("Empty chain")
        result = predicates[0]
        for p in predicates[1:]:
            result = self.compose(result,p)
        return result

    def identity(self):
        return self._encode[Element(0,0)]

    def inverse(self, predicate):
        return next(p for p in range(8) if self.compose(predicate,p) == self.identity() == self.compose(p,predicate))

    def name(self, predicate):
        return RELATION_NAMES[predicate]
