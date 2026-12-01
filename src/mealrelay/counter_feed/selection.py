from dataclasses import replace
from ..domain import InputError, fingerprint, fresh, read_records, rows, terms
from .contracts import Mutation, catalogue


def merge_state(current, patch):
    if 'records' in patch and 'changes' in patch:
        raise InputError('use replacement or delta, not both')
    if 'records' in patch:
        incoming, rejected = catalogue(patch['records'])
        by_id = {}
        clocks = {}
        for row in incoming:
            key = row['id'].strip()
            clock = row.get('updated', row.get('begin', 0))
            if key in by_id:
                rejected.append(f'{key}: duplicate base id')
                if clock <= clocks[key]:
                    continue
            clocks[key] = clock
            by_id[key] = row
    else:
        by_id = {row['id'].strip():row for row in current.get('records', [])}
        clocks = dict(current.get('clocks', {}))
        rejected = []
    for serial, raw in enumerate(rows(patch.get('changes', []), 'changes'), 1):
        try:
            update = Mutation.decode(raw)
        except InputError as exc:
            rejected.append(f'delta {serial}: {exc}')
            continue
        if update.recorded <= clocks.get(update.key, -1):
            rejected.append(f'{update.key}: stale or repeated delta')
            continue
        clocks[update.key] = update.recorded
        if update.action == 'withdraw':
            by_id.pop(update.key, None)
        else:
            by_id[update.key] = update.raw
    ledger = [by_id[key] for key in sorted(by_id)]
    previous = current.get('postings', {}) if 'records' not in patch else {}
    original = {row['id'].strip():row for row in current.get('records', [])}
    postings = {}
    for identity, row in by_id.items():
        if identity in previous and original.get(identity) == row:
            postings[identity] = previous[identity]
            continue
        fields = (row['label'], row.get('text',''), ' '.join(row.get('tags',[])))
        postings[identity] = [list(terms(text)) for text in fields]
    return {'records':ledger, 'clocks':clocks, 'postings':postings}, rejected


def choose_source(frame, query):
    records, _ = read_records(frame.data.get('records', []))
    indexed = frame.data.get('postings', {})
    current = tuple(replace(rec,stall_details=rec.stall_details | {'_published_terms':indexed.get(rec.key)})
                    for rec in fresh(records, query.at))
    return current, {'materialized_index_key': fingerprint([frame.service_revision.digest, [item.key for item in current]])}


def release_readiness(frame, at):
    active_rows, errors = read_records(frame.data.get('records', []))
    clocks = frame.data.get('clocks', {})
    states = {'published':[], 'pending':[], 'expired':[], 'withdrawn':[]}
    for item in active_rows:
        if max(item.updated, item.begin) > at:
            state = 'pending'
        elif item.until <= at:
            state = 'expired'
        else:
            state = 'published'
        states[state].append(item.key)
    states['withdrawn'] = sorted(set(clocks) - {item.key for item in active_rows})
    return {'states':states,'inconsistent':len(errors),
            'oldest_event':min(clocks.values(), default=None),'newest_event':max(clocks.values(),default=None)}


def verify_delta_timing(effective, events):
    admitted = []
    rejected = []
    for event in events:
        try:
            item = Mutation.decode(event)
        except InputError as issue:
            rejected.append(str(issue))
            continue
        if item.recorded > effective:
            rejected.append(f'{item.key}: delta recorded after activation')
        else:
            admitted.append(event)
    return admitted, rejected
