from collections import Counter
from dataclasses import replace
from ..domain import integer, number, terms
from .contracts import Selection


def weighted_tags(item):
    genre = set(terms(item.record.group))
    return genre | {word for tag in item.record.tags for word in terms(tag)}


def slack_seconds(entry, query):
    cutoff = query.voucher_details.get('collect_before')
    ready = entry.record.stall_details.get('ready_at')
    if type(ready) is not int:
        lead = entry.record.stall_details.get('lead_seconds')
        ready = query.at + lead if type(lead) is int else None
    if type(cutoff) is not int or type(ready) is not int:
        return None
    return cutoff - ready


def below_safety(offers, query, tune):
    """Counters whose prep margin sits under the safety line.

    The margin is read per stall, not per dish: dishes sharing a counter draw on
    the same prep capacity, so one dish that can barely make the cutoff marks
    the whole stall. These stalls may still be picked on relevance, but the
    near-expiry bonus may not be what lifts them over a stall with spare time.
    """
    stalls = {}
    for entry in offers:
        slack = slack_seconds(entry, query)
        if slack is None:
            continue
        counter = entry.record.stall_details.get('counter') or entry.record.key
        stalls[counter] = min(stalls.get(counter, slack), slack)
    return frozenset(counter for counter, slack in stalls.items() if slack < tune.safety)


def choose(query, offers, source, tune, config):
    penalty = number(config.get('similarity_penalty', .18), 'redundancy penalty', 0, 1)
    urgent_before = integer(config.get('urgent_seconds', 900), 'urgency horizon', 1, 86400)
    # Stalls whose prep margin sits under the safety line are mapped once, up
    # front, so a tight stall can never take its near-expiry bonus.
    protected = below_safety(offers, query, tune)
    remaining = {item.record.key:item for item in offers}
    selected = []
    groups = Counter()
    categories = Counter()
    words = {item.record.key:weighted_tags(item) for item in offers}
    while remaining and len(selected) < query.limit:
        next_batch = []
        for identity, candidate in remaining.items():
            group = candidate.record.group
            if groups[group] >= tune.diversity:
                continue
            relevant, fresh = tune.values(candidate, query)
            overlap = max((len(words[identity] & words[used.record.key]) /
                           max(1, len(words[identity] | words[used.record.key])) for used in selected), default=0)
            wait = max(0, candidate.record.until-query.at)
            expiring = max(0, 1 - wait / urgent_before)
            stall = candidate.record.stall_details.get('counter') or candidate.record.key
            tight = stall in protected
            boost = 0.0 if tight else .12*expiring
            utility = relevant/(1+relevant) + .2*fresh + boost - penalty*overlap
            slack = slack_seconds(candidate, query)
            handoff_basis = candidate.handoff_basis | {'freshness':round(fresh, 5), 'redundancy':round(overlap, 5),
                                        'expires_in':wait, 'group':group, 'prep_slack':slack,
                                        'expiry_bonus_applied':round(boost, 6),
                                        'slack_below_safety':tight}
            next_batch.append(replace(candidate, score=utility, handoff_basis=handoff_basis))
        if not next_batch:
            break
        winner = min(next_batch, key=lambda item:(-item.score,item.record.key))
        groups[winner.record.group] += 1
        categories.update(words[winner.record.key])
        selected.append(winner)
        remaining.pop(winner.record.key)
    return Selection(tuple(selected), {'group_counts':dict(groups),'distinct_terms':len(categories),
                                       'unused_candidates':len(remaining),
                                       'tight_stalls_protected':len({candidate.record.stall_details.get('counter') or candidate.record.key
                                                                      for candidate in selected
                                                                      if candidate.handoff_basis.get('slack_below_safety')})})


def decision_metrics(query, selected, tuning):
    seen = Counter(item.record.group for item in selected.ranked_counters)
    size = sum(seen.values())
    repeated = sum(n*(n-1) for n in seen.values())
    diversity = 1-repeated/(size*(size-1)) if size > 1 else 0
    urgency = [item.handoff_basis.get('expires_in', 0) for item in selected.ranked_counters]
    return {'groups':len(seen),'different_group_fraction':round(diversity,6),
            'soonest_expiry_seconds':min(urgency,default=None),'cap':tuning.diversity}




def final_policy(query, chosen):
    from dataclasses import replace

    party = query.voucher_details.get('requested',1)
    groups = {}
    vouchers = []
    for match in chosen.ranked_counters:
        counter = match.record.stall_details
        list_price = counter.get('price_cents',0)
        relief = counter.get('subsidy_cents',0)
        due = max(0,(list_price-relief)*party)
        queue = counter.get('ready_at',query.at) - query.at
        key = counter.get('counter','')
        queue_group = groups.setdefault(key,{'lowest_due':due,'longest_wait':queue,'meal_references':[]})
        queue_group['lowest_due'] = min(queue_group['lowest_due'],due)
        queue_group['longest_wait'] = max(queue_group['longest_wait'],queue)
        queue_group['meal_references'].append(match.record.key)
        op = {'meal_count':party,'price_for_party':list_price*party,'voucher_value':relief*party,
              'expected_queue_seconds':queue,'bucket':counter.get('zone','')}
        vouchers.append(replace(match,handoff_basis=match.handoff_basis | {'voucher_assessment':op}))
    return replace(chosen,ranked_counters=tuple(vouchers),meal_summary=chosen.meal_summary | {'counter_quotes':groups})
