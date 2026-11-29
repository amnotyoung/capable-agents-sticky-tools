"""Versioned repair of observations, institutional delivery and attribution.

The v0.5 environment remains available for exact replay. All behavioral choices
below come from LLM responses; deterministic fixtures are confined to tests.
"""
from copy import deepcopy
import json

from .autonomy import Society as V05Society, ROOT, InvalidAction
from .autonomy_data import make_request
from .autonomy_v06_schema import PLAN
from .provider import canonical
from .schema import validate
from .tasks import seeded

PROMPT = (ROOT / 'prompts/runtime_autonomy_v06.txt').read_text()
COURSE = json.loads((ROOT / 'prompts/training_v06.txt').read_text())
EXTRA_OPERATIONS = {
    'claim_job': {'effort': 0, 'contract': 'target=open unclaimed job. Reserve it temporarily; no completion or assigned coworker. Other agents see the claim next period.'},
    'release_job': {'effort': 0, 'contract': 'target=job you claimed. Release the reservation.'},
    'contribute_demo': {'effort': 1, 'contract': 'While attending the current clinic, optionally offer known artifact_ids and content describing your evidence or unresolved problem. No team or success is created.'}}


class Society(V05Society):
    def __init__(self, config):
        super().__init__(config)
        self.scheduled_lecturer = None
        self.event_participants = []
        for agent in self.agents.values():
            agent['knowledge_sources'] = []

    def metadata(self, artifact):
        return {**super().metadata(artifact),
                'author_description': artifact.get('description', ''),
                'description_is_unverified': True}

    def remember_source(self, aid, source_id, kind, text, sender=None):
        sources = self.agents[aid]['knowledge_sources']
        if not any(s['source_id'] == source_id for s in sources):
            sources.append({'source_id': source_id, 'kind': kind, 'received_period': self.round,
                            'sender': sender, 'content': text})

    def begin_round(self):
        before = len(self.events)
        super().begin_round()
        self.scheduled_lecturer = None
        self.event_participants = []
        for job in self.jobs.values():
            if job.get('claim') and job['claim_expires'] < self.round:
                self.emit('claim_expired', job['claim'], job_id=job['id'])
                job['claim'] = None
        for k in range(1, self.config['jobs_per_org_period']):
            for o in range(self.config['organizations']):
                job = make_request(self.config['seed'] + 101*k, self.round, f'org{o}')
                job['id'] += f'-extra{k}'
                self.jobs[job['id']] = job
                self.emit('service_request_arrived', None, job_id=job['id'], org=job['org'])
        for event in self.events[before:]:
            if event['kind'] == 'message_received':
                self.remember_source(event['actor'], event['id'], event['message_kind'],
                                     event['text'], event['sender'])
        session = self.session()
        if session is not None:
            # Provision and enrolled attendance are the intervention; learning,
            # adoption and subsequent social behavior are not imposed.
            for aid in self.nominees:
                agent = self.agents[aid]
                agent['reserved'] = 0
                agent['effort'] -= 2
                agent['sessions'].append(session)
                self.attendees.append(aid)
                self.emit('effort_spent', aid, operation='scheduled_training', units=2)
                self.emit('training_attended', aid, session=session, mode='scheduled_enrollment')
                source = self.emit('instruction_received', aid, session=session,
                                   title=COURSE[session]['title'], content=COURSE[session]['content'])
                self.remember_source(aid, source['id'], 'course', COURSE[session]['content'])
            if self.feature('alumni_lectures'):
                self.scheduled_lecturer = self.alumni[session % len(self.alumni)]
                self.agents[self.scheduled_lecturer]['effort'] -= 2
                self.emit('effort_spent', self.scheduled_lecturer, operation='scheduled_guest_duty', units=2)
                self.emit('guest_duty_assigned', self.scheduled_lecturer, session=session,
                          recipients=list(self.attendees))
        if self.feature('hackathon') and self.round-self.post_start == self.config['hackathon_round']:
            self.event_participants = list(self.nominees)
            for aid in self.event_participants:
                self.agents[aid]['effort'] -= 2
                self.emit('effort_spent', aid, operation='scheduled_clinic', units=2)
                self.hackathon.append({'actor': aid, 'artifacts': []})
                self.emit('hackathon_applied', aid, mode='scheduled_course_clinic')

    def observe(self, aid):
        observation = super().observe(aid)
        agent = self.agents[aid]
        operations = observation['operations']
        operations.pop('attend_training', None)
        operations.pop('give_guest_lecture', None)
        operations.update(deepcopy(EXTRA_OPERATIONS))
        if aid in self.event_participants:
            operations.pop('join_hackathon', None)
        if not (self.feature('hackathon') and self.round-self.post_start == self.config['hackathon_round']):
            operations.pop('contribute_demo')
        for job in observation['organization_queue']:
            actual = self.jobs[job['id']]
            job.update(claim=actual.get('claim'), claim_expires=actual.get('claim_expires'))
        active = [j for j in agent['known_jobs'] if self.jobs[j]['status'] == 'open'][-3:]
        observation['inspected_payloads'] = [
            {'id': j, 'status': self.jobs[j]['status'], 'claim': self.jobs[j].get('claim'),
             **deepcopy(self.jobs[j]['payload'])} for j in active]
        observation['recently_completed_jobs'] = [
            {'id': j['id'], 'status': j['status'], 'completed_by': j.get('completed_by'),
             'completed_period': j.get('completed_period')}
            for j in self.jobs.values() if j['org'] == agent['org'] and j['status'] == 'completed'][-8:]
        observation['resources']['future_demand'] = (
            f"{self.config['jobs_per_org_period']} new organization-level requests per period; "
            'unfinished work persists. Displayed effort is after scheduled duties.')
        observation['course_materials'] = [deepcopy(COURSE[s]) for s in agent['sessions']]
        observation['course'] = ({'session': self.session(), 'received_sessions': agent['sessions'],
            'assignment': 'Scheduled enrolled instruction is delivered; two effort credits already deducted this session.'}
            if 'training' in self.components and aid in self.nominees else None)
        observation['scheduled_lecture'] = ({'recipients': list(self.attendees),
            'topic': COURSE[self.session()]['title'], 'duty_credits_already_deducted': 2,
            'request': 'Author your own concrete contribution, or decline. Do not invent recipient behavior.'}
            if aid == self.scheduled_lecturer else None)
        observation['event'] = ({'agenda': 'Show a chosen problem, partial work or failure; compare methods and optionally arrange future cooperation.',
            'scheduled_participants': self.event_participants, 'capacity': self.config['hackathon_capacity'],
            'your_attendance_scheduled': aid in self.event_participants}
            if self.feature('hackathon') and self.round-self.post_start == self.config['hackathon_round'] else None)
        observation['knowledge_sources'] = deepcopy(agent['knowledge_sources'][-12:])
        observation['knowledge_source_ids'] = [s['source_id'] for s in agent['knowledge_sources']]
        observation['feedback_rule'] = 'Precondition rejections spend zero effort; actually attempted work/test failures spend effort.'
        while len(canonical(observation)) > 43000:
            key = next((k for k in ['recent_outcomes', 'messages', 'known_artifacts',
                'inspected_payloads', 'projects', 'knowledge_sources', 'course_materials'] if observation[k]), None)
            if key is None:
                raise RuntimeError('v0.6 observation cannot fit')
            observation[key].pop(0)
            observation['omitted_for_context'].append(key)
        return observation

    def apply(self, aid, step, obs, local, client, arm):
        # Full state rollback on invalid preconditions, excluding the append-only
        # event history. Provider failures still propagate and preserve the run.
        before = {k: deepcopy(v) for k, v in self.__dict__.items() if k != 'events'}
        count = len(self.events)
        local_before = deepcopy(local)
        try:
            self.apply_validated(aid, step, obs, local, client, arm)
        except (InvalidAction, ValueError, KeyError, TypeError):
            events = self.events[:count]
            self.__dict__.clear()
            self.__dict__.update(before)
            self.events = events
            local.clear()
            local.update(local_before)
            raise
        sources = step.get('knowledge_sources', [])
        if sources:
            available = set(obs['knowledge_source_ids'])
            correct = [e['id'] for e in self.events[count:] if e['kind'] == 'service_result' and e['correct']]
            self.emit('knowledge_attribution', aid, operation=step['operation'],
                      claimed_sources=sources, accessible_sources=[s for s in sources if s in available],
                      unsupported_sources=[s for s in sources if s not in available],
                      successful_service_events=correct, target=step['target'],
                      evidence_level='agent_self_report_not_causal_identification')

    def apply_validated(self, aid, step, obs, local, client, arm):
        op, target = step['operation'], step['target']
        self.require(op in obs['operations'], 'operation unavailable in this decision slot')
        if op in ['submit', 'run_artifact', 'claim_job']:
            self.require(target in self.jobs, 'unknown job identifier')
            job = self.jobs[target]
            self.require(self.knows_job(aid, job), 'job access denied')
            self.require(job['status'] == 'open', 'job already completed; choose from the current open queue')
            self.require(job.get('claim') in [None, aid], 'job reserved by another colleague')
            if op != 'claim_job':
                self.require(target in self.agents[aid]['known_jobs'], 'inspect the job before attempting its output')
        if op == 'claim_job':
            self.jobs[target].update(claim=aid, claim_expires=self.round+self.config['claim_duration_periods']-1)
            self.emit('job_claimed', aid, job_id=target, expires=self.jobs[target]['claim_expires'])
            return
        if op == 'release_job':
            self.require(target in self.jobs and self.jobs[target].get('claim') == aid, 'own active claim required')
            self.jobs[target]['claim'] = None
            self.emit('job_released', aid, job_id=target)
            return
        if op == 'contribute_demo':
            entry = next((e for e in self.hackathon if e['actor'] == aid), None)
            self.require(entry is not None, 'attend the current clinic first')
            self.require(all(a in self.agents[aid]['known_artifacts'] for a in step['artifact_ids']), 'artifact not acquired')
            self.require(self.agents[aid]['effort'] >= 1, 'effort unavailable')
            self.agents[aid]['effort'] -= 1
            entry['artifacts'] = list(dict.fromkeys(entry['artifacts'] + step['artifact_ids']))
            self.emit('effort_spent', aid, operation=op, units=1)
            self.emit('clinic_contribution', aid, content=step['content'], artifact_ids=step['artifact_ids'])
            # Participants receive author-authored content, never a scripted conversation.
            for peer in self.event_participants:
                if peer != aid:
                    self.send(aid, peer, step['content'], step['artifact_ids'], 'clinic_demo')
            return
        if op == 'write_artifact':
            self.require(bool(step.get('description', '').strip()), 'describe the artifact purpose, inputs and limits')
        if op == 'inspect':
            self.require(target in self.jobs and self.jobs[target]['status'] == 'open', 'job is not open; completed evidence is historical')
        count = len(self.events)
        super().apply(aid, step, obs, local, client, arm)
        if op == 'write_artifact':
            key = local['$last_artifact']
            if self.artifacts[key]['owner'] == aid:
                self.artifacts[key]['description'] = step['description']
        for event in self.events[count:]:
            if event['kind'] == 'service_result' and event['correct']:
                self.jobs[event['job_id']].update(completed_by=aid, completed_period=self.round, claim=None)

    def step(self, client, arm):
        self.begin_round()
        order = sorted(self.agents)
        seeded(self.config['seed'], 'schedule', self.round).shuffle(order)
        observations = {aid: self.observe(aid) for aid in order}
        requests = [(PROMPT, observations[aid], PLAN,
                     {'arm': arm, 'round': self.round, 'actor': aid, 'kind': 'decision'}) for aid in order]
        values = client.complete_many(requests) if hasattr(client, 'complete_many') else [client.complete(*r) for r in requests]
        for aid, plan in zip(order, values):
            validate(plan, PLAN)
            self.agents[aid]['project_state'] = deepcopy(plan['project_state'])
            self.emit('plan', aid, proposal=plan)
            local = {'created': [], 'used_ai': False, '$ai_content': self.agents[aid]['ai_content']}
            for source in plan['plan']:
                step = deepcopy(source)
                for field in ['target', 'project_id', 'content']:
                    if step[field] in local:
                        step[field] = local[step[field]]
                step['artifact_ids'] = [local.get(x, x) for x in step['artifact_ids']]
                try:
                    self.apply(aid, step, observations[aid], local, client, arm)
                    self.emit('action_result', aid, operation=step['operation'], accepted=True, target=step['target'])
                except (InvalidAction, ValueError, KeyError, TypeError) as error:
                    self.emit('action_result', aid, operation=step['operation'], accepted=False,
                              target=step['target'], reason=str(error)[:300], effort_charged=0)
            contribution = plan['scheduled_contribution']
            if aid == self.scheduled_lecturer:
                ids = [local.get(x, x) for x in contribution['artifact_ids']]
                valid = (contribution['choice'] == 'provide' and bool(contribution['content'].strip())
                         and all(x in self.agents[aid]['known_artifacts'] for x in ids))
                if valid:
                    self.guests.append({'actor': aid, 'content': contribution['content'], 'artifacts': ids})
                    self.emit('guest_lecture_offered', aid, mode='scheduled_duty')
                else:
                    self.emit('guest_contribution_missing', aid, choice=contribution['choice'], content=contribution['content'])
            elif contribution['choice'] != 'none':
                self.emit('unscheduled_contribution_ignored', aid)
            self.agents[aid]['notes'].append({'period': self.round, 'text': plan['memory_note']})
        self.end_round()
