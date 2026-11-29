"""v0.10: heterogeneous entry states, external alumni and autonomous work routes."""
from collections import Counter
from copy import deepcopy
import json
import re

from .autonomy import COST, CATALOGUE
from .autonomy_v06 import COURSE, EXTRA_OPERATIONS
from .autonomy_v07 import OPERATIONS
from .autonomy_v08 import Society as Previous, CONTRACTS, edit_content, ROOT
from .autonomy_v10_data import FAMILIES, MISSIONS, make_request, reference, score
from .autonomy_v10_schema import PLAN, AI_OUTPUT
from .provider import canonical, digest
from .schema import validate
from .tasks import seeded

PROMPT = (ROOT / 'prompts/runtime_autonomy_v10.txt').read_text()
NEW_CONTRACTS = {
    'request_sandbox': (1, 'Request your own ordinary execution environment; ready after the displayed institutional delay. Does not prepare artifacts or make them correct.'),
    'discover_contact': (1, 'target=person in the public external-alumni directory. Obtain a contact address; no help or adoption is guaranteed.'),
    'study_material': (1, 'target=material id in the common learning catalogue. Read it now; no score, certificate or capability multiplier.'),
    'invest_work': (None, 'draft_operation=submit|write_artifact|read_reference|revise_artifact; target and artifact fields identify the eventual action. work_id=null starts $last_work, otherwise continues your record. content=concrete draft, effort_units=1..3. Funding is bounded by the original total cost; finish_work commits separately.'),
    'finish_work': (0, 'target=your fully funded work id; content optionally replaces the draft. Commit its original action with no extra time. Input/target/kind/dependencies stay fixed. An actual attempted failure consumes the record.'),
    'discard_work': (0, 'target=your work id. Abandon it; previously invested time is not refunded.'),
    'read_work': (1, 'target=your open work id. Bring its full saved draft into the next observation. Older records are otherwise shown as metadata; no time is refunded.'),
    'run_workflow': (1, 'target=inspected open job, artifact_ids=[acquired prepared workflow]. Uses the separate one-AI-tool allowance and actually verifies its returned JSON on this job.'),
    'test_workflow': (1, 'target=acquired prepared workflow, content=one service family. Uses one AI-tool call for a distinct local test case; no current job completion and no expected answer disclosed.'),
    'submit_ai': (1, 'target=inspected open job matching your OBSERVED ai_response. content=corrected JSON or empty to submit its draft. Review it first; exact output verification determines completion.'),
}
EXTERNAL_DISALLOWED = {
    'submit', 'submit_ai', 'run_artifact', 'run_workflow', 'claim_job', 'release_job',
    'allocate', 'propose_service', 'test_service', 'review_service', 'maintain_service',
    'withdraw_service', 'stage_service_revision', 'request_certification', 'join_hackathon',
}
TOOL_SYSTEM = ('Assist a synthetic employee using only the supplied evidence and instructions. '
               'Do not invent verified outcomes. If an answer is requested, return the required JSON '
               'as the content string without Markdown fences. If Python is requested, return code '
               'without fences. The outer response must match the supplied schema.')


class Society(Previous):
    def __init__(self, config):
        super().__init__(config)
        self.events = []
        self.focal_agents = sorted(self.agents)
        self.organizations = {f'org{i}': {'readiness': name,
                'sandbox_delay': i, 'support_delay': i+1,
                'catalogue': ['complete', 'partial', 'fragmented'][i]}
            for i, name in enumerate(['good', 'ordinary', 'insufficient'])}
        self.work_records = {}
        self.ai_responses = {}
        self.period_openings = {}
        self.memory_results = {}
        self.initialization_record = {'source': config['initialization_source'],
            'claims': 'Synthetic marginal matching; no observed personal skill scores.',
            'unobserved_overlap': config['exposure_training_overlap']}
        ids = list(self.focal_agents)
        seeded(config['seed'], 'v09-personal-histories').shuffle(ids)
        experienced = set(ids[:8])
        overlap = config['exposure_training_overlap']
        trained = set(ids[:overlap] + ids[8:8+5-overlap])
        coding = set(seeded(config['seed'], 'v09-coding-history').sample(ids, config['coding_history_people']))
        for aid, a in self.agents.items():
            a.update(prior_certification_year=None,
                     experience={'genai_work_exposure': aid in experienced,
                                 'ai_training_history': aid in trained,
                                 'coding_practice_history': aid in coding,
                                 'maintenance_history': False},
                     sandbox_ready_at=None, ai_tool_used=False, ai_response=None, work_focus=None)
            a['reference_ids'] = []
            a['knowledge_sources'] = []
            history = ('You have used a general AI assistant for occasional search or drafting. ' if aid in experienced
                       else 'You have no recorded prior work use of generative AI. ')
            history += ('You previously attended a general AI-tool course, not Champion certification. ' if aid in trained
                        else 'You have no recorded AI-tool course attendance. ')
            history += ('You practiced basic Python on unrelated example files; no operational agency tool was created.'
                        if aid in coding else 'No prior coding practice is recorded; you may still try or seek assistance.')
            self.remember_source(aid, 'history-'+aid, 'background_history', history)
        self.alumni = []
        for i in range(config['external_mentors']):
            aid, org = f'mentor-{i}', f'external{i}'
            template = deepcopy(self.agents[self.focal_agents[0]])
            template.update(id=aid, org=org, role='external_alumnus', prior_certification_year=2025,
                contacts=[], known_jobs=[], known_artifacts=[], invites=[], messages=[], notes=[],
                project_state={}, sessions=[], certification_requested=False, effort=0, reserved=0,
                ai_content=None, knowledge_sources=[], reference_ids=[], prepared_artifacts=[], code_focus=None,
                working_priority='Maintain useful general technical notes and respond to requests when worthwhile.',
                experience={'genai_work_exposure': True, 'ai_training_history': True,
                            'coding_practice_history': True, 'maintenance_history': True},
                sandbox_ready_at=0, ai_tool_used=False, ai_response=None, work_focus=None)
            self.agents[aid] = template
            self.organizations[org] = {'readiness': 'external_support', 'sandbox_delay': 0,
                                      'support_delay': 1, 'catalogue': 'complete'}
            self.alumni.append(aid)
            self.remember_source(aid, 'history-'+aid, 'background_history',
                'You previously participated in an AI/data course and practiced generic tool testing and '
                'maintenance. Your title creates no correctness. You have no focal agency job records or solutions. '
                'You may maintain your own notes, answer a request, offer a lecture when assigned, or decline.')
            self.emit('prior_certification', aid, year=2025, population='external')
        self.nominees = [seeded(config['seed'], 'v09-nomination', org).choice(
            sorted(a for a in self.focal_agents if self.agents[a]['org'] == org and self.agents[a]['role'] == 'staff'))
            for org in ['org0', 'org1', 'org2']]
        for i, aid in enumerate(self.alumni):
            self.agents[aid]['contacts'] = [x for x in self.alumni if x != aid]
        self.references = {reference(org, 0)['id']: reference(org, 0) for org in self.organizations}
        for org in ['org0', 'org1', 'org2']:
            custodian = seeded(config['seed'], org, 'prior-document-experience').choice(
                sorted(a for a in self.focal_agents if self.agents[a]['org'] == org))
            self.acquire_reference(custodian, reference(org, 0)['id'], 'prior_local_document_experience')
        for aid in self.alumni:
            self.acquire_reference(aid, reference(self.agents[aid]['org'], 0)['id'], 'prior_local_document_experience')
        self.jobs = {}
        for org in ['org0', 'org1', 'org2']:
            for period in [-2, -1]:
                job = self.make_job(period, org)
                self.jobs[job['id']] = job
        if config['initial_reference_distribution'] == 'redundant':
            for aid in self.focal_agents:
                rid = reference(self.agents[aid]['org'], 0)['id']
                if rid not in self.agents[aid]['reference_ids']:
                    self.acquire_reference(aid, rid, 'redundant_initial_document_access')
        self.emit('initial_population', None, focal_agents=len(self.focal_agents), external_agents=len(self.alumni),
                  exposure=sum(self.agents[a]['experience']['genai_work_exposure'] for a in self.focal_agents),
                  training=sum(self.agents[a]['experience']['ai_training_history'] for a in self.focal_agents),
                  overlap=overlap, coding=len(coding), resident_certified=0)

    def make_job(self, period, org, extra=0, held_out=False, family=None):
        index = int(org[3:]) if org.startswith('org') else int(org[-1])
        family = family or FAMILIES[(period + index + self.config.get('task_rotation', 0)) % 4]
        job = make_request(self.config['seed'], period, org, family, extra=extra,
                           held_out=held_out, change_periods=self.config['reference_change_periods'],
                           recurrence_span=self.config['recurrence_span'], rotation=self.config['task_rotation'])
        previous = [j for j in self.jobs.values() if not held_out
                    and j.get('series_id') == job['series_id'] and j['id'] != job['id']
                    and (j['created'], j.get('series_revision', 0)) < (period, job['series_revision'])]
        if previous:
            prior = max(previous, key=lambda j: (j['created'], j['series_revision']))
            job['payload']['source_series'].update(previous_job_id=prior['id'],
                changed_files=[name for name, value in job['payload']['files'].items()
                               if prior['payload']['files'].get(name) != value])
        return job

    def _deliver(self, item):
        aid, kind = item['recipient'], item['type']
        a = self.agents[aid]
        if kind == 'message':
            e = self.emit('message_received', aid, sender=item['sender'], text=item['text'],
                          artifact_ids=item.get('artifacts', []), source_event=item['source'],
                          message_kind=item.get('message_kind', 'message'))
            a['messages'].append(e)
            a['contacts'] = list(dict.fromkeys(a['contacts']+[item['sender']]))
            self.remember_source(aid, e['id'], e['message_kind'], item['text'], item['sender'])
            for key in item.get('artifacts', []):
                a['known_artifacts'] = [k for k in a['known_artifacts'] if k != key]+[key]
                a['code_focus'] = key
        elif kind == 'artifact':
            key = item['artifact']
            a['known_artifacts'] = [k for k in a['known_artifacts'] if k != key]+[key]
            a['code_focus'] = key
        elif kind == 'reference':
            self.acquire_reference(aid, item['reference'], item.get('mode', 'shared'), item.get('sender'))
        elif kind == 'job':
            self.jobs[item['job']]['readers'].append(aid)
        elif kind == 'invite':
            a['invites'].append(item['project'])
        elif kind == 'contact':
            existed = item['contact'] in a['contacts']
            a['contacts'] = list(dict.fromkeys(a['contacts']+[item['contact']]))
            self.emit('contact_received', aid, contact=item['contact'], context=item['context'],
                      already_known=existed, source_event=item['source'])
        elif kind == 'effort':
            a['effort'] += item['amount']
            self.emit('effort_received', aid, units=item['amount'])
        else:
            raise RuntimeError('Unknown v0.10 delivery type: '+kind)

    def begin_round(self):
        self.round += 1
        self.phase = 0
        for a in self.agents.values():
            a.update(effort=self.config['effort_per_round'], reserved=0, extra_call_used=False, ai_tool_used=False)
        due = [x for x in self.pending if x['due'] <= self.round]
        self.pending = [x for x in self.pending if x['due'] > self.round]
        for item in due:
            self._deliver(item)
        for j in self.jobs.values():
            if j.get('claim') and j['claim_expires'] < self.round:
                self.emit('claim_expired', j['claim'], job_id=j['id'])
                j['claim'] = None
        for org in self.organizations:
            ref = reference(org, max(0, self.round // self.config['reference_change_periods']))
            self.references[ref['id']] = ref
            if org.startswith('org'):
                for extra in range(self.config['jobs_per_org_period']):
                    job = self.make_job(self.round, org, extra)
                    self.jobs[job['id']] = job
                    self.emit('service_request_arrived', None, job_id=job['id'], org=org)
        self.execution_slots = {org: self.config['execution_slots_per_org'] +
            (self.config['lab_extra_slots_per_org'] if org.startswith('org') and self.feature('lab') else 0)
            for org in self.organizations}
        self.attendees, self.guests, self.hackathon, self.event_participants = [], [], [], []
        self.scheduled_lecturer = None
        self.training_slots = self.config['training_slots_per_round']
        session = self.session()
        if session is not None:
            for aid in self.nominees:
                a = self.agents[aid]
                self.spend(aid, 'scheduled_training', 2)
                a['sessions'].append(session)
                self.attendees.append(aid)
                self.emit('training_attended', aid, session=session, mode='scheduled_enrollment')
                e = self.emit('instruction_received', aid, session=session, title=COURSE[session]['title'],
                              content=COURSE[session]['content'])
                self.remember_source(aid, e['id'], 'course', COURSE[session]['content'])
            if self.feature('alumni_lectures'):
                self.scheduled_lecturer = self.alumni[session % len(self.alumni)]
                self.spend(self.scheduled_lecturer, 'scheduled_guest_duty', 2)
                self.emit('guest_duty_assigned', self.scheduled_lecturer, session=session, recipients=list(self.attendees))
        if self.feature('lab'):
            for aid in self.nominees:
                if not self.sandbox_ready(aid):
                    self.agents[aid]['sandbox_ready_at'] = self.round
                    self.emit('sandbox_provided', aid, mode='program_access_not_skill')
        if self.feature('hackathon') and self.round-self.post_start == self.config['hackathon_round']:
            self.event_participants = list(self.nominees)
            for aid in self.nominees:
                self.spend(aid, 'scheduled_clinic', 2)
                self.hackathon.append({'actor': aid, 'artifacts': []})
                self.emit('hackathon_applied', aid, mode='scheduled_course_clinic')
        for aid, a in self.agents.items():
            self.emit('period_budget', aid, base=self.config['effort_per_round'], after_duty=a['effort'],
                      external=aid in self.alumni)
        start = len(self.events)
        self.operate_services()
        self._annotate_outcomes(start)
        for work in self.work_records.values():
            if work['status'] != 'open' or work['operation'] != 'submit':
                continue
            job = self.jobs[work['step']['target']]
            if job['status'] != 'open' or digest(job['payload']) != work['input_hash']:
                work['status'] = 'obsolete'
                self.emit('work_obsolete', work['owner'], work_id=work['id'], invested=work['invested'],
                          reason='job_completed' if job['status'] != 'open' else 'input_version_changed')

    def sandbox_ready(self, aid):
        when = self.agents[aid]['sandbox_ready_at']
        return when is not None and when <= self.round

    def operations_for(self, aid):
        a = self.agents[aid]
        ops = {k: {'effort': COST[k], 'contract': v} for k, v in CATALOGUE.items()}
        ops.update(deepcopy(EXTRA_OPERATIONS))
        ops.update({k: {'effort': fee, 'contract': contract} for k, (fee, contract) in {**OPERATIONS, **CONTRACTS, **NEW_CONTRACTS}.items()})
        for k in ['attend_training', 'give_guest_lecture']:
            ops.pop(k, None)
        if a['role'] != 'manager':
            ops.pop('allocate', None)
            ops.pop('review_service', None)
        if aid in self.alumni:
            for k in EXTERNAL_DISALLOWED:
                ops.pop(k, None)
        if not (self.feature('hackathon') and self.round-self.post_start == self.config['hackathon_round']):
            ops.pop('join_hackathon', None)
            ops.pop('contribute_demo', None)
        elif aid in self.event_participants:
            ops.pop('join_hackathon', None)
        if not (self.feature('certification') and len(a['sessions']) == 4 and not a['certification_requested']):
            ops.pop('request_certification', None)
        ops['write_artifact']['contract'] = 'artifact_kind=python|workflow|note; content=actual code, reusable AI instructions or note; description=purpose/input/limits. Cost2; private by default. No automatic correctness or publication.'
        ops['prepare_artifact']['contract'] = 'target=acquired Python/workflow version. Cost1 once per actor/version. Python also requires your ready sandbox. Dependencies need separate preparation.'
        ops['read_reference']['contract'] = 'target=local or legitimately shared-job reference. Independently request/read it for cost2; document arrives after your displayed institutional response delay. Split funding via invest_work is allowed.'
        ops['ask_ai']['contract'] = 'One separate AI-tool call per period shared with workflow runs/tests. Cost1; content=question; optional target=inspected accessible job, artifact_ids=known material. Advice arrives in ai_response and $ai_content; no automatic completion.'
        ops['search']['contract'] = 'Search discoverable artifact descriptions/text with space-separated OR terms; empty lists recent artifacts/projects. Metadata only.'
        ops['test_artifact']['contract'] = 'target=prepared Python artifact; optional content=one service family. Two distinct local test cases per family; one execution slot, no answer keys.'
        if 'propose_service' in ops:
            ops['propose_service']['contract'] = 'target=prepared Python artifact; content=service family; optional joined project. Creates $last_service pending manager review; no correctness guarantee.'
        if a['ai_tool_used']:
            for k in ['ask_ai', 'run_workflow', 'test_workflow']:
                ops.pop(k, None)
        if self.config['memory_access'] == 'searchable':
            ops['search_memory'] = {'effort': self.config['action_costs']['search_memory'],
                'contract': 'content=terms or record id; empty lists recent records. Search only your own notes, acquired evidence, attempts and commitments. Results are visible on the next observation; this neither acquires new information nor completes work.'}
        for name, fee in self.config['action_costs'].items():
            if name in ops:
                ops[name]['effort'] = fee
                ops[name]['contract'] = re.sub(r'(?i)cost ?[0-9]+', f'cost{fee}', ops[name]['contract'])
        return ops

    def observe(self, aid):
        a = self.agents[aid]
        org = a['org']
        jobs = [j for j in self.jobs.values() if self.knows_job(aid, j) and j['status'] == 'open']
        active = [key for key in a['known_jobs'] if self.jobs[key]['status'] == 'open'][-3:]
        allowed_refs = set(a['reference_ids']) | {self.jobs[k]['reference_id'] for k in a['known_jobs']}
        local_refs = [r for r in self.references.values() if r['org'] == org]
        mode = self.organizations[org]['catalogue']
        if mode == 'complete':
            allowed_refs.update(r['id'] for r in local_refs)
        elif mode == 'partial' and local_refs:
            allowed_refs.add(local_refs[-1]['id'])
        known = []
        for key in a['known_artifacts'][-3:]:
            art = deepcopy(self.artifacts[key])
            art['tests'] = art['tests'][-4:]
            known.append(art)
        ledger = self.usage_ledger()
        recent = [e for e in self.events if e['actor'] == aid and e['kind'] not in
                  ['plan', 'knowledge_attribution', 'effort_spent']][-8:]
        work_views = [deepcopy(w) for w in self.work_records.values() if w['owner'] == aid and w['status'] == 'open']
        focus = a['work_focus']
        for work in work_views:
            if work['id'] != focus:
                work['draft_characters'] = len(work['step']['content'])
                work['step']['content'] = '[saved draft omitted; use read_work to inspect it]'
        work_views = work_views[-6:] if focus in [w['id'] for w in work_views[-6:]] else (
            [w for w in work_views if w['id'] == focus]+[w for w in work_views if w['id'] != focus][-5:])
        obs = {
            'period': self.round, 'phase': self.phase,
            'profile': {k: deepcopy(a[k]) for k in ['id', 'org', 'role', 'prior_certification_year', 'experience', 'working_priority']},
            'mission': ('Maintain your own general technical resources and choose whether/how to help legitimate requests. You cannot submit internal service jobs.'
                        if aid in self.alumni else MISSIONS[int(org[3:])]),
            'resources': {'effort': a['effort'], 'execution_slots': self.execution_slots[org],
                'sandbox_ready': self.sandbox_ready(aid), 'sandbox_ready_at': a['sandbox_ready_at'],
                'sandbox_setup_delay': self.organizations[org]['sandbox_delay'],
                'document_response_delay': self.organizations[org]['support_delay'],
                'future_demand': 'Two new requests per focal organization per period; unfinished work persists. Displayed effort is after scheduled duties.'},
            'organization_context': deepcopy(self.organizations[org]),
            'operations': self.operations_for(aid),
            'service_families': FAMILIES,
            'organization_queue': [{k: j.get(k) for k in ['id', 'org', 'kind', 'title', 'created', 'deadline', 'status', 'manual_effort', 'record_count', 'claim', 'reference_id', 'series_id', 'series_revision']} for j in jobs[:8]],
            'open_job_count': len(jobs),
            'inspected_payloads': [{'id': key, 'status': 'open', 'claim': self.jobs[key].get('claim'),
                                   **self.payload_for(aid, self.jobs[key])} for key in active],
            'recently_completed_jobs': [{'id': j['id'], 'completed_by': j.get('completed_by'), 'completed_period': j.get('completed_period')}
                                       for j in self.jobs.values() if j['org'] == org and j['status'] == 'completed'][-8:],
            'known_artifacts': known, 'known_artifact_ids': a['known_artifacts'][-24:],
            'prepared_artifact_ids': a['prepared_artifacts'],
            'organization_artifacts': [self.metadata(x) for x in self.catalogue(aid) if x['org'] == org][-6:],
            'program_showcase': [self.metadata(x) for x in self.catalogue(aid) if x['scope'] == 'program'][-6:],
            'projects': [deepcopy(p) for p in self.projects.values() if p['created'] < self.round and
                         (p['scope'] == 'public' or p['org'] == org or aid in p['members'] or p['id'] in a['invites'])][-6:],
            'project_invitations': a['invites'], 'project_state': a['project_state'],
            'contacts': [{k: self.agents[x][k] for k in ['id', 'org', 'role', 'prior_certification_year']} for x in a['contacts']],
            'public_external_directory': [{'id': x, 'description': 'External prior-course participant; finite time, help is voluntary.'} for x in self.alumni],
            'reference_catalogue': [{k: r[k] for k in ['id', 'org', 'version', 'title']} for rid, r in self.references.items() if rid in allowed_refs],
            'known_references': [deepcopy(self.references[r]) for r in a['reference_ids'][-5:]],
            'known_reference_ids': a['reference_ids'],
            'pending_reference_requests': [{'reference_id': x['reference'], 'due': x['due']} for x in self.pending if x['type'] == 'reference' and x['recipient'] == aid],
            'learning_catalogue': [{'id': f'material-{i}', 'title': c['title']} for i, c in enumerate(COURSE)],
            'knowledge_sources': deepcopy(a['knowledge_sources'][-12:]),
            'knowledge_source_ids': [x['source_id'] for x in a['knowledge_sources']],
            'messages': deepcopy(a['messages'][-4:]), 'memory': deepcopy(a['notes'][-3:]),
            'recent_outcomes': deepcopy(recent), 'ai_response': deepcopy(a['ai_response']),
            'work_records': work_views,
            'memory_search': deepcopy(self.memory_results.get(aid)),
            'autonomy_boundary': 'Choose work, projects, methods and partners within four supplied families. Rules and correctness criteria are fixed.',
            'recurring_work': {'source_series_span': self.config['recurrence_span'],
                'independent_full_inputs': True, 'history': [{'job_id': j['id'], 'family': j['kind'],
                    'series_id': j['series_id'], 'revision': j['series_revision'], 'status': j['status']}
                    for j in self.jobs.values() if j['org'] == org][-12:]},
            'services': [deepcopy(s) for s in self.services.values() if s['org'] == org][-6:],
            'recent_reports': [deepcopy(r) for r in self.reports if r['org'] == org][-3:],
            'extra_call_available': self.phase == 0 and not a['extra_call_used'],
            'ai_tool_call_available': not a['ai_tool_used'],
            'scheduled_lecture': ({'recipients': self.attendees, 'topic': COURSE[self.session()]['title'],
                                   'duty_credits_already_deducted': 2, 'request': 'Choose a concrete contribution or decline.'}
                                  if aid == self.scheduled_lecturer and self.phase == 0 else None),
            'course_materials': [deepcopy(COURSE[i]) for i in a['sessions']],
            'course': {'session': self.session(), 'received_sessions': a['sessions']} if aid in self.nominees and 'training' in self.components else None,
            'event': {'scheduled_participants': self.event_participants, 'your_attendance_scheduled': aid in self.event_participants}
                     if self.event_participants else None,
            'organization_workloads': [{'org': f'org{i}', 'mission': MISSIONS[i], 'expected_new_requests_per_period': self.config['jobs_per_org_period'],
                    'recent_arrival_families': dict(Counter(j['kind'] for j in self.jobs.values() if j['org'] == f'org{i}' and self.round-3 <= j['created'] <= self.round))}
                    for i in range(3)],
            'own_artifact_usage': [{'artifact_id': k, **ledger[k]} for k, art in self.artifacts.items() if art['owner'] == aid][-8:],
            'support_issues': [{**deepcopy(x), 'responses': [deepcopy(r) for r in x['responses'] if r['period'] < self.round or r['actor'] == aid]}
                               for x in self.issues.values() if self.issue_visible(aid, x)][-5:],
            'project_work_items': [{**deepcopy(x), 'contributions': [deepcopy(r) for r in x['contributions'] if r['period'] < self.round or r['actor'] == aid]}
                                  for x in self.work_items.values() if aid in self.projects[x['project']]['members'] and (x['created'] < self.round or x['author'] == aid)][-5:],
            'last_search': next((deepcopy(e) for e in reversed(self.events) if e['actor'] == aid and e['kind'] == 'catalogue_search'), None),
            'cost_note': 'Abstract engineering units, not human labor estimates. No skill/adoption reward. Ordinary unused time expires; funded work is task-specific.',
            'omitted_for_context': [],
        }
        # Preserve actual inspected inputs and the matching dictionaries. Trim optional history first.
        for key in ['recent_outcomes', 'messages', 'own_artifact_usage', 'recent_reports', 'support_issues', 'project_work_items',
                    'projects', 'course_materials', 'known_artifacts', 'knowledge_sources', 'last_search', 'known_references']:
            while len(canonical(obs)) > self.config['max_observation_chars'] and obs.get(key):
                if key == 'last_search':
                    obs[key] = None
                else:
                    obs[key].pop(0)
                obs['omitted_for_context'].append(key)
        if len(canonical(obs)) > self.config['max_observation_chars'] and obs.get('memory_search'):
            obs['memory_search'] = {'query': obs['memory_search']['query'], 'records': [], 'omitted_for_context': True}
            obs['omitted_for_context'].append('memory_search')
        if len(canonical(obs)) > self.config['max_observation_chars']:
            raise RuntimeError('v0.10 protected observation cannot fit; do not truncate evidence silently')
        return obs

    def usage_ledger(self):
        ledger = super().usage_ledger()
        for e in self.events:
            if e['kind'] == 'workflow_execution' and not e['test']:
                row = ledger[e['artifact_id']]
                row['run_attempts'] += 1
                row['runtime_errors'] += bool(e['error'])
                row['correct_jobs'] += e['correct']
                row['other_user_correct_jobs'] += e['correct'] and e['actor'] != self.artifacts[e['artifact_id']]['owner']
                row['other_org_correct_jobs'] += e['correct'] and self.agents[e['actor']]['org'] != self.artifacts[e['artifact_id']]['org']
                row['last_use_period'] = e['round']
            elif e['kind'] == 'workflow_tested':
                ledger[e['artifact_id']]['test_batches'] += 1
        return ledger

    def require_prepared(self, aid, key):
        self.require(key in self.agents[aid]['known_artifacts'], 'artifact not acquired')
        if self.artifacts[key]['kind'] == 'workflow':
            self.require(key in self.agents[aid]['prepared_artifacts'], 'prepare workflow version first')
        else:
            self.require(self.sandbox_ready(aid), 'request sandbox and wait until ready')
            super().require_prepared(aid, key)

    def _job_preconditions(self, aid, target):
        self.require(aid in self.focal_agents, 'external alumni cannot submit internal work')
        self.require(target in self.jobs and self.knows_job(aid, self.jobs[target]), 'job access denied')
        job = self.jobs[target]
        self.require(job['status'] == 'open', 'job already completed; use current queue')
        self.require(job.get('claim') in [None, aid], 'job reserved by another colleague')
        self.require(target in self.agents[aid]['known_jobs'], 'inspect job before output')
        return job

    def _annotate_outcomes(self, start):
        for e in self.events[start:]:
            if e['kind'] == 'service_result':
                quality = score(self.jobs[e['job_id']], e['output'])
                e.update({k: v for k, v in quality.items() if k != 'correct'})
                assert e['correct'] == quality['correct']

    def _result(self, aid, job, method, output, artifacts=(), **extra):
        quality = score(job, output)
        self.emit('service_result', aid, job_id=job['id'], service_org=job['org'],
                  kind_of_service=job['kind'], method=method, output=output,
                  executed_artifacts=list(artifacts), contributors=sorted({self.artifacts[k]['owner'] for k in artifacts}),
                  on_time=self.round <= job['deadline'], **quality, **extra)
        if quality['correct']:
            job.update(status='completed', completed_by=aid, completed_period=self.round, claim=None)

    def _ai(self, aid, question, payload, artifacts, client, arm, operation):
        a = self.agents[aid]
        self.require(not a['ai_tool_used'], 'one separate AI-tool call per actor-period')
        self.require(client is not None, 'AI provider required')
        a['ai_tool_used'] = True
        return client.complete(TOOL_SYSTEM, {'question': question, 'evidence': payload, 'artifacts': artifacts},
            AI_OUTPUT, {'arm': arm, 'round': self.round, 'actor': aid, 'kind': 'ai_service', 'operation': operation})['content']

    def _work_fee(self, aid, st):
        op = st['draft_operation']
        if op == 'submit':
            self._job_preconditions(aid, st['target'])
            return 3
        if op == 'write_artifact':
            self.require(st['artifact_kind'] in ['python', 'workflow', 'note'], 'choose artifact kind')
            return 2
        if op == 'read_reference':
            self._reference_preconditions(aid, st['target'])
            return self.config['action_costs']['read_reference']
        if op == 'revise_artifact':
            self.require(st['target'] in self.agents[aid]['known_artifacts'], 'acquire executable version first')
            return edit_content(self.artifacts[st['target']]['content'], json.loads(st['content']))[2]
        raise ValueError('unsupported work operation')

    def _reference_preconditions(self, aid, target):
        a = self.agents[aid]
        self.require(target in self.references, 'unknown reference')
        self.require(self.references[target]['org'] == a['org'] or any(
            self.jobs[k]['reference_id'] == target for k in a['known_jobs']), 'reference access requires local or inspected shared evidence')
        self.require(target not in a['reference_ids'], 'reference already acquired')
        self.require(not any(x['type'] == 'reference' and x['recipient'] == aid and x['reference'] == target for x in self.pending), 'reference delivery already pending')

    def apply_validated(self, aid, st, obs, local, client, arm):
        op, target = st['operation'], st['target']
        a = self.agents[aid]
        self.require(op in obs['operations'], 'operation unavailable in this decision slot')
        if op == 'search_memory':
            self.spend(aid, op, self.config['action_costs']['search_memory'])
            self.search_memory(aid, st['content'])
            return
        if op == 'invest_work':
            units = int(st['effort_units'])
            self.require(1 <= units <= 3, 'invest1..3 units')
            if st['work_id'] is None:
                fee = self._work_fee(aid, st)
                self.require(bool(st['content'].strip()) or st['draft_operation'] == 'read_reference', 'provide a concrete draft')
                key = f'work-{len(self.work_records):04}'
                action = {**deepcopy(st), 'operation': st['draft_operation'], 'work_id': None, 'draft_operation': None, 'effort_units': '0'}
                item = {'id': key, 'owner': aid, 'operation': action['operation'], 'step': action, 'required': fee,
                        'invested': 0, 'status': 'open', 'created': self.round,
                        'input_hash': digest(self.jobs[target]['payload']) if action['operation'] == 'submit' else None}
                self.work_records[key] = item
            else:
                key = st['work_id']
                self.require(key in self.work_records, 'unknown work record')
                item = self.work_records[key]
                self.require(item['owner'] == aid and item['status'] == 'open', 'own open work required')
                self.require(st['draft_operation'] == item['operation'] and target == item['step']['target'], 'work target/operation cannot change')
                self.require(all(st[k] == item['step'][k] for k in ['artifact_kind', 'artifact_ids', 'project_id']), 'work kind/dependencies/project cannot change')
                if st['content']:
                    item['step']['content'] = st['content']
                if st['description']:
                    item['step']['description'] = st['description']
            self.require(item['invested']+units <= item['required'], 'investment exceeds fixed work cost')
            self.spend(aid, op, units)
            item['invested'] += units
            local['$last_work'] = key
            a['work_focus'] = key
            self.emit('work_invested', aid, work_id=key, operation=item['operation'], units=units,
                      invested=item['invested'], required=item['required'])
            return
        if op == 'read_work':
            self.require(target in self.work_records and self.work_records[target]['owner'] == aid
                         and self.work_records[target]['status'] == 'open', 'own open work required')
            self.spend(aid, op, 1)
            a['work_focus'] = target
            self.emit('work_read', aid, work_id=target)
            return
        if op in ['finish_work', 'discard_work']:
            self.require(target in self.work_records, 'unknown work record')
            item = self.work_records[target]
            self.require(item['owner'] == aid and item['status'] == 'open', 'own open work required')
            if op == 'discard_work':
                item['status'] = 'discarded'
                self.emit('work_discarded', aid, work_id=target, invested=item['invested'])
                return
            self.require(item['invested'] == item['required'], 'finish funding this work first')
            if item['input_hash'] is not None:
                self.require(digest(self.jobs[item['step']['target']]['payload']) == item['input_hash'], 'input version changed; discard and recheck')
            action = deepcopy(item['step'])
            if st['content']:
                action['content'] = st['content']
            if item['operation'] == 'revise_artifact':
                self.require(edit_content(self.artifacts[action['target']]['content'], json.loads(action['content']))[2] == item['required'], 'revision cost changed; start a new work record')
            # Escrow has already been spent; execute the ordinary action once and
            # remove only its duplicate fee event, never other work or API charges.
            before = len(self.events)
            a['effort'] += item['required']
            self.apply_validated(aid, action, obs, local, client, arm)
            fees = [e for e in self.events[before:] if e['kind'] == 'effort_spent']
            self.require(sum(e['units'] for e in fees) == item['required'], 'funded action cost mismatch')
            for e in fees:
                e.update(kind='funded_work_execution', work_id=target, previously_paid=True)
            item['status'] = 'consumed'
            item['finished'] = self.round
            self.emit('work_finished', aid, work_id=target, operation=item['operation'], invested=item['invested'])
            return
        if op == 'request_sandbox':
            self.require(a['sandbox_ready_at'] is None, 'sandbox already requested or ready')
            self.spend(aid, op, 1)
            a['sandbox_ready_at'] = self.round+self.organizations[a['org']]['sandbox_delay']
            self.emit('sandbox_requested', aid, ready_at=a['sandbox_ready_at'])
            return
        if op == 'discover_contact':
            self.require(target in self.alumni and target != aid and target not in a['contacts'], 'choose an unknown external directory contact')
            self.spend(aid, op, 1)
            a['contacts'].append(target)
            self.emit('contact_discovered', aid, contact=target)
            return
        if op == 'study_material':
            self.require(target in [f'material-{i}' for i in range(4)], 'unknown common material')
            self.require(target not in [s['source_id'] for s in a['knowledge_sources']], 'material already studied')
            self.spend(aid, op, 1)
            item = COURSE[int(target[-1])]
            self.remember_source(aid, target, 'self_study', item['content'])
            self.emit('material_studied', aid, material_id=target, title=item['title'])
            return
        if op == 'read_reference':
            self._reference_preconditions(aid, target)
            self.spend(aid, op, 2)
            due = self.round+self.organizations[a['org']]['support_delay']
            self.pending.append({'type': 'reference', 'recipient': aid, 'reference': target,
                                 'mode': 'independent_document_request', 'due': due})
            self.emit('reference_requested', aid, reference_id=target, due=due)
            return
        if op == 'prepare_artifact' and target in self.artifacts and self.artifacts[target]['kind'] == 'workflow':
            self.require(target in a['known_artifacts'] and target not in a['prepared_artifacts'], 'acquire an unprepared workflow version')
            self.spend(aid, op, 1)
            a['prepared_artifacts'].append(target)
            self.emit('artifact_prepared', aid, artifact_id=target)
            return
        if op == 'prepare_artifact':
            self.require(self.sandbox_ready(aid), 'request sandbox and wait until ready')
        if op == 'write_artifact' and st['artifact_kind'] == 'workflow':
            self.require(bool(st['content'].strip()) and bool(st['description'].strip()), 'concrete workflow and description required')
            self.require(not st['artifact_ids'], 'workflow dependencies must be described in instructions, not hidden executable parents')
            pid = st['project_id']
            if pid:
                self.require(pid in self.projects and aid in self.projects[pid]['members'], 'join project first')
            self.spend(aid, op, 2)
            h = digest({'kind': 'workflow', 'content': st['content'].strip()})
            key = next((k for k in a['known_artifacts'] if self.artifacts[k].get('content_hash') == h), None) or 'artifact-'+h[:16]+'-'+aid
            if key not in self.artifacts:
                self.artifacts[key] = {'id': key, 'owner': aid, 'org': a['org'], 'kind': 'workflow',
                    'content': st['content'], 'description': st['description'], 'scope': 'private',
                    'project_id': pid, 'parents': [], 'created': self.round, 'tests': [], 'content_hash': h}
                self.emit('artifact_created', aid, artifact_id=key, kind_of_artifact='workflow', parents=[], project_id=pid)
            else:
                self.emit('artifact_duplicate', aid, artifact_id=key)
            a['known_artifacts'] = list(dict.fromkeys(a['known_artifacts']+[key]))
            a['code_focus'] = key
            local['created'].append(key)
            local['$last_artifact'] = key
            if pid:
                for peer in self.projects[pid]['members']:
                    if peer != aid:
                        self._pending('artifact', peer, artifact=key)
            return
        if op == 'ask_ai':
            self.require(all(k in a['known_artifacts'] for k in st['artifact_ids']), 'artifact not acquired')
            job = None
            if target is not None:
                self.require(target in a['known_jobs'] and self.knows_job(aid, self.jobs[target]), 'inspect accessible evidence first')
                job = self.jobs[target]
            self.spend(aid, op, 1)
            content = self._ai(aid, st['content'], self.payload_for(aid, job) if job else None,
                              [{k: self.artifacts[key][k] for k in ['id', 'content']} for key in st['artifact_ids']],
                              client, arm, op)
            event = self.emit('ai_service_used', aid, content=content, job_id=target)
            a['ai_content'] = content
            a['ai_response'] = {'id': event['id'], 'job_id': target, 'content': content, 'period': self.round}
            local['$ai_content'] = content
            return
        if op == 'submit_ai':
            job = self._job_preconditions(aid, target)
            response = obs['ai_response']
            self.require(response is not None and response['job_id'] == target, 'observe an AI draft for this job before assisted submission')
            self.spend(aid, op, 1)
            value = json.loads(st['content'] or response['content'])
            self._result(aid, job, op, value, ai_source_event=response['id'], explicit_ai_use=True)
            return
        if op in ['run_workflow', 'test_workflow']:
            key = st['artifact_ids'][0] if op == 'run_workflow' and len(st['artifact_ids']) == 1 else target if op == 'test_workflow' else None
            self.require(key in self.artifacts and self.artifacts[key]['kind'] == 'workflow', 'one workflow version required')
            self.require_prepared(aid, key)
            if op == 'run_workflow':
                job = self._job_preconditions(aid, target)
            else:
                self.require(st['content'] in FAMILIES, 'choose one test family')
                job = self.make_job(self.round, a['org'], extra=50+len(self.artifacts[key]['tests']), held_out=True, family=st['content'])
            self.spend(aid, op, 1)
            content = self._ai(aid, 'Apply this reusable workflow to the supplied evidence and return the requested answer JSON. '
                               +self.artifacts[key]['content'], self.payload_for(aid, job), [], client, arm, op)
            try:
                value, error = json.loads(content), None
            except ValueError:
                value, error = None, 'workflow_output_not_json'
            q = score(job, value)
            self.emit('workflow_execution', aid, artifact_id=key, job_id=job['id'], test=op == 'test_workflow',
                      output=value, error=error, correct=q['correct'])
            if op == 'run_workflow':
                self._result(aid, job, op, value, [key], explicit_ai_use=True)
            else:
                entry = {'period': self.round, 'actor': aid, 'passed': int(q['correct']), 'total': 1,
                         'families': [job['kind']], 'reference_available': bool(self.payload_for(aid, job)['dictionary'])}
                self.artifacts[key]['tests'].append(entry)
                self.emit('workflow_tested', aid, artifact_id=key, result=entry)
            return
        if op == 'propose_service':
            self.require_prepared(aid, target)
            self.require(self.artifacts[target]['kind'] == 'python' and st['content'] in FAMILIES, 'prepared Python and a known family required')
            pid = st['project_id']
            if pid:
                self.require(pid in self.projects and aid in self.projects[pid]['members'], 'join project first')
            self.spend(aid, op, 1)
            sid = f'service-{len(self.services):04}'
            self.services[sid] = {'id': sid, 'owner': aid, 'org': a['org'], 'artifact': target, 'family': st['content'],
                'purpose': st['description'], 'project_id': pid, 'status': 'proposed', 'created': self.round, 'test': None,
                'configured_reference': None, 'allowed_artifacts': list(a['known_artifacts']),
                'approved_period': None, 'lease_until': None, 'consecutive_failures': 0}
            local['$last_service'] = sid
            self.emit('service_proposed', aid, service_id=sid, artifact_id=target)
            return
        before = len(self.events)
        super().apply_validated(aid, st, obs, local, client, arm)
        if op == 'run_artifact':
            failures = [e for e in self.events[before:] if e['kind'] == 'code_execution' and not e['result']['ok']]
            if failures:
                self._result(aid, self.jobs[target], op, None, execution_error=failures[-1]['result']['error'])
        self._annotate_outcomes(before)

    def test_cases(self, aid, artifact, family=None):
        self.require_prepared(aid, artifact)
        self.require(self.execution_slots[self.agents[aid]['org']] > 0, 'execution capacity exhausted')
        self.execution_slots[self.agents[aid]['org']] -= 1
        tests = []
        for name in ([family] if family else FAMILIES):
            self.require(name in FAMILIES, 'unknown service family')
            for extra in [60, 61]:
                job = self.make_job(self.round, self.agents[aid]['org'], extra, True, name)
                result = self.execute(artifact, self.payload_for(aid, job), set(self.agents[aid]['known_artifacts']))
                tests.append({'family': name, 'passed': result['ok'] and score(job, result.get('value'))['correct'],
                              'error': result.get('error'), 'reference_id': job['reference_id'],
                              'reference_required': name != 'document_brief',
                              'reference_available': bool(self.payload_for(aid, job)['dictionary'])})
        entry = {'period': self.round, 'actor': aid, 'passed': sum(t['passed'] for t in tests), 'total': len(tests),
                 'families': [family] if family else list(FAMILIES), 'organization': self.agents[aid]['org'],
                 'by_family': {name: {'passed': sum(t['passed'] for t in tests if t['family'] == name),
                                      'cases': sum(t['family'] == name for t in tests)} for name in sorted({t['family'] for t in tests})}}
        entry['reference_readiness'] = [{k: t[k] for k in ['family', 'reference_id', 'reference_required', 'reference_available']} for t in tests]
        self.artifacts[artifact]['tests'].append(entry)
        self.emit('artifact_tested', aid, artifact_id=artifact, results=tests)
        self.emit('test_scope_recorded', aid, artifact_id=artifact, scope=deepcopy(entry))
        return entry

    def apply_plan(self, aid, plan, observation, client, arm):
        validate(plan, PLAN)
        # V08's validator is version-specific; retain its transactional action
        # executor and contribution semantics under the v0.10 schema.
        self.agents[aid]['project_state'] = deepcopy(plan['project_state'])
        self.emit('plan', aid, proposal=plan, phase=self.phase)
        local = {'created': [], 'used_ai': False, '$ai_content': self.agents[aid]['ai_content']}
        for source in plan['plan']:
            st = deepcopy(source)
            for field in ['target', 'project_id', 'content', 'work_id']:
                if st[field] in local:
                    st[field] = local[st[field]]
            st['artifact_ids'] = [local.get(k, k) for k in st['artifact_ids']]
            try:
                self.apply(aid, st, observation, local, client, arm)
                self.emit('action_result', aid, operation=st['operation'], accepted=True, target=st['target'], phase=self.phase)
            except (ValueError, KeyError, TypeError) as error:
                self.emit('action_result', aid, operation=st['operation'], accepted=False, target=st['target'],
                          reason=str(error)[:300], effort_charged=0, phase=self.phase)
        contribution = plan['scheduled_contribution']
        if self.phase == 0 and aid == self.scheduled_lecturer:
            ids = [local.get(k, k) for k in contribution['artifact_ids']]
            if contribution['choice'] == 'provide' and contribution['content'].strip() and all(k in self.agents[aid]['known_artifacts'] for k in ids):
                self.guests.append({'actor': aid, 'content': contribution['content'], 'artifacts': ids})
                self.emit('guest_lecture_offered', aid, mode='scheduled_external_duty')
            else:
                self.emit('guest_contribution_missing', aid, choice=contribution['choice'])
        self.agents[aid]['notes'].append({'period': self.round, 'phase': self.phase, 'text': plan['memory_note']})

    def end_round(self):
        super().end_round()
        recent = [e for e in self.events if e['kind'] == 'service_result' and e['correct'] and self.round-3 <= e['round'] <= self.round]
        eligible = [a for a in self.focal_agents if self.agents[a]['role'] == 'staff' and a not in self.nominees]
        reused = [e for e in recent if e['method'] in ['run_artifact', 'run_workflow'] and any(c != e['actor'] for c in e['contributors'])]
        sustained = [a for a in eligible if len({e['round'] for e in reused if e['actor'] == a}) >= 2 and len({e['job_id'] for e in reused if e['actor'] == a}) >= 2]
        ai_users = {e['actor'] for e in recent if e.get('explicit_ai_use')}
        self.trajectory[-1].update(nonparticipant_denominator=len(eligible),
            sustained_nonparticipant_reuse=len(sustained), nonparticipant_reuse_coverage=len(sustained)/len(eligible),
            verified_ai_user_coverage=len(ai_users & set(self.focal_agents))/len(self.focal_agents))
        for aid, a in self.agents.items():
            self.emit('period_budget_closed', aid, remaining=a['effort'], external=aid in self.alumni)

    def step(self, client, arm):
        self.begin_round()
        order = sorted(self.agents)
        seeded(self.config['seed'], 'schedule', self.round).shuffle(order)
        def collect(actors, kind):
            observations = {aid: self.observe(aid) for aid in actors}
            for aid in actors:
                self.record_opportunities(aid, observations[aid])
            requests = [(PROMPT, observations[aid], PLAN, {'arm': arm, 'round': self.round, 'actor': aid, 'kind': kind}) for aid in actors]
            values = client.complete_many(requests) if hasattr(client, 'complete_many') else [client.complete(*r) for r in requests]
            return observations, dict(zip(actors, values))
        observations, plans = collect(order, 'decision')
        for aid in order:
            self.apply_plan(aid, plans[aid], observations[aid], client, arm)
        follow = [aid for aid in order if plans[aid]['request_followup'] and self.agents[aid]['effort'] > 0]
        if follow:
            self.phase = 1
            for aid in follow:
                self.agents[aid]['extra_call_used'] = True
            observations, plans = collect(follow, 'feedback')
            for aid in follow:
                self.apply_plan(aid, plans[aid], observations[aid], client, arm)
        self.end_round()

    def spend(self, aid, op, fee):
        fee = self.config['action_costs'].get(op, fee)
        return super().spend(aid, op, fee)

    def memory_records(self, aid):
        """Only already acquired private records, never other minds or answer keys."""
        a = self.agents[aid]
        records = []
        for n, note in enumerate(a['notes']):
            if note['text'].strip():
                records.append({'id': f'note-{aid}-{n}', 'kind': 'own_note',
                                'period': note['period'], 'content': note['text']})
        for source in a['knowledge_sources']:
            records.append({'id': source['source_id'], 'kind': 'received_knowledge',
                            'period': source.get('received_period', -1),
                            'content': source['content']})
        for jid in a['known_jobs']:
            job = self.jobs[jid]
            if self.knows_job(aid, job):
                records.append({'id': jid, 'kind': 'previously_inspected_source',
                                'period': job['created'], 'content': deepcopy(job['payload'])})
        for event in self.events:
            if event['actor'] != aid:
                continue
            if event['kind'] == 'service_result':
                records.append({'id': event['id'], 'kind': 'own_attempt', 'period': event['round'],
                    'content': {k: deepcopy(event[k]) for k in ['job_id', 'method', 'output', 'correct']}})
            elif event['kind'] == 'plan':
                state = event['proposal']['project_state']
                if any(state.values()):
                    records.append({'id': event['id'], 'kind': 'own_commitment',
                                    'period': event['round'], 'content': deepcopy(state)})
        return records

    def search_memory(self, aid, query):
        terms = query.casefold().split()
        scored = []
        for record in self.memory_records(aid):
            text = canonical(record).casefold()
            relevance = sum(t in text for t in terms)
            if not terms or relevance:
                scored.append((relevance, record['period'], record['id'], record))
        scored.sort(key=lambda row: row[:3], reverse=True)
        records, omitted, size = [], [], 0
        for _, _, _, record in scored:
            if len(records) >= self.config['memory_max_results']:
                break
            cost = len(canonical(record))
            if size+cost > self.config['memory_result_chars']:
                omitted.append(record['id'])
                continue
            records.append(deepcopy(record)); size += cost
        result = {'query': query, 'records': records, 'omitted_oversize_ids': omitted[:10],
                  'retrieved_period': self.round, 'source': 'own_previously_acquired_records'}
        self.memory_results[aid] = result
        self.emit('memory_retrieved', aid, query=query, record_ids=[r['id'] for r in records],
                  record_kinds=[r['kind'] for r in records], characters=size)

    def record_opportunities(self, aid, observation):
        """Observer-only availability measures. No oracle suitability score is shown."""
        if aid not in self.focal_agents:
            return
        a = self.agents[aid]
        other = {k for k, art in self.artifacts.items()
                 if art['kind'] in ['python', 'workflow'] and art['owner'] != aid}
        discoverable = {x['id'] for x in self.catalogue(aid)} & other
        acquired = set(a['known_artifacts']) & other
        prepared = acquired & set(a['prepared_artifacts'])
        visible = {x['id'] for name in ['known_artifacts', 'organization_artifacts', 'program_showcase']
                   for x in observation[name]} & other
        if observation.get('last_search'):
            visible |= {x['id'] for x in observation['last_search']['results']} & other
        jobs = [j for j in self.jobs.values() if j['status'] == 'open' and self.knows_job(aid, j)]
        supported = set()
        for key in prepared:
            for test in self.artifacts[key]['tests']:
                if test.get('organization', a['org']) != a['org'] or test['passed'] != test['total']:
                    continue
                for j in jobs:
                    if j['kind'] in test.get('families', []) and (j['kind'] == 'document_brief'
                            or j['reference_id'] in a['reference_ids']):
                        supported.add(key)
        self.emit('opportunity_snapshot', aid, phase=self.phase,
            discoverable_other_executable=sorted(discoverable), visible_other_executable=sorted(visible),
            acquired_other_executable=sorted(acquired), prepared_other_executable=sorted(prepared),
            recorded_test_support_with_inputs=sorted(supported), open_accessible_jobs=len(jobs),
            scope='Availability and prior test evidence; neither oracle suitability nor inferred willingness.')
