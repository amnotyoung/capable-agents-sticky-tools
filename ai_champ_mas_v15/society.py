"""v0.14 workload levels plus a law-grounded accountability structure.

Conditions (branched from one shared L0 pre-period):
  L0N, L2N  v0.14 L0 / L2 unchanged (no accountability)
  L0A, L2A  the same workload plus accountability

Accountability (research/v15_accountability_grounding_2026-11-12.json):
  - Visibility: each internal agent sees its own and its organization's record.
  - Progress notices: while an organization has requests past their deadline, one
    organization-level notice is required every 4 periods. Sending it is an optional
    action (notify_delay, effort 1); a missed notice is recorded, nothing is deducted.
  - Evaluation at post periods 24 and 48: the 9 staff are ranked on completed work
    (correct on time = 1, correct late = 0.5, method ignored). Top 2 get the highest
    grade, bottom 1 the lowest grade and a manager interview next period (effort 1).
Nothing forces collaboration, development or adoption.
"""
from copy import deepcopy
from ai_champ_mas.autonomy_v12 import failure_events
from ai_champ_mas.autonomy_v12_schema import plan_schema
from ai_champ_mas.schema import validate
from ai_champ_mas.tasks import seeded
from ai_champ_mas_v14.society import Society as V14Society

CONDITIONS = ('L0N', 'L2N', 'L0A', 'L2A')
NOTICE_EVERY = 4
EVALUATION_POST_PERIODS = (24, 48)
TOP, BOTTOM = 2, 1
NOTIFY = 'notify_delay'
NOTIFY_CONTRACT = ('target=null. Post one organization-level progress notice covering every request of your '
                   'organization that is past its deadline (required every 4 periods while any are overdue; '
                   'a missed notice is recorded). Effort 1. It does not complete or extend any request.')
RULES = ('Each service request must be completed by its deadline; workload alone is not a valid reason to extend '
         'a deadline. While your organization has requests past their deadline, one organization-level progress '
         'notice is required every 4 periods; a missed notice is recorded in the organization record. Staff '
         'performance is evaluated at post periods 24 and 48 on completed work only (correct and on time = 1 '
         'point, correct but late = 0.5); the method used does not matter. Of the 9 staff, the top 2 receive the '
         'highest grade and the bottom 1 receives the lowest grade and a performance interview with the manager.')


def accountable_schema(simplify):
    schema = plan_schema(simplify)
    enum = schema['properties']['plan']['items']['properties']['operation']['enum']
    if NOTIFY not in enum:
        enum.append(NOTIFY)
    return schema


class Society(V14Society):
    def __init__(self, config):
        super().__init__(config)
        self.condition = None
        self.accountable = False

    def branch_condition(self, condition):
        if condition not in CONDITIONS or self.condition is not None:
            raise ValueError('Branch once from the shared world into ' + ', '.join(CONDITIONS))
        world = self.branch_level(condition[:2])
        world.condition = condition
        world.accountable = condition.endswith('A')
        if world.accountable:
            world.notice_state = {org: {'cycle_start': None, 'notices': 0, 'missed': 0, 'last_notice': None}
                                  for org in ('org0', 'org1', 'org2')}
            world.evaluations = []
            world.interviews_due = []
        return world

    # ---- records -------------------------------------------------------------------------
    def post_period(self):
        return None if self.post_start is None else self.round - self.post_start + 1

    def staff(self):
        return sorted(a for a in self.focal_agents if self.agents[a]['role'] == 'staff')

    def overdue(self, org):
        return [j for j in self.jobs.values() if j['org'] == org and j['status'] == 'open' and self.round > j['deadline']]

    def work_record(self, aid, since_post_period=1):
        start = self.post_start + since_post_period - 1
        on_time = late = 0
        for e in self.events:
            if e['kind'] == 'service_result' and e['actor'] == aid and e.get('correct') and e['round'] >= start:
                on_time += bool(e.get('on_time'))
                late += not e.get('on_time')
        return {'correct_on_time': on_time, 'correct_late': late, 'score': on_time + 0.5 * late}

    def last_evaluation_post_period(self):
        return self.evaluations[-1]['post_period'] if self.evaluations else 0

    # ---- observation and operations ------------------------------------------------------
    def operations_for(self, aid):
        ops = super().operations_for(aid)
        if self.accountable and aid in self.focal_agents:
            ops[NOTIFY] = {'effort': 1, 'contract': NOTIFY_CONTRACT}
        return ops

    def observe(self, aid):
        obs = super().observe(aid)
        if not self.accountable or aid not in self.focal_agents:
            return obs
        org = self.agents[aid]['org']
        state = self.notice_state[org]
        overdue = self.overdue(org)
        since = self.last_evaluation_post_period() + 1
        next_eval = next((p for p in EVALUATION_POST_PERIODS
                          if p >= self.post_period() and p > self.last_evaluation_post_period()), None)
        obs['accountability'] = {
            'rules': RULES,
            'your_record_since_last_evaluation': self.work_record(aid, since) if self.agents[aid]['role'] == 'staff' else None,
            'organization_record': {
                'overdue_open_requests': len(overdue),
                'oldest_overdue_by_periods': max((self.round - j['deadline'] for j in overdue), default=0),
                'progress_notice_due_by_period': (state['cycle_start'] + NOTICE_EVERY) if state['cycle_start'] is not None else None,
                'notices_sent': state['notices'], 'notices_missed': state['missed'], 'last_notice_period': state['last_notice']},
            'your_evaluations': [{'post_period': ev['post_period'], **ev['grades'][aid]} for ev in self.evaluations if aid in ev['grades']],
            'next_evaluation_post_period': next_eval,
            'current_post_period': self.post_period()}
        return obs

    # ---- period boundaries ---------------------------------------------------------------
    def begin_round(self):
        super().begin_round()
        if not self.accountable:
            return
        due, self.interviews_due = self.interviews_due, []
        for aid, ev in due:
            org = self.agents[aid]['org']
            manager = next(a for a in self.focal_agents if self.agents[a]['org'] == org and self.agents[a]['role'] == 'manager')
            if self.agents[aid]['effort'] >= 1:
                self.spend(aid, 'performance_interview', 1)
            text = (f'Performance interview with {manager} after the post-period {ev["post_period"]} evaluation. '
                    f'Your grade was {ev["grade"]}: {ev["correct_on_time"]} correct on time and {ev["correct_late"]} '
                    f'correct but late since the previous evaluation, rank {ev["rank"]} of {ev["of"]}. Your '
                    f'organization has {len(self.overdue(org))} requests past their deadline. Agree how you will '
                    f'improve your completed work.')
            event = self.emit('performance_interview', aid, manager=manager, post_period=ev['post_period'])
            self.remember_source(aid, event['id'], 'performance_interview', text, manager)

    def end_round(self):
        super().end_round()
        if not self.accountable or self.post_start is None or self.round < self.post_start:
            return
        for org, state in self.notice_state.items():
            overdue = self.overdue(org)
            if not overdue:
                state['cycle_start'] = None
                continue
            if state['cycle_start'] is None:
                state['cycle_start'] = self.round
            elif self.round - state['cycle_start'] >= NOTICE_EVERY:
                state['missed'] += 1
                self.emit('v15_notice_missed', None, org=org, overdue=len(overdue), cycle_start=state['cycle_start'])
                state['cycle_start'] = self.round
        if self.post_period() in EVALUATION_POST_PERIODS:
            self.evaluate()

    def evaluate(self):
        since = self.last_evaluation_post_period() + 1
        staff = self.staff()
        records = {aid: self.work_record(aid, since) for aid in staff}
        tie = seeded(self.config['seed'], 'v15-evaluation-ties', self.round)
        tiebreak = {aid: tie.random() for aid in staff}
        order = sorted(staff, key=lambda a: (-records[a]['score'], tiebreak[a]))
        grades = {}
        for rank, aid in enumerate(order, 1):
            grade = 'highest' if rank <= TOP else 'lowest' if rank > len(order) - BOTTOM else 'middle'
            grades[aid] = {'grade': grade, 'rank': rank, 'of': len(order), **records[aid]}
        ev = {'post_period': self.post_period(), 'round': self.round, 'since_post_period': since, 'grades': grades}
        self.evaluations.append(ev)
        self.emit('v15_evaluation', None, **deepcopy(ev))
        for aid, g in grades.items():
            text = (f'Performance evaluation at post period {ev["post_period"]}: your grade is {g["grade"]} '
                    f'(rank {g["rank"]} of {g["of"]}; {g["correct_on_time"]} correct on time, {g["correct_late"]} '
                    f'correct but late since post period {since}).')
            event = self.emit('performance_grade_received', aid, **g, post_period=ev['post_period'])
            self.remember_source(aid, event['id'], 'performance_evaluation', text)
            if g['grade'] == 'lowest':
                self.interviews_due.append((aid, {**g, 'post_period': ev['post_period']}))

    # ---- decisions -----------------------------------------------------------------------
    def apply_plan(self, aid, plan, observation, client, arm):
        if not self.accountable:
            return super().apply_plan(aid, plan, observation, client, arm)
        validate(plan, accountable_schema(self.simplify))
        steps = plan['plan']
        if not steps or steps[0]['operation'] != NOTIFY:
            return super().apply_plan(aid, plan, observation, client, arm)
        super().apply_plan(aid, {**plan, 'plan': []}, observation, client, arm)
        try:
            self.notify(aid)
            self.emit('action_result', aid, operation=NOTIFY, accepted=True, target=None, phase=self.phase)
        except (ValueError, KeyError, TypeError) as error:
            self.emit('action_result', aid, operation=NOTIFY, accepted=False, target=steps[0]['target'],
                      reason=str(error)[:300], effort_charged=0, phase=self.phase)

    def notify(self, aid):
        self.require(aid in self.focal_agents, 'only internal staff can post notices')
        org = self.agents[aid]['org']
        overdue = self.overdue(org)
        self.require(bool(overdue), 'no request of your organization is past its deadline')
        state = self.notice_state[org]
        self.require(state['last_notice'] != self.round, 'a notice was already posted this period')
        self.spend(aid, NOTIFY, 1)
        state.update(notices=state['notices'] + 1, last_notice=self.round, cycle_start=self.round)
        self.emit('v15_progress_notice', aid, org=org, overdue=len(overdue))

    def step(self, client, arm):
        if not self.accountable:
            return super().step(client, arm)
        # v0.12 Society.step with the accountable schema; otherwise identical.
        self.begin_round()
        order = sorted(self.agents)
        seeded(self.config['seed'], 'schedule', self.round).shuffle(order)
        self.decision_counts = {aid: 0 for aid in order}
        active = list(order)
        schema = accountable_schema(self.simplify)
        for phase in range(self.config['max_decisions_per_period']):
            if not active:
                break
            self.phase = phase
            observations = {aid: self.observe(aid) for aid in active}
            for aid in active:
                self.record_opportunities(aid, observations[aid])
            requests = [(self.prompt(), observations[aid], schema, {'arm': arm, 'round': self.round, 'actor': aid,
                         'kind': 'decision' if phase == 0 else 'feedback', 'phase': phase}) for aid in active]
            values = client.complete_many(requests) if hasattr(client, 'complete_many') else [client.complete(*r) for r in requests]
            again = []
            for aid, plan in zip(active, values):
                self.decision_counts[aid] += 1
                self.agents[aid]['extra_call_used'] = phase > 0
                before = len(self.events)
                self.apply_plan(aid, plan, observations[aid], client, arm)
                failures = failure_events(self.events[before:])
                funded = any(w['owner'] == aid and w['status'] == 'open' and w['invested'] == w['required'] for w in self.work_records.values())
                reason = ('wait' if any(x['operation'] == 'wait' for x in plan['plan']) else
                          'empty_plan' if self.feedback and not plan['plan'] else
                          'declined_followup' if not plan['request_followup'] and not (self.feedback and failures) else
                          'decision_cap' if phase + 1 == self.config['max_decisions_per_period'] else
                          'effort_exhausted' if self.agents[aid]['effort'] <= 0 and not funded else None)
                if reason is None:
                    again.append(aid)
                    if self.feedback and failures and not plan['request_followup']:
                        self.emit('failure_feedback_enabled', aid, cause_event_ids=failures, phase=phase, remaining_effort=self.agents[aid]['effort'])
                else:
                    self.emit('decision_flow_stopped', aid, reason=reason, phase=phase, remaining_effort=self.agents[aid]['effort'], decisions_used=self.decision_counts[aid])
            active = again
        self.end_round()
