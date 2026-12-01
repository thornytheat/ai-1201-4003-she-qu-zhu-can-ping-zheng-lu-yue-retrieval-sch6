from ..domain import InputError, FulfillmentOptions, is_visible, object_value, rows
from .contracts import patch_options
from .selection import choose_source, merge_state, release_readiness, verify_delta_timing


def assemble(current, change, effective=None):
    patch = object_value(change, 'publication patch')
    if not patch:
        raise InputError('publication cannot be empty')
    supported = {'records','changes','config','rules','holds','signals','exposures','campaigns'}
    if set(patch) - supported:
        raise InputError('unknown publication fields')
    options = patch_options(current, patch)
    warnings = []
    if effective is not None and "changes" in patch:
        safe, warnings = verify_delta_timing(effective, rows(patch["changes"], "changes"))
        patch = patch | {"changes":safe}
    updates, feed_notices = merge_state(current, patch)
    journal = updates | options
    journal['issues'] = warnings + feed_notices
    return journal


def resolve(frame, query):
    records, dispatch_data = choose_source(frame, query)
    visible = tuple(item for item in records if is_visible(item, query.actor))
    return FulfillmentOptions(frame.service_revision, visible, dispatch_data, tuple(frame.data.get('issues', ())))


def inventory(frame, query):
    source = resolve(frame, query)
    return {'generation': source.service_revision.generation, 'eligible_records': len(source.records),
            'quarantined': len(source.feed_notices), 'details':release_readiness(frame, query.at)}


def quarantine_summary(frame):
    labels = {}
    for notice in frame.data.get('issues', ()):
        code = notice.rsplit(':',1)[-1].strip()
        labels[code] = labels.get(code,0) + 1
    return {'total':sum(labels.values()),'reasons':dict(sorted(labels.items()))}
