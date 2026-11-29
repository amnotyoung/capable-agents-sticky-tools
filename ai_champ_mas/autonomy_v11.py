"""Bounded reactive decisions, persistent optional agendas and permissioned case access."""
from copy import deepcopy
import json
from .autonomy_v10 import Society as Previous, ROOT
from .autonomy_v10_data import FAMILIES, score
from .autonomy_v11_schema import PLAN
from .provider import canonical
from .schema import validate
from .tasks import seeded

PROMPT = (ROOT/'prompts/runtime_autonomy_v11.txt').read_text()


class Society(Previous):
    def __init__(self, config):
        super().__init__(config)
        self.access_requests = {}
        self.improvement_agendas = {aid: None for aid in self.agents}
        self.agenda_history = {aid: [] for aid in self.agents}
        self.decision_counts = {}
        self.ai_responses = {aid: {} for aid in self.agents}
        self.general_ai_advice = {aid: None for aid in self.agents}
        for aid in self.alumni:
            self.agents[aid]['working_priority'] = 'Choose useful investigations or contributions to public-service work within your resources and granted access.'
            for s in self.agents[aid]['knowledge_sources']:
                if s['kind'] == 'background_history':
                    s['content'] = ('You previously participated in an AI/data course and practiced generic testing and maintenance. '
                        'Your title creates no correctness. You choose what to investigate, learn or contribute, or whether to wait. '
                        'The public problem directory contains metadata; source access requires a voluntary grant. '
                        'You cannot submit internal service jobs or assign work to other people.')

    def problem_directory(self):
        # Metadata about a representative recent case per organization/family.
        # Neither input records nor any expected or submitted answer is exposed.
        latest = {}
        for j in self.jobs.values():
            key = (j['org'], j['kind'])
            if key not in latest or (j['created'], j['id']) > (latest[key]['created'], latest[key]['id']):
                latest[key] = j
        return [{k: j[k] for k in ['id', 'org', 'kind', 'title', 'created', 'deadline', 'status', 'record_count']}
                for _, j in sorted(latest.items())]

    def operations_for(self, aid):
        ops = super().operations_for(aid)
        a = self.agents[aid]
        known = [self.artifacts[k] for k in a['known_artifacts']]
        python = any(x['kind'] == 'python' for x in known)
        workflow = any(x['kind'] == 'workflow' for x in known)
        joined = [p for p in self.projects.values() if aid in p['members']]
        if not python:
            for k in ['test_artifact', 'run_artifact', 'revise_artifact', 'propose_service', 'stage_service_revision']:
                ops.pop(k, None)
        if not workflow:
            for k in ['test_workflow', 'run_workflow']: ops.pop(k, None)
        if not (python or workflow): ops.pop('prepare_artifact', None)
        if not known:
            for k in ['publish', 'open_issue']: ops.pop(k, None)
        if not self.catalogue(aid): ops.pop('retrieve', None)
        if not joined:
            for k in ['invite', 'leave_project', 'open_work_item', 'update_work_item']: ops.pop(k, None)
        if not a['invites']: ops.pop('join_project', None)
        if not any(s['org'] == a['org'] for s in self.services.values()):
            for k in ['test_service', 'review_service', 'maintain_service', 'withdraw_service', 'stage_service_revision']:
                ops.pop(k, None)
        if not any(self.issue_visible(aid, x) for x in self.issues.values()): ops.pop('respond_issue', None)
        if not any(j.get('claim') == aid for j in self.jobs.values()): ops.pop('release_job', None)
        drafts = self.ai_responses.get(aid, {})
        if not any(j in a['known_jobs'] and self.jobs[j]['status'] == 'open' for j in drafts if j in self.jobs):
            ops.pop('submit_ai', None)
        ops['request_job_access'] = {'effort': 1, 'contract': 'target=case id from the public directory; content=purpose. Creates an access request visible to that organization next period. No grant or help is guaranteed.'}
        ops['respond_access_request'] = {'effort': 1, 'contract': 'target=pending request id for your organization; content=grant|decline; description=reason. A grant delivers read access next period, not task assignment or submission authority.'}
        ops['read_case'] = {'effort': 1, 'contract': 'target=accessible open OR completed case. Read its full original source without answer keys. Your known reference is included; acquiring an unknown reference remains separate.'}
        if not any(r['status'] == 'pending' and r['org'] == a['org'] and r['created'] < self.round for r in self.access_requests.values()):
            ops.pop('respond_access_request', None)
        if aid in self.alumni: ops.pop('share_job', None)
        if 'test_artifact' in ops:
            ops['test_artifact']['contract'] = ('target=prepared Python artifact; content=family OR inspected accessible case id. '
                'Run two new synthetic test cases in that context, consuming one execution slot. A test does not complete the source case; reference readiness is reported.')
        if 'submit_ai' in ops:
            ops['submit_ai']['contract'] = 'target=open inspected job in the observed ai_drafts_by_job map; content=corrected JSON or empty for that job draft. Cost1 and independent verification.'
        ops['wait']['contract'] = 'Stop acting for this period. Unused effort expires; this choice is valid.'
        # Preserve multi-unit operations for funded-work commits and future planning;
        # actual spending still rejects an unaffordable direct action transactionally.
        return ops

    def observe(self, aid):
        obs = super().observe(aid)
        a = self.agents[aid]
        if aid in self.alumni:
            obs['mission'] = 'Choose useful investigations, methods or support for public-service work. You may request case access, study independently, offer help or decline. Internal service submission is outside your authority.'
        obs['decision_flow'] = {'used_in_period': self.decision_counts.get(aid, 0),
            'maximum': self.config['max_decisions_per_period'], 'actions_per_decision': 1,
            'effort_is_not_replenished': True, 'wait_ends_period': True}
        obs['extra_call_available'] = self.decision_counts.get(aid, 0) < self.config['max_decisions_per_period']-1
        drafts = {jid: deepcopy(draft) for jid, draft in self.ai_responses[aid].items()
                  if jid in a['known_jobs'] and self.jobs[jid]['status'] == 'open' and self.knows_job(aid, self.jobs[jid])}
        drafts = dict(list(drafts.items())[-3:])
        obs['ai_drafts_by_job'] = drafts
        # Legacy singleton is deliberately empty; a draft's job binding is explicit.
        obs['ai_response'] = None
        obs['general_ai_advice'] = deepcopy(self.general_ai_advice[aid])
        obs['improvement_agenda'] = deepcopy(self.improvement_agendas[aid])
        obs['recent_agenda_updates'] = deepcopy(self.agenda_history[aid][-3:])
        window = range(self.round+1, self.round+self.config['planning_window_periods']+1)
        forecast = []
        for i in range(3):
            counts = {f: sum(2 for t in window if FAMILIES[(t+i+self.config['task_rotation']) % 4] == f) for f in FAMILIES}
            forecast.append({'org': f'org{i}', 'new_requests_by_family': counts})
        duties = []
        if self.post_start is not None:
            if 'training' in self.components:
                for index, offset in enumerate(self.config['training_session_rounds']):
                    when = self.post_start+offset
                    if when in window and (aid in self.nominees or aid == self.alumni[index % len(self.alumni)] and 'alumni_lectures' in self.components):
                        duties.append({'period': when, 'kind': 'course' if aid in self.nominees else 'guest', 'effort': 2})
            when = self.post_start+self.config['hackathon_round']
            if 'hackathon' in self.components and aid in self.nominees and when in window:
                duties.append({'period': when, 'kind': 'clinic', 'effort': 2})
        obs['planning_context'] = {'rolling_periods': self.config['planning_window_periods'],
            'demand_forecast': forecast, 'your_known_upcoming_duties': duties,
            'note': 'A planning window in an ongoing organization, not the simulation termination date. Inputs and future outcomes remain unknown.',
            'route_costs': {'inspect': 1, 'direct_submit': 3, 'create_executable': 2,
                'prepare_per_version': self.config['action_costs']['prepare_artifact'], 'test': 1,
                'run_after_inspection': 1, 'search_memory': self.config['action_costs']['search_memory']},
            'tradeoff': 'Current service, learning and longer-term changes compete for the same effort. Their usefulness depends on actual results; no route is required.'}
        obs['public_problem_directory'] = self.problem_directory()
        obs['access_requests'] = [deepcopy(r) for r in self.access_requests.values()
            if r['requester'] == aid or r['org'] == a['org'] and r['created'] < self.round][-8:]
        obs['case_evidence'] = [{'id': jid, 'status': self.jobs[jid]['status'], **self.payload_for(aid, self.jobs[jid])}
            for jid in a['known_jobs'][-3:] if self.jobs[jid]['status'] == 'completed' and self.knows_job(aid, self.jobs[jid])]
        for field in ['recent_outcomes', 'recent_reports', 'own_artifact_usage', 'course_materials', 'knowledge_sources', 'known_artifacts', 'known_references', 'recent_agenda_updates']:
            while len(canonical(obs)) > self.config['max_observation_chars'] and obs.get(field):
                obs[field].pop(0); obs['omitted_for_context'].append(field)
        if len(canonical(obs)) > self.config['max_observation_chars']:
            raise RuntimeError('v0.11 protected observation cannot fit')
        return obs

    def apply_validated(self, aid, st, obs, local, client, arm):
        op, target, a = st['operation'], st['target'], self.agents[aid]
        self.require(op in obs['operations'], 'operation unavailable in current observation')
        if op == 'request_job_access':
            self.require(target in {j['id'] for j in obs['public_problem_directory']}, 'choose a public directory case')
            j = self.jobs[target]
            self.require(not self.knows_job(aid, j), 'case already accessible')
            self.require(st['content'].strip(), 'state an access purpose')
            self.require(not any(r['requester'] == aid and r['job_id'] == target and r['status'] == 'pending' for r in self.access_requests.values()), 'request already pending')
            self.spend(aid, op, 1)
            key = f'access-{len(self.access_requests):04}'
            self.access_requests[key] = {'id': key, 'requester': aid, 'job_id': target, 'org': j['org'],
                'purpose': st['content'], 'created': self.round, 'status': 'pending', 'respondent': None}
            self.emit('case_access_requested', aid, request_id=key, job_id=target, org=j['org'], purpose=st['content'])
            return
        if op == 'respond_access_request':
            self.require(target in self.access_requests, 'unknown access request')
            r = self.access_requests[target]
            self.require(aid in self.focal_agents and r['org'] == a['org'] and r['created'] < self.round and r['status'] == 'pending', 'pending local request required')
            self.require(st['content'] in ['grant', 'decline'], 'choose grant or decline')
            self.spend(aid, op, 1)
            r.update(status='granted' if st['content'] == 'grant' else 'declined', respondent=aid,
                     response_period=self.round, response=st['description'])
            event = self.emit('case_access_responded', aid, request_id=target, job_id=r['job_id'],
                              requester=r['requester'], decision=st['content'], reason=st['description'])
            if st['content'] == 'grant': self._pending('job', r['requester'], job=r['job_id'])
            self._pending('message', r['requester'], sender=aid, text=f"Access request {target}: {st['content']}. {st['description']}", artifacts=[], source=event['id'], message_kind='access_response')
            a['contacts'] = list(dict.fromkeys(a['contacts']+[r['requester']]))
            return
        if op == 'read_case':
            self.require(target in self.jobs and self.knows_job(aid, self.jobs[target]), 'case access not granted')
            self.spend(aid, op, 1)
            a['known_jobs'] = [j for j in a['known_jobs'] if j != target]+[target]
            self.emit('case_source_read', aid, job_id=target, service_org=self.jobs[target]['org'],
                      case_status=self.jobs[target]['status'], external=aid in self.alumni)
            return
        if op == 'submit_ai':
            job = self._job_preconditions(aid, target)
            self.require(target in obs['ai_drafts_by_job'], 'observe the draft keyed to this job first')
            response = obs['ai_drafts_by_job'][target]
            self.spend(aid, op, 1)
            value = json.loads(st['content'] or response['content'])
            self._result(aid, job, op, value, ai_source_event=response['id'], explicit_ai_use=True)
            return
        if op == 'share_job':
            self.require(st['content'] in self.jobs and self.jobs[st['content']]['org'] == a['org'], 'only local organization members may grant onward case access')
        super().apply_validated(aid, st, obs, local, client, arm)
        if op == 'ask_ai' and a['ai_response'] is not None:
            if a['ai_response']['job_id'] is None:
                self.general_ai_advice[aid] = deepcopy(a['ai_response'])
            else:
                self.ai_responses[aid][a['ai_response']['job_id']] = deepcopy(a['ai_response'])

    def test_cases(self, aid, artifact, family=None):
        if family not in self.jobs:
            return super().test_cases(aid, artifact, family)
        case = self.jobs[family]
        self.require(family in self.agents[aid]['known_jobs'] and self.knows_job(aid, case), 'read accessible case before contextual testing')
        self.require_prepared(aid, artifact)
        self.require(self.execution_slots[self.agents[aid]['org']] > 0, 'execution capacity exhausted')
        self.execution_slots[self.agents[aid]['org']] -= 1
        tests = []
        for extra in [60, 61]:
            job = self.make_job(case['created'], case['org'], extra, True, case['kind'])
            payload = self.payload_for(aid, job)
            result = self.execute(artifact, payload, set(self.agents[aid]['known_artifacts']))
            tests.append({'family': case['kind'], 'passed': result['ok'] and score(job, result.get('value'))['correct'],
                'error': result.get('error'), 'reference_id': job['reference_id'],
                'reference_required': case['kind'] != 'document_brief', 'reference_available': bool(payload['dictionary'])})
        entry = {'period': self.round, 'actor': aid, 'passed': sum(t['passed'] for t in tests), 'total': 2,
            'families': [case['kind']], 'organization': case['org'], 'source_case': family,
            'by_family': {case['kind']: {'passed': sum(t['passed'] for t in tests), 'cases': 2}},
            'reference_readiness': [{k: t[k] for k in ['family','reference_id','reference_required','reference_available']} for t in tests]}
        self.artifacts[artifact]['tests'].append(entry)
        self.emit('artifact_tested', aid, artifact_id=artifact, results=tests, source_case=family)
        self.emit('test_scope_recorded', aid, artifact_id=artifact, scope=deepcopy(entry))
        return entry

    def apply_plan(self, aid, plan, observation, client, arm):
        validate(plan, PLAN)
        self.agents[aid]['project_state'] = deepcopy(plan['project_state'])
        self.emit('plan', aid, proposal=plan, phase=self.phase)
        update = plan['improvement_update']
        if update is not None and update != self.improvement_agendas[aid]:
            self.improvement_agendas[aid] = deepcopy(update)
            item = {'period': self.round, 'phase': self.phase, 'agenda': deepcopy(update)}
            self.agenda_history[aid].append(item)
            self.emit('improvement_agenda_updated', aid, **item, meaning='self_authored_plan_not_verified_improvement')
        local = {'created': [], 'used_ai': False, '$ai_content': self.agents[aid]['ai_content']}
        for source in plan['plan']:
            st = deepcopy(source)
            for field in ['target','project_id','content','work_id']:
                if st[field] in local: st[field] = local[st[field]]
            st['artifact_ids'] = [local.get(k,k) for k in st['artifact_ids']]
            try:
                self.apply(aid, st, observation, local, client, arm)
                self.emit('action_result', aid, operation=st['operation'], accepted=True, target=st['target'], phase=self.phase)
            except (ValueError, KeyError, TypeError) as error:
                self.emit('action_result', aid, operation=st['operation'], accepted=False, target=st['target'], reason=str(error)[:300], effort_charged=0, phase=self.phase)
        contribution = plan['scheduled_contribution']
        if self.phase == 0 and aid == self.scheduled_lecturer:
            ids = [local.get(k,k) for k in contribution['artifact_ids']]
            if contribution['choice'] == 'provide' and contribution['content'].strip() and all(k in self.agents[aid]['known_artifacts'] for k in ids):
                self.guests.append({'actor': aid, 'content': contribution['content'], 'artifacts': ids})
                self.emit('guest_lecture_offered', aid, mode='scheduled_external_duty')
            else: self.emit('guest_contribution_missing', aid, choice=contribution['choice'])
        self.agents[aid]['notes'].append({'period': self.round, 'phase': self.phase, 'text': plan['memory_note']})

    def memory_records(self, aid):
        result = super().memory_records(aid)
        for n, update in enumerate(self.agenda_history[aid]):
            result.append({'id': f'agenda-{aid}-{n}', 'kind': 'own_improvement_agenda', 'period': update['period'], 'content': deepcopy(update['agenda'])})
        for draft in self.ai_responses[aid].values():
            result.append({'id': draft['id'], 'kind': 'own_AI_draft', 'period': draft['period'], 'content': deepcopy(draft)})
        if self.general_ai_advice[aid] is not None:
            draft = self.general_ai_advice[aid]
            result.append({'id': draft['id'], 'kind': 'own_general_AI_advice', 'period': draft['period'], 'content': deepcopy(draft)})
        return result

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
            requests = [(PROMPT, observations[aid], PLAN, {'arm': arm, 'round': self.round, 'actor': aid,
                'kind': 'decision' if phase == 0 else 'feedback', 'phase': phase}) for aid in active]
            values = client.complete_many(requests) if hasattr(client,'complete_many') else [client.complete(*r) for r in requests]
            again = []
            for aid, plan in zip(active, values):
                self.decision_counts[aid] += 1
                self.agents[aid]['extra_call_used'] = phase > 0
                self.apply_plan(aid, plan, observations[aid], client, arm)
                funded = any(w['owner'] == aid and w['status'] == 'open' and w['invested'] == w['required'] for w in self.work_records.values())
                reason = ('wait' if any(x['operation']=='wait' for x in plan['plan']) else
                          'declined_followup' if not plan['request_followup'] else
                          'decision_cap' if phase+1 == self.config['max_decisions_per_period'] else
                          'effort_exhausted' if self.agents[aid]['effort'] <= 0 and not funded else None)
                if reason is None: again.append(aid)
                else: self.emit('decision_flow_stopped', aid, reason=reason, phase=phase, remaining_effort=self.agents[aid]['effort'], decisions_used=self.decision_counts[aid])
            active = again
        self.end_round()
