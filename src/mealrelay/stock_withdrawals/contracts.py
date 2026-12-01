from collections import defaultdict
from dataclasses import dataclass
from typing import NamedTuple
from ..domain import InputError, integer, object_value, string_set, wording


class Admission(NamedTuple):
    key: str
    diagnostics: tuple[str, ...]
    enrichment: dict | None

    @classmethod
    def deny(cls, key, *errors):
        return cls(key,errors,None)

    @classmethod
    def permit(cls, key, **completion):
        return cls(key,(),completion)

    @property
    def allowed(self):
        return self.enrichment is not None


@dataclass(frozen=True)
class Restriction:
    key: str
    zones: frozenset
    start: int
    end: int
    reason: str

    @classmethod
    def from_row(cls, restriction):
        data = object_value(restriction,'conditional block')
        chosen = wording(data.get('id',''),'hold target',80)
        if not chosen:
            raise InputError('target missing for restriction')
        span = tuple(integer(data.get(edge,0),edge) for edge in ('begin','until'))
        if span[1] <= span[0]:
            raise InputError('open close endpoints must be increasing')
        restricted_zones = string_set(data.get('zones',[]),'restriction region')
        note = wording(data.get('reason','unavailable'),'restriction justification',120)
        return cls(chosen,restricted_zones,*span,note)

    def applies(self, asset, inquiry):
        if self.key not in ('*',asset.key) or not self.start<=inquiry.at<self.end:
            return False
        location = inquiry.voucher_details.get('zone','')
        return not self.zones or location in self.zones


class HoldIndex:
    def __init__(self, keyed, global_holds, rejected):
        self.records = keyed
        self.all_records = tuple(global_holds)
        self.invalid = rejected

    @classmethod
    def parse(cls, submitted):
        table = defaultdict(list)
        failed = 0
        for block in submitted:
            try:
                section = Restriction.from_row(block)
            except InputError:
                failed += 1
            else:
                table[section.key].append(section)
        all_reservations = table.pop('*',[])
        return cls(dict(table),all_reservations,failed)

    def blocked(self, asset, inquiry):
        check = self.all_records + tuple(self.records.get(asset.key,()))
        crossing = filter(lambda lock:lock.applies(asset,inquiry),check)
        return tuple(sorted({event.reason for event in crossing}))
