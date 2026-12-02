from collections import defaultdict
from ..domain import InputError, integer, string_set, wording
from .contracts import Admission


def allowed(record, query, config):
    inventory = integer(record.stall_details.get('capacity', 0), 'current capacity')
    reserved = integer(record.stall_details.get('reserved', 0), 'allocated capacity')
    safety = integer(record.stall_details.get('buffer', 0), 'protected capacity')
    remaining = max(inventory-reserved-safety, 0)
    demand = integer(query.voucher_details.get('requested', 1), 'demand', 1, 1000)
    need = string_set(query.voucher_details.get('required', []), 'handling requirements')
    handling = string_set(record.stall_details.get('handles', []), 'handling coverage')
    if not need <= handling:
        return Admission.deny(record.key, 'unsupported-fulfillment')
    mode = wording(query.voucher_details.get('channel', ''), 'fulfillment channel', 64)
    channels = string_set(record.stall_details.get('channels', []), 'available channels')
    if mode and channels and mode not in channels:
        return Admission.deny(record.key, 'channel-not-open')
    if remaining < demand:
        return Admission.deny(record.key, 'insufficient-unreserved-stock')
    release_at = integer(record.stall_details.get('order_until', record.until), 'fulfillment cutoff')
    transit = integer(record.stall_details.get('lead_seconds', 0), 'handling lead time')
    if query.at + transit >= release_at:
        return Admission.deny(record.key, 'dispatch-cutoff')
    return Admission.permit(record.key, available=remaining, capacity=inventory,
                           reserved=reserved, buffer=safety, ready_at=query.at+transit)


def explain_constraints(query, records):
    channels = set()
    aggregate = 0
    latest = None
    for item in records:
        try:
            active = string_set(item.stall_details.get('channels', []), 'available channels')
            capacity = integer(item.stall_details.get('available',0),'dispatchable capacity')
            ready = integer(item.stall_details.get('ready_at',query.at),'dispatch ready time')
        except InputError:
            continue
        channels.update(active)
        aggregate += capacity
        if latest is None or ready > latest:
            latest = ready
    need = integer(query.voucher_details.get('requested',1),'requested volume',1,1000)
    return {'channels':sorted(channels),'dispatch_capacity':aggregate,'requested':need,
            'capacity_surplus':max(0,aggregate-need),'latest_ready':latest}




def extra_gate(brief, counter):
    blocked = set(brief.get('avoid_allergens',[])) & set(counter.get('allergens',[]))
    if blocked:
        return 'voucher-handoff-allergen-conflict'
    voucher = brief.get('voucher_family')
    if voucher and voucher not in counter.get('vouchers',[]):
        return 'voucher-family-not-redeemable'
    return ''
