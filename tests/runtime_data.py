from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mealrelay.domain import VoucherClerk, MealShiftView, CounterRevision, canonical
from mealrelay.engine import LunchDesk, fixture_at, sample_actor
from mealrelay.voucher_intake.service import prepare
from mealrelay.counter_feed.service import resolve
from mealrelay.meal_channels.service import retrieve
from mealrelay.stock_withdrawals.service import filter_records
from mealrelay.lunch_mix.service import rank


class CaseData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = Path(__file__).resolve().parents[1] / 'sample_data' / 'counter_offers.json'
        cls.demo = fixture_at(fixture)

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / 'ops.sqlite'
        self.desk = LunchDesk(self.path, lambda:self.demo['clock'])
        self.desk.seed(self.demo)
        self.actor = sample_actor(self.demo)
        self.request = deepcopy(self.demo['request'])
        self.frame, _ = self.desk.store.frame(self.demo['clock'])
        self.query = prepare(self.request,self.actor,self.frame,self.demo['clock'])
        self.source = resolve(self.frame,self.query)
        self.admitted, self.denials = filter_records(self.query,self.source,self.frame)
        self.offers = retrieve(self.query,self.source,self.admitted,self.frame)
        self.choice = rank(self.query,self.offers,self.source,self.frame)

    def with_state(self, **settings):
        original = self.frame
        state = deepcopy(original.data)
        state.update(settings)
        return MealShiftView(CounterRevision(original.service_revision.cursor,original.service_revision.generation,original.service_revision.digest),state)

    def public_json(self, value):
        return canonical(value)
