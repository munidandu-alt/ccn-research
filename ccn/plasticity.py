from dataclasses import dataclass
import math

@dataclass
class EdgeState:
    weight: float = 0.5
    eligibility: float = 0.0
    enabled: bool = True

    def __post_init__(self):
        if not 0 <= self.weight <= 1 or not math.isfinite(self.eligibility) or self.eligibility < 0:
            raise ValueError("Invalid edge state")

    def record_activity(self, source_activation, target_activation, decay=0.9):
        if not self.enabled:
            return
        if not all(0 <= x <= 1 for x in (source_activation, target_activation, decay)):
            raise ValueError("Invalid activation or decay")
        self.eligibility = decay * self.eligibility + source_activation * target_activation

    def adapt(self, reward, learning_rate=0.01):
        if not self.enabled:
            return
        if not -1 <= reward <= 1 or not math.isfinite(learning_rate) or learning_rate < 0:
            raise ValueError("Invalid reward or learning rate")
        delta = learning_rate * reward * self.eligibility
        self.weight = min(1.0, max(0.0, self.weight + delta))

    def reset_episode(self):
        self.eligibility = 0.0
