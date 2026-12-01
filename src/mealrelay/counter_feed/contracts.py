from collections import namedtuple
from ..domain import InputError, CounterListing, integer, object_value, rows, wording


class Mutation(namedtuple('MutationTuple','key action recorded raw')):
    __slots__ = ()

    @classmethod
    def decode(cls, event):
        raw = object_value(event,'change envelope')
        payload = object_value(raw.get('record', {}),'record in change')
        verb = raw.get('action')
        if verb not in ['upsert','withdraw']:
            raise InputError('unknown publication action')
        identity = wording(raw.get('id',payload.get('id','')),'record reference',80)
        instant = integer(raw.get('at',payload.get('updated',0)),'change timestamp')
        if not identity:
            raise InputError('empty record reference')
        if verb=='withdraw':
            return cls(identity,verb,instant,payload)
        if payload.get('id') not in (None,identity):
            raise InputError('record id conflicts with change envelope')
        committed = dict(payload,id=identity,updated=instant)
        committed = validated_record(committed)
        return cls(identity,verb,instant,committed)


def catalogue(raw):
    normalized, refused = [], []
    incoming = enumerate(rows(raw,'incoming cards'),1)
    for ordinal, card in incoming:
        try:
            normalized.append(validated_record(card))
        except InputError as exc:
            refused.append('row {}: {}'.format(ordinal,exc))
    return normalized,refused


def patch_options(active, edit):
    def strip(key, value):
        return edit[key] if key in edit else active.get(key,value)
    flags = {category:rows(strip(category,[]),category) for category in
             ('rules','holds','signals','exposures','campaigns')}
    flags.update(config=object_value(strip('config',{}),'config'))
    return flags


from ..domain import bounded_range, classified_labels, number, working_window


def catalogue_metadata(submitted):
    checked = {key:value for key,value in submitted.items() if not key.startswith('_')}
    if 'capacity' in submitted:
        capacity = submitted['capacity']
        checked['capacity'] = integer(capacity, 'capacity', 0, 100000)
    if 'reserved' in submitted:
        reserved = submitted['reserved']
        checked['reserved'] = integer(reserved, 'reserved', 0, 100000)
    if 'buffer' in submitted:
        buffer = submitted['buffer']
        checked['buffer'] = integer(buffer, 'buffer', 0, 100000)
    if 'handles' in submitted:
        handles = submitted['handles']
        checked['handles'] = classified_labels(handles, 'handles', 24)
    if 'channels' in submitted:
        channels = submitted['channels']
        checked['channels'] = classified_labels(channels, 'channels', 24)
    if 'counter' in submitted:
        counter = submitted['counter']
        checked['counter'] = wording(counter, 'counter', 120)
    if 'price_cents' in submitted:
        price_cents = submitted['price_cents']
        checked['price_cents'] = integer(price_cents, 'price cents', 0, 100000)
    if 'subsidy_cents' in submitted:
        subsidy_cents = submitted['subsidy_cents']
        checked['subsidy_cents'] = integer(subsidy_cents, 'subsidy cents', 0, 100000)
    if 'lead_seconds' in submitted:
        lead_seconds = submitted['lead_seconds']
        checked['lead_seconds'] = integer(lead_seconds, 'lead seconds', 0, 86400)
    if 'zone' in submitted:
        zone = submitted['zone']
        checked['zone'] = wording(zone, 'zone', 64)
    if 'distance' in submitted:
        distance = submitted['distance']
        checked['distance'] = number(distance, 'distance', 0, 1000000)
    if 'allergens' in submitted:
        allergens = submitted['allergens']
        checked['allergens'] = classified_labels(allergens, 'allergens', 24)
    if 'vouchers' in submitted:
        vouchers = submitted['vouchers']
        checked['vouchers'] = classified_labels(vouchers, 'vouchers', 24)
    return checked


def validated_record(raw):
    parsed = CounterListing.parse(raw)
    return dict(raw, **{'meta':catalogue_metadata(parsed.stall_details)})
