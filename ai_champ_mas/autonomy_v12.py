"""Minimal-model factorial comparison, preserving v0.11 as cell A."""
from copy import deepcopy
from .autonomy_v11 import Society as Previous, PROMPT, ROOT
from .autonomy_v12_schema import REMOVED, VARIANTS, plan_schema
from .provider import canonical
from .schema import validate
from .tasks import seeded
from .autonomy_v12_readiness import readiness
MINIMAL_PROMPT = (ROOT/'prompts/runtime_autonomy_v12_minimal.txt').read_text()
FEEDBACK_PROMPT = (ROOT/'prompts/runtime_autonomy_v12_feedback.txt').read_text()


def failure_events(events):
    result = []
    for e in events:
        k = e['kind']
        failed = (k == 'action_result' and not e['accepted'] or
                  k == 'service_result' and not e['correct'] or
                  k == 'code_execution' and not e['result']['ok'] or
                  k == 'workflow_execution' and (e['error'] or not e['correct']) or
                  k == 'artifact_tested' and any(not t['passed'] for t in e['results']) or
                  k == 'workflow_tested' and e['result']['passed'] < e['result']['total'])
        if failed: result.append(e['id'])
    return result


class Society(Previous):
    def __init__(self, config):
        super().__init__(config)
        self.acquisition_log = []
        self.acquisition_seen = []
        self.record_acquisitions()

    def record_acquisitions(self):
        for aid in sorted(self.agents):
            for key in self.agents[aid]['known_artifacts']:
                pair = [aid,key]
                art = self.artifacts[key]
                if art['kind'] in ['python','workflow'] and art['owner'] != aid and pair not in self.acquisition_seen:
                    self.acquisition_seen.append(pair)
                    self.acquisition_log.append({'actor':aid,'artifact_id':key,'period':self.round,'owner':art['owner']})

    def _deliver(self, item):
        super()._deliver(item)
        if hasattr(self,'acquisition_log'): self.record_acquisitions()

    @property
    def simplify(self): return VARIANTS[self.config['variant']][0]
    @property
    def feedback(self): return VARIANTS[self.config['variant']][1]
    @property
    def readiness_display(self): return VARIANTS[self.config['variant']][2]

    def prompt(self):
        return (MINIMAL_PROMPT if self.simplify else PROMPT) + ('\n'+FEEDBACK_PROMPT if self.feedback else '')

    def operations_for(self, aid):
        ops = super().operations_for(aid)
        if self.simplify:
            ops = {k:v for k,v in ops.items() if k not in REMOVED}
            ops['search']['contract'] = ops['search']['contract'].replace('artifacts/projects', 'artifacts')
        return ops

    def observe(self, aid):
        obs = super().observe(aid)
        if self.simplify:
            for key in ['projects','project_invitations','project_work_items','support_issues','services','recent_reports']:
                obs.pop(key, None)
            obs['autonomy_boundary'] = 'Choose work, methods and partners within four supplied families. Rules and correctness criteria are fixed. project_state is private task memory.'
        if self.readiness_display:
            obs['readiness'] = readiness(obs)
            # Never remove underlying evidence to fit a display intervention.
            if len(canonical(obs)) > self.config['max_observation_chars']:
                raise RuntimeError('Readiness display exceeds common context cap; evidence not truncated')
        return obs

    def apply_plan(self, aid, plan, observation, client, arm):
        validate(plan, plan_schema(self.simplify))
        return super().apply_plan(aid, plan, observation, client, arm)

    def apply_validated(self, aid, st, obs, local, client, arm):
        if self.simplify:
            self.require(st['operation'] not in REMOVED and st['project_id'] is None, 'module unavailable')
        result = super().apply_validated(aid, st, obs, local, client, arm)
        self.record_acquisitions()
        return result

    def operate_services(self):
        if self.simplify:
            assert not self.services
            return
        return super().operate_services()

    def step(self, client, arm):
        self.begin_round()
        order = sorted(self.agents)
        seeded(self.config['seed'], 'schedule', self.round).shuffle(order)
        self.decision_counts = {aid: 0 for aid in order}
        active = list(order)
        for phase in range(self.config['max_decisions_per_period']):
            if not active: break
            self.phase = phase
            observations = {aid: self.observe(aid) for aid in active}
            for aid in active: self.record_opportunities(aid, observations[aid])
            requests = [(self.prompt(), observations[aid], plan_schema(self.simplify), {'arm': arm, 'round': self.round, 'actor': aid,
                'kind': 'decision' if phase == 0 else 'feedback', 'phase': phase}) for aid in active]
            values = client.complete_many(requests) if hasattr(client,'complete_many') else [client.complete(*r) for r in requests]
            again = []
            for aid, plan in zip(active, values):
                self.decision_counts[aid] += 1
                self.agents[aid]['extra_call_used'] = phase > 0
                before = len(self.events)
                self.apply_plan(aid, plan, observations[aid], client, arm)
                failures = failure_events(self.events[before:])
                funded = any(w['owner'] == aid and w['status'] == 'open' and w['invested'] == w['required'] for w in self.work_records.values())
                reason = ('wait' if any(x['operation']=='wait' for x in plan['plan']) else
                          'empty_plan' if self.feedback and not plan['plan'] else
                          'declined_followup' if not plan['request_followup'] and not (self.feedback and failures) else
                          'decision_cap' if phase+1 == self.config['max_decisions_per_period'] else
                          'effort_exhausted' if self.agents[aid]['effort'] <= 0 and not funded else None)
                if reason is None:
                    again.append(aid)
                    if self.feedback and failures and not plan['request_followup']:
                        self.emit('failure_feedback_enabled', aid, cause_event_ids=failures, phase=phase, remaining_effort=self.agents[aid]['effort'])
                else: self.emit('decision_flow_stopped', aid, reason=reason, phase=phase, remaining_effort=self.agents[aid]['effort'], decisions_used=self.decision_counts[aid])
            active = again
        self.end_round()
