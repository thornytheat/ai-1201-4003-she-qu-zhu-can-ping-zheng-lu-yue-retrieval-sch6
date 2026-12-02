from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from mealrelay.domain import InputError, CounterListing, MealReferral
from mealrelay.engine import LunchDesk, sample_actor
from mealrelay.handoff_board.service import audit_receipt
from mealrelay.lunch_mix.contracts import RankTuning
from mealrelay.lunch_mix.ordering import below_safety
from tests.runtime_data import CaseData


def offer(key, counter, stock, lead, until=21600, price=800, subsidy=400, group='g'):
    return {
        'id': key, 'label': 'Rice porridge lunch box', 'group': group,
        'text': 'Rice porridge lunch box', 'tags': ['porridge'], 'roles': [],
        'begin': 9600, 'until': until, 'updated': 9950,
        'meta': {'capacity': stock, 'reserved': 0, 'buffer': 0,
                 'handles': ['low-salt'], 'channels': ['pickup'], 'counter': counter,
                 'price_cents': price, 'subsidy_cents': subsidy,
                 'lead_seconds': lead, 'zone': 'east-loop', 'distance': 10},
    }


class AllocationCase(CaseData):
    def desk_with(self, records, config=None):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        desk = LunchDesk(Path(scratch.name)/'ops.sqlite', lambda:self.demo['clock'])
        state = {'records':records, 'rules':[], 'signals':[], 'campaigns':[], 'exposures':[],
                 'config':config or {}}
        desk.publish({'expected_cursor':0,'effective':9600,'patch':state})
        self.allocation_desk = desk
        return desk

    def brief(self, **overrides):
        context = deepcopy(self.demo['request']['context']) | {'budget_cents':100000} | overrides
        return {'text':'rice porridge', 'context':context, 'limit':6}


class TestSplit(AllocationCase):
    def test_each_voucher_lands_on_a_stall(self):
        desk = self.desk_with([offer('a','Alpha',20,100), offer('b','Beta',50,100)])
        result = desk.decide(self.brief(requested=4), sample_actor(self.demo))
        self.assertEqual(result['status'], 'offer-lunch-handoff')
        vouchers = result['vouchers']
        self.assertEqual([row['voucher'] for row in vouchers], list(range(1,5)))
        self.assertTrue(all(row['counter'] and row['id'] for row in vouchers))
        self.assertEqual(result['details']['requested_portions'], 4)

    def test_pooled_order_spreads_across_stalls(self):
        desk = self.desk_with([offer('a','Alpha',20,100), offer('b','Beta',50,100)])
        result = desk.decide(self.brief(requested=4), sample_actor(self.demo))
        self.assertEqual(len({row['counter'] for row in result['items']}), 2)

    def test_one_stall_can_still_take_the_whole_order(self):
        desk = self.desk_with([offer('a','Alpha',20,100)])
        result = desk.decide(self.brief(requested=3), sample_actor(self.demo))
        self.assertEqual(result['status'], 'offer-lunch-handoff')
        self.assertEqual(result['reconciliation']['counters'][0]['promised_portions'], 3)

    def test_voucher_numbers_are_contiguous_per_stall(self):
        desk = self.desk_with([offer('a-ample','Ample',25,0), offer('z-tight','Tight',25,590,until=12650)])
        result = desk.decide(self.brief(requested=4), sample_actor(self.demo))
        numbers = [[v['voucher'] for v in result['vouchers'] if v['counter']==row['counter']]
                   for row in result['reconciliation']['counters']]
        self.assertEqual(sorted(n for block in numbers for n in block), [1,2,3,4])
        for block in numbers:
            self.assertEqual(block, list(range(block[0], block[0]+len(block))))

    def test_budget_caps_the_split(self):
        desk = self.desk_with([offer('p','Pricey',25,100,price=1200,subsidy=100),
                               offer('q','Cheap',25,100,price=600,subsidy=300)])
        result = desk.decide(self.brief(requested=3, budget_cents=900), sample_actor(self.demo))
        self.assertEqual(result['status'], 'offer-lunch-handoff')
        self.assertEqual([(row['id'], row['portion_count']) for row in result['items']], [('q',3)])
        self.assertEqual(sum(v['customer_due_cents'] for v in result['vouchers']), 900)


class TestReconciliation(AllocationCase):
    def test_shared_stall_promises_never_exceed_real_remainder(self):
        # Two dishes share one stall; the smaller remainder caps the stall at 6.
        desk = self.desk_with([offer('a','Shared',10,100), offer('b','Shared',6,100)])
        result = desk.decide(self.brief(requested=8), sample_actor(self.demo))
        self.assertEqual(result['status'], 'manual-review')
        self.assertEqual(result['reconciliation']['allocated_portions'], 6)
        self.assertEqual(result['details']['unallocated_portions'], 2)

    def test_shared_stall_serves_up_to_its_remainder(self):
        desk = self.desk_with([offer('a','Shared',10,100), offer('b','Shared',6,100)])
        result = desk.decide(self.brief(requested=6), sample_actor(self.demo))
        self.assertEqual(result['status'], 'offer-lunch-handoff')
        counter = result['reconciliation']['counters'][0]
        self.assertEqual(counter['counter'], 'Shared')
        self.assertEqual(counter['available_portions'], 6)
        self.assertEqual(counter['promised_portions'], 6)
        self.assertTrue(result['reconciliation']['within_stock'])
        self.assertEqual(result['operational_checks']['overcommitted_counters'], 0)

    def test_receipt_audit_rejects_over_promise(self):
        desk = self.desk_with([offer('a','Alpha',20,100)])
        result = desk.decide(self.brief(requested=2), sample_actor(self.demo))
        tampered = deepcopy(result)
        tampered['reconciliation']['within_stock'] = False
        with self.assertRaisesRegex(InputError, 'reconciliation'):
            audit_receipt(tampered)


class TestCutoff(AllocationCase):
    def late(self):
        # Near its expiry and, even then, still in prep at the collection cutoff.
        return offer('late','Late',50,700,until=12800)

    def test_near_expiry_that_cannot_prep_in_time_is_refused(self):
        desk = self.desk_with([self.late()])
        result = desk.decide(self.brief(requested=1), sample_actor(self.demo))
        self.assertEqual(result['status'], 'manual-review')
        self.assertEqual(result['items'], [])
        self.assertEqual(result['details']['rejected'], {'no-eligible-handoff':1,
                                                         'not-ready-before-cutoff':1})

    def test_one_unready_stall_does_not_block_a_ready_one(self):
        desk = self.desk_with([self.late(), offer('ok','Right',50,100)])
        result = desk.decide(self.brief(requested=1), sample_actor(self.demo))
        self.assertEqual(result['status'], 'offer-lunch-handoff')
        self.assertEqual({row['counter'] for row in result['items']}, {'Right'})
        self.assertEqual(result['details']['failed_handoffs'], 1)


class TestSafetyLine(AllocationCase):
    def test_tight_prep_margin_cannot_borrow_the_expiry_bonus(self):
        desk = self.desk_with([offer('a-ample','Ample',25,0,until=21600),
                               offer('z-tight','Tight',25,590,until=12650)])
        result = desk.decide(self.brief(requested=1), sample_actor(self.demo))
        self.assertEqual([row['id'] for row in result['items']], ['a-ample'])

    def test_safety_line_can_be_switched_off_for_an_explicit_override(self):
        desk = self.desk_with([offer('a-ample','Ample',25,0,until=21600),
                               offer('z-tight','Tight',25,590,until=12650)],
                              config={'ranking':{'slack_safety_seconds':0}})
        result = desk.decide(self.brief(requested=1), sample_actor(self.demo))
        self.assertEqual([row['id'] for row in result['items']], ['z-tight'])

    def test_tight_stall_still_serves_when_it_is_the_only_option(self):
        desk = self.desk_with([offer('tight','Tight',25,590,until=12650)])
        result = desk.decide(self.brief(requested=1), sample_actor(self.demo))
        self.assertEqual(result['status'], 'offer-lunch-handoff')
        self.assertEqual(result['items'][0]['counter'], 'Tight')

    def test_margin_is_read_per_stall(self):
        records = [MealReferral(CounterListing.parse(offer('a','Shared',25,590,until=12650)),1,( )),
                   MealReferral(CounterListing.parse(offer('b','Shared',25,0,until=21600)),1,( ))]
        stalls = below_safety(records, self.query, RankTuning(0,86400,2,600))
        self.assertEqual(stalls, frozenset({'Shared'}))
