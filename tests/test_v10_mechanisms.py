from copy import deepcopy
from collections import Counter
import json
from pathlib import Path
import unittest
from ai_champ_mas.autonomy_v10 import Society
from ai_champ_mas.autonomy_v10_data import FAMILIES, reference
from ai_champ_mas.autonomy_v10_runner import validate_config
from ai_champ_mas.provider import canonical, digest
from test_autonomy_v10 import step, plan

ROOT = Path(__file__).resolve().parents[1]


class MechanismTests(unittest.TestCase):
    def setUp(self):
        self.c = json.loads((ROOT/'configs/autonomy_v10_seed101.json').read_text())
        self.w = Society(self.c)

    def act(self, aid, op, **kw):
        local = {'created': [], 'used_ai': False, '$ai_content': None}
        self.w.apply(aid, step(op, **kw), self.w.observe(aid), local, None, 'software-fixture')
        return local

    def test_recurrence_varies_continuity_not_demand_or_family_mix(self):
        populations = []
        for span in [1, 4]:
            w = Society({**self.c, 'recurrence_span': span})
            for _ in range(10):
                w.begin_round(); w.end_round()
            populations.append(w)
        a, b = populations
        self.assertEqual(Counter(j['kind'] for j in a.jobs.values()), Counter(j['kind'] for j in b.jobs.values()))
        self.assertFalse(any('previous_job_id' in j['payload']['source_series'] for j in a.jobs.values()))
        self.assertTrue(any('previous_job_id' in j['payload']['source_series'] for j in b.jobs.values()))
        for j in b.jobs.values():
            self.assertTrue(j['payload']['files'])
            self.assertTrue(j['payload']['source_series']['complete_inputs_provided'])

    def test_sources_change_within_series_without_current_answers(self):
        self.w.begin_round()
        jobs = [j for j in self.w.jobs.values() if j['created'] == 0 and j['org'] == 'org0']
        self.assertEqual(jobs[0]['series_id'], jobs[1]['series_id'])
        self.assertNotEqual(jobs[0]['payload']['files'], jobs[1]['payload']['files'])
        self.assertNotIn('"expected":', canonical(jobs[1]['payload']))

    def test_memory_requires_request_cost_and_only_acquired_records(self):
        self.w.begin_round(); aid = 'org0-s0'; peer = 'org1-s0'
        self.w.agents[peer]['notes'].append({'period': -1, 'text': 'PRIVATE-PEER-SECRET'})
        self.w.agents[aid]['notes'].append({'period': -1, 'text': 'OWN-OLD-FACT'})
        for n in range(6): self.w.agents[aid]['notes'].append({'period': 0, 'text': str(n)})
        before = self.w.observe(aid)
        self.assertNotIn('OWN-OLD-FACT', canonical(before))
        self.assertIsNone(before['memory_search'])
        self.act(aid, 'search_memory', content='OWN-OLD-FACT')
        self.assertEqual(self.w.agents[aid]['effort'], 3)
        obs = self.w.observe(aid)
        self.assertIn('OWN-OLD-FACT', canonical(obs['memory_search']))
        self.act(aid, 'search_memory', content='PRIVATE-PEER-SECRET')
        self.assertEqual(self.w.observe(aid)['memory_search']['records'], [])
        self.assertNotIn('"expected":', canonical(self.w.memory_records(aid)))

    def test_recent_mode_and_voluntary_nonuse_remain_valid(self):
        w = Society({**self.c, 'memory_access': 'recent'})
        w.begin_round(); aid = 'org0-s0'
        self.assertNotIn('search_memory', w.observe(aid)['operations'])
        w.apply_plan(aid, plan([step('wait')]), w.observe(aid), None, 'software-fixture')
        self.assertEqual(w.agents[aid]['effort'], 4)
        self.assertFalse(w.projects or w.artifacts)

    def test_reference_redundancy_preserves_societal_information(self):
        r = Society({**self.c, 'initial_reference_distribution': 'redundant'})
        self.assertEqual(self.w.references, r.references)
        for org in ['org0', 'org1', 'org2']:
            ids = [a for a in self.w.focal_agents if self.w.agents[a]['org'] == org]
            self.assertEqual(sum(bool(self.w.agents[a]['reference_ids']) for a in ids), 1)
            self.assertTrue(all(r.agents[a]['reference_ids'] for a in ids))

    def test_changed_reference_cost_and_split_funding_conserve_time(self):
        self.c['action_costs']['read_reference'] = 3
        self.w = Society(self.c); self.w.begin_round()
        aid = next(a for a in self.w.focal_agents if self.w.agents[a]['org'] == 'org0' and not self.w.agents[a]['reference_ids'])
        rid = reference('org0', 0)['id']
        self.assertEqual(self.w.observe(aid)['operations']['read_reference']['effort'], 3)
        key = self.act(aid, 'invest_work', draft_operation='read_reference', target=rid, effort_units='3')['$last_work']
        self.assertEqual(self.w.work_records[key]['required'], 3)
        self.act(aid, 'finish_work', target=key)
        self.assertEqual(self.w.agents[aid]['effort'], 1)
        self.assertEqual(len([x for x in self.w.pending if x['recipient'] == aid and x['type'] == 'reference']), 1)

    def test_contact_timing_keeps_duty_totals(self):
        totals = []
        for schedule in [[0, 2, 4, 6], [0, 1, 2, 3]]:
            w = Society({**self.c, 'training_session_rounds': schedule}).branch(True)
            for _ in range(10): w.begin_round(); w.end_round()
            totals.append(sum(e['units'] for e in w.events if e['kind'] == 'effort_spent' and e['operation'].startswith('scheduled_')))
        self.assertEqual(totals, [38, 38])

    def test_opportunities_distinguish_no_artifact_from_unknown_use(self):
        self.w.begin_round(); aid, peer = 'org0-s0', 'org0-s1'
        self.w.record_opportunities(aid, self.w.observe(aid))
        self.assertEqual(self.w.events[-1]['discoverable_other_executable'], [])
        key = self.act(peer, 'write_artifact', artifact_kind='workflow', content='Check inputs.', description='Fixture checklist')['$last_artifact']
        self.act(peer, 'publish', target=key, scope='organization')
        self.w.end_round(); self.w.begin_round()
        self.w.record_opportunities(aid, self.w.observe(aid))
        e = self.w.events[-1]
        self.assertIn(key, e['discoverable_other_executable'])
        self.assertNotIn(key, e['acquired_other_executable'])
        self.assertEqual(e['recorded_test_support_with_inputs'], [])

    def test_environment_controls_do_not_change_N_I_workloads(self):
        self.w.begin_round(); n, i = self.w.branch(False), self.w.branch(True)
        for _ in range(5): n.begin_round(); i.begin_round()
        self.assertEqual({k: j['payload'] for k, j in n.jobs.items()}, {k: j['payload'] for k, j in i.jobs.items()})

    def test_configuration_rejects_free_and_unknown_actions(self):
        for key, value in [('recurrence_span', 0), ('memory_access', 'persuasive')]:
            with self.assertRaises(ValueError): validate_config({**self.c, key: value})
        self.c['action_costs']['prepare_artifact'] = 0
        with self.assertRaises(ValueError): validate_config(self.c)


if __name__ == '__main__': unittest.main()
