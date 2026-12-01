from dataclasses import replace
from math import isfinite
from mealrelay.domain import InputError
from mealrelay.lunch_mix.service import explain_order, rank, score_intervals, select_position
from tests.runtime_data import CaseData


class TestOrder(CaseData):
    def test_empty_selection_has_reason_and_metrics(self):
        result = rank(self.query,(),self.source,self.frame)
        self.assertEqual(result.cause,'no-eligible-retrieval')
        self.assertIsNone(score_intervals(result)['gap'])

    def test_rank_floor_never_invents_candidates(self):
        blocked = self.with_state(config={'ranking':{'minimum_score':999}})
        result = rank(self.query,self.offers,self.source,blocked)
        self.assertEqual(result.ranked_counters,())
        self.assertEqual(result.cause,'below-retrieval-floor')
        self.assertEqual(result.meal_summary['evaluated'],len(self.offers))

    def test_position_lookup_uses_selected_keys(self):
        stable = self.choice.ranked_counters[0].record.key
        self.assertEqual(select_position(self.choice,stable),1)
        self.assertIsNone(select_position(self.choice,'missing'))

    def test_single_query_has_bounded_result(self):
        trial = rank(replace(self.query,limit=1),self.offers,self.source,self.frame)
        self.assertEqual(len(trial.ranked_counters),1)
        self.assertTrue(isfinite(trial.ranked_counters[0].score))

    def test_inspection_reconciles_recall_against_rank(self):
        meal_summary = explain_order(self.offers,self.choice,1)
        self.assertEqual(meal_summary['selected'],len(self.choice.ranked_counters))
        self.assertEqual(meal_summary['results'][0]['position'],1)
        self.assertGreater(meal_summary['recall_to_selection'],0)
        possible = {item.record.key for item in self.offers}
        self.assertTrue(all(item.record.key in possible for item in self.choice.ranked_counters))

    def test_invalid_policy_values_fail_clearly(self):
        bad = self.with_state(config={'ranking':{'group_cap':-2}})
        with self.assertRaisesRegex(InputError,'maximum per group'):
            rank(self.query,self.offers,self.source,bad)
