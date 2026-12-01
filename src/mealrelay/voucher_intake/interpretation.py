from dataclasses import dataclass
from ..domain import InputError, integer, object_value, string_set, wording
from .contracts import Expansion, cleaned_words, configured


@dataclass(frozen=True)
class Profile:
    zone: str
    channel: str
    schema: int
    requested: int
    segments: frozenset[str]

    @classmethod
    def inspect(cls, data, rules):
        allowed = string_set(rules.get('channels', []), 'allowed channels')
        channel = wording(data.get('channel', 'desk'), 'channel', 60)
        if allowed and channel not in allowed:
            raise InputError('channel is not supported')
        schema = integer(data.get('schema', rules.get('schema', 1)), 'schema', 1, 32)
        requested = integer(data.get('requested', 1), 'requested', 1, 1000)
        zone = wording(data.get('zone', ''), 'zone', 80)
        segments = string_set(data.get('segments', []), 'segments')
        return cls(zone, channel, schema, requested, segments)

    def tags_for_query(self, rules):
        by_channel = object_value(rules.get('search_terms', {}), 'profile search terms')
        return cleaned_words(by_channel.get(self.channel, []), 'configured search terms')


def interpret(query, frame, hint):
    policy = configured(frame, 'profile')
    snapshot = Profile.inspect(query.voucher_details, policy)
    extras = snapshot.tags_for_query(policy)
    structured = query.voucher_details | {'zone':snapshot.zone, 'channel':snapshot.channel,
                                  'schema':snapshot.schema, 'requested':snapshot.requested,
                                  'segments': sorted(snapshot.segments)}
    flag = () if query.meal_terms else ('profile-only-query',)
    terms = Expansion(query.meal_terms, flag).extend(*extras)
    return terms, structured


def diagnose_channels(profile, rules):
    compatible = {}
    reasons = []
    contracts = object_value(rules.get('channel_contracts', {}), 'channel contracts')
    for channel, definition in sorted(contracts.items()):
        item = object_value(definition, 'channel contract')
        min_schema = integer(item.get('schema', 1), 'channel schema', 1, 32)
        capacity = integer(item.get('max_requested', 1000), 'channel demand cap', 1, 1000)
        missing = sorted(string_set(item.get('required_segments', []), 'required segments') - profile.segments)
        if missing:
            result = 'segment-prerequisite'
        elif capacity < profile.requested:
            result = 'request-over-capacity'
        elif min_schema > profile.schema:
            result = 'client-schema-too-old'
        else:
            result = 'eligible'
        if result != 'eligible':
            reasons.append({'channel':channel,'reason':result,'missing':missing})
        else:
            compatible[channel] = capacity
    return compatible, reasons


def diagnostics(query, frame):
    policy = configured(frame, 'profile')
    snapshot = Profile.inspect(query.voucher_details, policy)
    support, excluded = diagnose_channels(snapshot, policy)
    return {'channel':snapshot.channel,'schema':snapshot.schema,'compatible_channels':support,
            'excluded_channels':excluded,'segments':sorted(snapshot.segments)}
