from collections import Counter, defaultdict
from dataclasses import dataclass
from ..domain import InputError, integer, number
from .contracts import Instruction, identifier, integral


@dataclass(frozen=True)
class CounterBalance:
    token: str
    servings: int
    subsidy: int
    price: int
    ready: int

    @classmethod
    def from_offer(cls, entry):
        record = entry.record
        counter = identifier(record, 'counter')
        balance = integral(record,'available',0)
        fee = integral(record,'price_cents',0)
        covered = integral(record,'subsidy_cents',0,largest=fee)
        ready = integral(record,'ready_at',0,largest=2**52)
        if not counter:
            raise InputError('counter handoff is missing')
        return cls(counter, balance, covered, fee, ready)


def _eligible(selection, cutoff):
    """Collect offers that can still be prepared before the collection cutoff."""
    candidates = []
    refused = Counter()
    for position, entry in enumerate(selection.ranked_counters,1):
        try:
            offer = CounterBalance.from_offer(entry)
        except InputError:
            refused['invalid-counter-handoff'] += 1
            continue
        if offer.ready >= cutoff:
            # Even a nearly-expiring meal is refused when it cannot be readied
            # before the collection cutoff.
            refused['not-ready-before-cutoff'] += 1
            continue
        candidates.append({'key':entry.record.key,'counter':offer.token,'ready':offer.ready,
                           'price':offer.price,'subsidy':offer.subsidy,'servings':offer.servings,
                           'expires':entry.record.until,'position':position,
                           'channels':entry.counter_routes,
                           'expiry_bonus':entry.handoff_basis.get('expiry_bonus_applied',0.0) or 0.0})
    return candidates, refused


def _quotas(candidates, remainder=None):
    """Real remaining portions per stall.

    Several dishes from the same stall share one physical stockpile, so the
    stall can hand over only its smallest declared remainder: promising more
    would over-state what it actually has. The released records carry the
    remainder of every visible dish, including ones that demand screening
    dropped, so a second dish rejected for stock still caps the stall.
    """
    quota = dict(remainder or {})
    for candidate in candidates:
        counter = candidate['counter']
        quota[counter] = min(quota.get(counter, candidate['servings']), candidate['servings'])
    return quota


def _counter_remainder(records):
    """Read stall remainders straight from the released records."""
    remainder = {}
    for entry in records:
        try:
            token = identifier(entry,'counter')
            stock = (integral(entry,'capacity',0) - integral(entry,'reserved',0)
                     - integral(entry,'buffer',0))
        except InputError:
            continue
        stock = max(stock, 0)
        if token:
            remainder[token] = min(remainder.get(token, stock), stock)
    return remainder


def _settle(candidates, count, budget, queue_penalty, quota):
    """Greedy voucher-to-stall split.

    Each voucher goes to the offer with the best waste-versus-queue trade-off:
    an unchecked expiry bonus is subtracted by the stall's current load ratio,
    so a near-expiry dish is pushed out while its stall still has spare prep
    capacity, and another stall takes over once the first one is loaded.
    Placement is decided one voucher at a time, then renumbered by stall so each
    stall's voucher numbers form one contiguous block the desk can hand out.
    Ties follow the reviewed ranking order, keeping the receipt deterministic.
    """
    promised = Counter()
    per_meal = Counter()
    due_total = 0
    placed = []
    for _ in range(count):
        best = None
        for candidate in candidates:
            room = quota[candidate['counter']] - promised[candidate['counter']]
            if room <= 0:
                continue
            # One dish cannot promise more portions than its own remainder.
            if per_meal[candidate['key']] >= candidate['servings']:
                continue
            due = candidate['price'] - candidate['subsidy']
            if due_total + due > budget:
                continue
            load = promised[candidate['counter']] / max(1, quota[candidate['counter']])
            utility = candidate['expiry_bonus'] - queue_penalty*load
            rank_key = (-utility, candidate['position'])
            if best is None or rank_key < best[0]:
                best = (rank_key, candidate, due)
        if best is None:
            break
        _, candidate, due = best
        promised[candidate['counter']] += 1
        per_meal[candidate['key']] += 1
        due_total += due
        placed.append((candidate, due))
    blocks = {}
    for candidate, due in placed:
        blocks.setdefault(candidate['counter'], []).append((candidate, due))
    assigned = []
    voucher = 0
    for counter in blocks:
        for candidate, due in blocks[counter]:
            voucher += 1
            assigned.append({'voucher':voucher,'candidate':candidate,'due':due})
    return assigned, promised, per_meal, due_total


def issue(query, selection, settings=None, records=()):
    settings = settings or {}
    count = integer(query.voucher_details.get('requested', 1), 'order size', 1, 1000)
    latest = integer(query.voucher_details.get('collect_before', 2**52),'handoff deadline')
    budget = integer(query.voucher_details.get('budget_cents', 2**52),'uncovered budget')
    penalty = number(settings.get('queue_penalty', .25), 'queue load penalty', 0, 1)
    candidates, refused = _eligible(selection, latest)
    quota = _quotas(candidates, _counter_remainder(records))
    assigned, promised, per_meal, due_total = _settle(candidates, count, budget, penalty, quota)

    incomplete = dict(refused)
    if len(assigned) < count:
        short = count - len(assigned)
        if candidates:
            incomplete['insufficient-unreserved-portions'] = short
        else:
            incomplete['no-eligible-handoff'] = short
        counters = [{'counter':counter, 'promised_portions':promised[counter],
                     'available_portions':quota[counter],
                     'within_stock':promised[counter] <= quota[counter]}
                    for counter in sorted(promised)]
        return Instruction.manual('send-to-meal-coordinator', failed_handoffs=sum(refused.values()),
                                  unallocated_portions=short, rejected=dict(incomplete),
                                  requested_portions=count,
                                  reconciliation={'requested_portions':count,
                                                  'allocated_portions':len(assigned),
                                                  'counters':counters,
                                                  'within_stock':all(row['within_stock'] for row in counters)})

    by_meal = defaultdict(list)
    for placement in assigned:
        by_meal[placement['candidate']['key']].append(placement)
    tickets = []
    voucher_rows = []
    for candidate in candidates:
        placements = by_meal.get(candidate['key'])
        if not placements:
            continue
        portions = len(placements)
        gross = candidate['price']*portions
        voucher_value = candidate['subsidy']*portions
        due = sum(placement['due'] for placement in placements)
        if gross != due+voucher_value:
            raise InputError('voucher settlement must equal the meal charge')
        numbers = [placement['voucher'] for placement in placements]
        tickets.append({'id':candidate['key'], 'counter':candidate['counter'],
                        'ready_at':candidate['ready'], 'gross_charge_cents':gross,
                        'voucher_family':query.voucher_details.get('voucher_family',''),
                        'portion_count':portions, 'portions_available':candidate['servings'],
                        'subsidy_cents':voucher_value, 'customer_due_cents':due,
                        'collect_before':latest, 'voucher_numbers':numbers,
                        'retrieval_channels':candidate['channels']})
        voucher_rows.extend({'voucher':placement['voucher'], 'id':candidate['key'],
                             'counter':candidate['counter'], 'ready_at':candidate['ready'],
                             'collect_before':latest, 'customer_due_cents':placement['due']}
                            for placement in placements)
    counters = []
    for counter in sorted(promised, key=lambda name:(promised[name], name)):
        counters.append({'counter':counter, 'promised_portions':promised[counter],
                         'available_portions':quota[counter],
                         'within_stock':promised[counter] <= quota[counter],
                         'voucher_numbers':sorted(placement['voucher'] for placement in assigned
                                                  if placement['candidate']['counter']==counter)})
    reconciliation = {'requested_portions':count, 'allocated_portions':len(assigned),
                      'counters':counters,
                      'within_stock':all(row['within_stock'] for row in counters)}
    return Instruction('offer-lunch-handoff', tuple(tickets), ('confirm-voucher-at-collection',),
                       details={'requested_portions':count,'failed_handoffs':sum(refused.values()),
                                'rejected':dict(refused)},
                       vouchers=tuple(voucher_rows), reconciliation=reconciliation)


def checks_for(instruction):
    availability = {}
    promised = Counter()
    for row in instruction.reconciliation.get('counters',()):
        availability[row['counter']] = row['available_portions']
    quickest = None
    lowest = None
    for offer in instruction.items:
        key = offer['counter']
        if key not in availability:
            availability[key] = offer['portions_available']
        promised[key] += offer['portion_count']
        ready = offer['ready_at']
        due = offer['customer_due_cents']
        quickest = ready if quickest is None else min(quickest,ready)
        lowest = due if lowest is None else min(lowest,due)
    overcommitted = sum(1 for key in promised if promised[key] > availability[key])
    return {'counter_count':len(availability),'portion_capacity':sum(availability.values()),
            'promised_portions':sum(promised.values()),'overcommitted_counters':overcommitted,
            'earliest_collection':quickest, 'lowest_due_cents':lowest}




def ops_check(brief, items):
    budget = brief.get('budget_cents')
    cutoff = brief.get('collect_before')
    groups = defaultdict(list)
    for ticket in items:
        due = ticket['customer_due_cents']
        station = ticket['counter']
        ready = ticket['ready_at']
        groups[station].append({'option':ticket['id'],'portions':ticket['portion_count'],
                                'customer_due_cents':due,
                                'remaining_budget':budget-due if budget is not None else None,
                                'remaining_pickup_seconds':cutoff-ready if cutoff is not None else None})
    order = sorted(groups,key=lambda label:min(item['customer_due_cents'] for item in groups[label]))
    return {'settlement_options':[(key,groups[key]) for key in order],'voucher_family':brief.get('voucher_family','')}
