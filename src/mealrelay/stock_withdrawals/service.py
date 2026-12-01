from collections import Counter
from dataclasses import replace
from ..domain import InputError
from .contracts import HoldIndex
from .restrictions import allowed, explain_constraints, extra_gate


def filter_records(query, source, frame):
    if not source.service_revision == frame.service_revision:
        raise InputError('operating scope from a different release')
    holds = HoldIndex.parse(frame.data.get('holds',()))
    denials = Counter({'invalid-restriction':holds.invalid} if holds.invalid else {})
    voucher_details = frame.data.get('config',{})
    results = []
    for item in source.records:
        if holds.blocked(item,query):
            denials['active-withdrawal'] += 1
            continue
        try:
            rejection = extra_gate(query.voucher_details,item.stall_details)
            if rejection:
                denials[rejection] += 1
                continue
            approved = allowed(item,query,voucher_details)
        except InputError:
            denials['invalid-operational-metadata'] += 1
            continue
        if approved.allowed:
            results.append(replace(item,stall_details={**item.stall_details,**approved.enrichment}))
        else:
            denials.update(approved.diagnostics)
    return tuple(results),dict(denials)


def inspect_gate(query, source, frame):
    ranked_counters, causes = filter_records(query,source,frame)
    criteria = explain_constraints(query,ranked_counters)
    return dict(admitted=len(ranked_counters),seen=len(source.records),reason_counts=causes,limits=criteria)


def exclusion_counts(source, admitted, reasons):
    scanned = len(source.records)
    retained = len(admitted)
    if scanned < retained:
        raise InputError('admission returned additional candidates')
    return dict(admitted=retained,excluded=scanned-retained,diagnostics=reasons,
                eligible_fraction=retained/scanned if scanned else None)


def hold_overview(frame, point):
    holds = HoldIndex.parse(frame.data.get('holds',()))
    active = tuple(item for group in [holds.all_records,*holds.records.values()] for item in group
                   if item.start <= point < item.end)
    return dict({'global':sum(x.key=='*' for x in active)},current=len(active),
                reason_counts=dict(Counter(x.reason for x in active)), next_expiry=min((item.end for item in active),default=None))
