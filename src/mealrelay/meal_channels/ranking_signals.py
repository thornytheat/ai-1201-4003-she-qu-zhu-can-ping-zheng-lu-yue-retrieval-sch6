from collections import defaultdict
from dataclasses import replace
from ..domain import integer, number, terms
from .contracts import Evidence, Lexicon, reciprocal


def routes(records, query, settings):
    words = set(query.meal_terms)
    region = query.voucher_details.get('zone', '')
    boost = number(settings.get('lexical_scale', 1), 'lexical scale', .001, 10000)
    exact, labels, local = [], [], []
    for entry in records:
        corpus = Lexicon.build(entry)
        overlap = set(corpus.labels) & words
        if overlap:
            exact.append((-boost * len(overlap), entry.key))
        marks = words & (set(corpus.attributes) | set(corpus.body))
        if marks:
            labels.append((-len(marks), entry.key))
        distance = entry.stall_details.get('distance', 0)
        if region and entry.stall_details.get('zone') == region and type(distance) in (int,float) and 0 <= distance <= 1e9:
            local.append((distance, entry.key))
    return {'name-match':exact, 'attribute-match':labels, 'local-channel':local}


def search(query, source, config):
    smoothing = integer(config.get('fusion_rank', 12), 'fusion rank', 1, 200)
    per_route = integer(config.get('per_channel', 20), 'per-channel cap', 1, 100)
    votes = defaultdict(dict)
    hits = routes(source.records, query, config)
    for channel, ranking in hits.items():
        for placement, (_, key) in enumerate(sorted(ranking)[:per_route], 1):
            votes[key][channel] = placement
    by_id = {entry.key:entry for entry in source.records}
    results = []
    for key, placements in votes.items():
        score = reciprocal(placements.values(), smoothing)
        handoff_basis = {'channel_ranks':placements, 'matched':sorted(set(query.meal_terms) & Lexicon.build(by_id[key]).sentence_terms())}
        offer = Evidence('reciprocal-rank', score, handoff_basis).offer(by_id[key])
        results.append(replace(offer, counter_routes=tuple(placements)))
    return results


def inspect_recall(query, source, options):
    results = routes(source.records,query,options)
    distinct = {name:{key for _,key in hits} for name,hits in results.items()}
    pairs = {}
    names = sorted(distinct)
    for index, name in enumerate(names):
        for counterpart in names[index+1:]:
            left, right = distinct[name], distinct[counterpart]
            shared = left & right
            union = left | right
            pairs[name+' / '+counterpart] = {'shared':len(shared),'agreement':len(shared)/len(union) if union else 0}
    universe = set().union(*distinct.values())
    return {'route_sizes':{key:len(value) for key,value in distinct.items()},
            'route_overlap':pairs, 'distinct_offers':len(universe)}


def inspection_depth(release, sample):
    available = routes(release.records,sample,{})
    overlap_by_card = defaultdict(int)
    for route in available.values():
        for _,key in route:
            overlap_by_card[key] += 1
    counts = {}
    for appearances in overlap_by_card.values():
        key = str(appearances)
        counts[key] = counts.get(key,0)+1
    multi = sum(value>1 for value in overlap_by_card.values())
    return {'route_agreement_histogram':counts,'multi_route_cards':multi,
            'unmatched_cards':len(release.records)-len(overlap_by_card)}
