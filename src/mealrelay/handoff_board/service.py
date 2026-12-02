from collections import Counter
from ..domain import InputError, fingerprint, is_visible
from .contracts import Instruction, serialized
from .outcome import checks_for, issue, ops_check


def finalize(query, ordering, source, frame, explanations, denials):
    if frame.service_revision != source.service_revision:
        raise InputError('receipt cannot refer to a different release')
    allocation = frame.data.get('config',{}).get('allocation',{})
    if not isinstance(allocation,dict):
        raise InputError('allocation configuration must be an object')
    # Counters balance against every record the reader can see, including dishes
    # demand screening dropped, so one stall's stockpile is never double-counted.
    visible = [entry for entry in source.records if is_visible(entry, query.actor)]
    assignment = issue(query,ordering,allocation,visible)
    if not isinstance(assignment,Instruction):
        raise InputError('assignment contract required')
    operational = dict(operational_checks=checks_for(assignment),shift_readiness=ops_check(query.voucher_details,assignment.items))
    handoff = dict(cursor=frame.service_revision.cursor, generation=frame.service_revision.generation,edition_digest=frame.service_revision.digest,
                   exclusions=denials,retrieval=explanations, ordering=ordering.meal_summary,
                   reason=ordering.cause,source_quarantine_count=len(source.feed_notices))
    handoff['reconciliation'] = assignment.details.get('reconciliation', assignment.reconciliation)
    handoff['notes'] = query.voucher_notices
    return serialized(assignment) | operational | handoff,assignment.anchor


def receipt_identity(raw, query, service_revision):
    audience = query.actor.key,tuple(sorted(query.actor.roles)),query.actor.operator
    return fingerprint([audience,service_revision.cursor,query.at,raw])


def audit_receipt(payload):
    total = len(payload['items'])
    distinct = len({refer['id'] for refer in payload['items']})
    manual = payload['status']=='manual-review'
    if distinct!=total or manual==bool(total):
        raise InputError('handoff rows disagree with receipt status')
    if not manual:
        vouchers = payload.get('vouchers',())
        requested = payload.get('details',{}).get('requested_portions')
        numbers = [row['voucher'] for row in vouchers]
        if len(numbers)!=requested or sorted(numbers)!=list(range(1,requested+1)):
            raise InputError('voucher split does not cover the requested portions')
        reconciliation = payload.get('reconciliation',{})
        if reconciliation.get('allocated_portions')!=requested or not reconciliation.get('within_stock'):
            raise InputError('stall reconciliation exceeds real remainder')
    reasons = sum(n for key,n in payload['exclusions'].items() if key!='invalid-restriction')
    return dict(unique_references=distinct,manual=manual,record_reasons=reasons,
                generation_proven=bool(payload['edition_digest']),operation_metrics=len(payload['operational_checks']),
                vouchers_routed=len(payload.get('vouchers',())) if not manual else 0)


def replay_summary(replies):
    audited = list(map(audit_receipt,replies))
    items = sum(check['unique_references'] for check in audited)
    return dict(accepted=len(replies),selected_rows=items,manual_decisions=sum(check['manual'] for check in audited),
                excluded_rows=sum(check['record_reasons'] for check in audited),items_per_decision=items/max(len(replies),1),
                decision_counts=dict(Counter(x['status'] for x in replies)),
                cursor_counts=dict(Counter(str(x['cursor']) for x in replies)))


def seal_receipt(payload, request_id):
    validation = audit_receipt(payload)
    state = dict(is_operational=not validation['manual'],checked_reasons=validation['record_reasons'],
                 has_operational_evidence=validation['operation_metrics']>0)
    return dict(payload,receipt=request_id,audit=validation,audit_state=state)


def operator_copy(receipt):
    expected = ('status','cursor','generation','receipt','edition_digest','audit','checks')
    return dict((name,receipt[name]) for name in expected)
