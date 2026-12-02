from dataclasses import dataclass, field
from math import exp
from ..domain import InputError, integer, number


@dataclass(frozen=True)
class Selection:
    ranked_counters: tuple
    meal_summary: dict = field(default_factory=dict)
    cause: str = ''

    @classmethod
    def absent(cls, cause, **signals):
        return cls((), signals, cause)


def sigmoid(value):
    if value >= 0:
        tail = exp(-value)
        return 1 / (1 + tail)
    lead = exp(value)
    return lead / (1 + lead)


def freshness(record, point, horizon):
    age = max(0, point-record.updated)
    return max(0.0, 1 - age / horizon)


@dataclass(frozen=True)
class RankTuning:
    minimum: float
    horizon: int
    diversity: int
    safety: int

    @classmethod
    def parse(cls, settings):
        threshold = number(settings.get('minimum_score', 0), 'ranking floor', 0, 1000)
        horizon = integer(settings.get('fresh_seconds', 86400), 'freshness horizon', 1, 8640000)
        cap = integer(settings.get('group_cap', 2), 'maximum per group', 1, 20)
        safety = integer(settings.get('slack_safety_seconds', 600), 'prep slack safety line', 0, 86400)
        return cls(threshold, horizon, cap, safety)

    def values(self, entry, query):
        return entry.score, freshness(entry.record, query.at, self.horizon)
