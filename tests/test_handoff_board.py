from mealrelay.domain import VoucherClerk, InputError
from mealrelay.engine import LunchDesk
from mealrelay.handoff_board.service import audit_receipt, operator_copy, replay_summary
from tests.runtime_data import CaseData


class TestWorkflow(CaseData):
    def test_online_and_separate_batch_agree(self):  # TRAP-53
        primary = self.desk.decide(self.request,self.actor)
        alternate = {'text':'?', 'context':self.request['context']}
        trial = self.desk.batch([alternate,self.request,alternate],self.actor)
        results = trial['results']
        self.assertEqual(results[1],primary)
        self.assertEqual(results[0],results[2])
        self.assertEqual(trial['reconciliation']['accepted'],3)

    def test_demo_has_exact_primary_work_reference(self):
        observed = self.desk.decide(self.request,self.actor)
        expected = self.demo['expected']
        self.assertEqual(observed['status'],expected['normal'])
        self.assertEqual(observed['items'][0]['id'],expected['first'])
        self.assertTrue(observed['operational_checks'])
        self.assertTrue(observed['audit']['generation_proven'])

    def test_incident_switch_uses_expected_business_outcome(self):
        self.desk.publish(self.demo['incident'])
        result = self.desk.decide(self.request,self.actor)
        self.assertEqual(result['status'],self.demo['expected']['degraded'])
        if result['status']=='manual-review':
            self.assertEqual(result['items'],[])

    def test_identical_work_survives_service_restart(self):
        first = self.desk.decide(self.request,self.actor)
        restart = LunchDesk(self.path,self.desk.clock)
        self.assertEqual(restart.decide(self.request,self.actor),first)
        self.assertEqual(operator_copy(first)['receipt'],first['receipt'])

    def test_distinct_actor_owns_a_distinct_receipt(self):
        first = self.desk.decide(self.request,self.actor)
        other = self.desk.decide(self.request,VoucherClerk('second-person',self.actor.roles,True))
        self.assertNotEqual(first['receipt'],other['receipt'])

    def test_summary_counts_actual_references(self):
        worked = self.desk.decide(self.request,self.actor)
        summary = replay_summary([worked,worked])
        self.assertEqual(summary['selected_rows'],2*len(worked['items']))
        self.assertEqual(summary['manual_decisions'],0)
        self.assertEqual(audit_receipt(worked)['unique_references'],len(worked['items']))
