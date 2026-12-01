from collections import Counter
from ..domain import InputError, FulfillmentOptions, fingerprint, integer
from .contracts import ordered
from .ranking_signals import inspect_recall, search


def _opening(source, allowed, frame):
    if frame.service_revision != source.service_revision:
        raise InputError('cannot use a different release for retrieval')
    view = FulfillmentOptions(frame.service_revision,tuple(allowed),source.dispatch_data,source.feed_notices)
    parameters = frame.data.get('config',{}).get('retrieval',{})
    if not isinstance(parameters,dict):
        raise InputError('retrieval configuration must be an object')
    return view,parameters


def retrieve(query, source, allowed, frame):
    lookups, parameters = _opening(source,allowed,frame)
    ceiling = integer(parameters.get('budget',40),'recall budget',1,150)
    choices = ordered(search(query,lookups,parameters))
    keys = {candidate.record.key for candidate in choices}
    if len(keys) < len(choices):
        raise InputError('duplicate search candidate')
    return tuple(choices[:ceiling])


def _recall_report(query, source, allowed, frame):
    offering, parameters = _opening(source,allowed,frame)
    return inspect_recall(query,offering,parameters) | dict(generation=frame.service_revision.generation,
                                                           searchable_records=len(offering.records))


def index_identity(source, allowed):
    observed = sorted((item.key,item.updated) for item in allowed)
    return fingerprint([source.service_revision.generation,source.service_revision.digest,observed])


def compare_recall(query, offers):
    words = set(query.meal_terms)
    counts = Counter(trail for item in offers for trail in item.counter_routes)
    supports = words & {term for item in offers for term in item.handoff_basis.get('matched',())}
    explain = dict(total_terms=len(words),covered_terms=len(supports),unmatched=sorted(words-supports),
                   distinct_routes=len(counts),coverage=len(supports)/len(words) if words else 0.)
    return dict(recall_count=len(offers),channel_counts=dict(counts),term_coverage=explain)


from .ranking_signals import inspection_depth
from dataclasses import replace


def diagnose(query, source, allowed, frame):
    visible = tuple(allowed)
    trace = _recall_report(query,source,visible,frame)
    return {**trace, "coverage_profile":inspection_depth(replace(source,records=visible),query)}
