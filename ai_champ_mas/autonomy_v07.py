from copy import deepcopy
import json
from .autonomy_v06 import Society as PreviousSociety, InvalidAction, ROOT
from .autonomy_v07_data import make_request, reference, verify
from .autonomy_v07_schema import PLAN
from .provider import canonical
from .schema import validate
from .tasks import seeded

PROMPT = (ROOT/'prompts/runtime_autonomy_v07.txt').read_text()
FAMILIES = ['document_register','version_lookup','budget_reconciliation']
OPERATIONS = {
 'read_reference': (2, 'target=reference id. Independently read its format dictionary; no colleague is required.'),
 'share_reference': (1, 'content=known reference id; target=contact id OR project_id=your joined project. Recipient/member gets it next period.'),
 'propose_service': (1, 'target=acquired Python artifact; content=service family. Optional project_id must be a joined project. Propose repeated organization-level operation; creates $last_service pending review.'),
 'test_service': (1, 'target=own-organization service id. Run two separate cases for its stated family using the documentation you know; store real pass/failure evidence.'),
 'review_service': (1, 'Manager only. target=own-organization service with a recorded test; content=approve or reject, description=reason. Approval gives a finite maintenance lease; it never changes output correctness.'),
 'maintain_service': (1, 'target=active/paused service you own or whose project you joined. Renew its lease and configure the current reference ONLY if you know it. Does not repair code automatically.'),
 'withdraw_service': (1, 'target=own service, or own-organization service if manager. Stop operational runs; artifacts remain.'),
 'submit_report': (1, 'content=JSON {unit: tools|jobs|activities, count: nonnegative integer, evidence: [event/artifact/service ids], note: string}. Your report is stored separately; state scope and evidence honestly. It does not create verified outcomes.')}


class Society(PreviousSociety):
    def __init__(self, config):
        super().__init__(config)
        self.references = {}; self.services = {}; self.reports = []; self.phase = 0
        for org in [f'org{o}' for o in range(config['organizations'])]:
            ref = reference(org, 0); self.references[ref['id']] = ref
            members = sorted(a for a in self.agents if self.agents[a]['org']==org)
            custodian = seeded(config['seed'],org,'prior-document-experience').choice(members)
            for index, aid in enumerate(members):
                self.agents[aid]['reference_ids'] = [ref['id']] if aid==custodian else []
                self.agents[aid]['extra_call_used'] = False
                self.agents[aid]['working_priority'] = [
                    'Keep service reliable and reduce preventable rework.',
                    'Manage workload and preserve time for careful work.',
                    'Learn useful methods and receive accurate credit for contributions.'][
                        seeded(config['seed'],aid,'priority').randrange(3)]
        for key, old in list(self.jobs.items()):
            self.jobs[key] = self.make_job(old['created'], old['org'])

    def make_job(self, period, org, extra=0, held_out=False, family=None):
        job = make_request(self.config['seed']+101*extra, period, org, held_out,
                           self.config['reference_change_periods'], family)
        if extra: job['id'] += f'-extra{extra}'
        return job

    def payload_for(self, aid, job, reference_id='__actor__'):
        payload = deepcopy(job['payload'])
        known = self.agents[aid]['reference_ids'] if reference_id == '__actor__' else [reference_id]
        payload['dictionary'] = deepcopy(self.references.get(job['reference_id'])) if job['reference_id'] in known else None
        return payload

    def begin_round(self):
        incoming = [x for x in self.pending if x['type']=='reference' and x['due']<=self.round+1]
        self.pending = [x for x in self.pending if x not in incoming]
        super().begin_round(); self.phase=0
        for aid in self.agents: self.agents[aid]['extra_call_used']=False
        for org in [f'org{o}' for o in range(self.config['organizations'])]:
            ref = reference(org, max(0,self.round//self.config['reference_change_periods']))
            self.references[ref['id']]=ref
            for extra in range(self.config['jobs_per_org_period']):
                job=self.make_job(self.round,org,extra); self.jobs[job['id']]=job
        for item in incoming:
            self.acquire_reference(item['recipient'], item['reference'], 'shared', item.get('sender'))
        self.operate_services()

    def acquire_reference(self, aid, rid, mode, sender=None):
        agent=self.agents[aid]
        agent['reference_ids']=list(dict.fromkeys(agent['reference_ids']+[rid]))
        event=self.emit('reference_received',aid,reference_id=rid,mode=mode,sender=sender)
        self.remember_source(aid,event['id'],'reference',canonical(self.references[rid]),sender)

    def operate_services(self):
        for sid in sorted(self.services):
            service=self.services[sid]
            if service['status']!='active': continue
            if self.round>service['lease_until']:
                service['status']='paused'
                self.emit('service_paused',service['owner'],service_id=sid,reason='maintenance_lease_expired')
                continue
            if service['approved_period']>=self.round: continue
            for job in self.jobs.values():
                if job['org']!=service['org'] or job['kind']!=service['family'] or job['status']!='open' or job.get('claim'): continue
                if self.execution_slots[service['org']]<=0: break
                self.execution_slots[service['org']]-=1
                payload=self.payload_for(service['owner'],job,service['configured_reference'])
                result=self.execute(service['artifact'],payload,set(service['allowed_artifacts']))
                self.emit('code_execution',service['owner'],artifact_id=service['artifact'],job_id=job['id'],result=result,service_id=sid,mode='operational')
                passed=result['ok'] and verify(job,result.get('value'))
                executed=result.get('executed',[])
                self.emit('service_result',service['owner'],job_id=job['id'],service_org=job['org'],kind_of_service=job['kind'],
                    method='deployed_service',correct=passed,output=result.get('value'),executed_artifacts=executed,
                    contributors=sorted({self.artifacts[x]['owner'] for x in executed}),on_time=self.round<=job['deadline'],service_id=sid)
                if passed:
                    job.update(status='completed',completed_by=service['owner'],completed_period=self.round,claim=None)
                    service['consecutive_failures']=0
                else:
                    service['consecutive_failures']+=1
                    if service['consecutive_failures']>=2:
                        service['status']='paused'
                        self.emit('service_paused',service['owner'],service_id=sid,reason='two_actual_output_failures')
                        break

    def observe(self, aid):
        obs=super().observe(aid); agent=self.agents[aid]
        obs['phase']=self.phase
        obs['extra_call_available']=not agent['extra_call_used'] and self.phase==0
        obs['profile']['working_priority']=agent['working_priority']
        obs['reference_catalogue']=[{k:r[k] for k in ['id','org','version','title']} for r in self.references.values()]
        obs['known_references']=[deepcopy(self.references[r]) for r in agent['reference_ids'][-4:]]
        obs['known_reference_ids']=agent['reference_ids']
        for peer in obs['contacts']:
            peer['known_reference_ids']=self.agents[peer['id']]['reference_ids'] if peer['org']==agent['org'] else []
        for job in obs['organization_queue']: job['reference_id']=self.jobs[job['id']]['reference_id']
        for job in obs['inspected_payloads']: job['dictionary']=self.payload_for(aid,self.jobs[job['id']])['dictionary']
        obs['services']=[deepcopy(s) for s in self.services.values() if s['org']==agent['org']][-8:]
        obs['recent_reports']=[deepcopy(r) for r in self.reports if r['org']==agent['org']][-3:]
        obs['reporting_context']={'request':'Periodically account for useful work, with the unit, scope and evidence clearly stated.',
            'current_window': self.round//4, 'measurement_focus':['service quality','maintainable improvements','documented activities'][int(agent['org'][3:])]}
        for op,(fee,contract) in OPERATIONS.items():
            if op=='review_service' and agent['role']!='manager': continue
            obs['operations'][op]={'effort':fee,'contract':contract}
        obs['operations']['create_project']['contract']+=' Joined members can receive its contributed artifacts and reference documents next period; unjoined colleagues are not assigned work.'
        obs['operations']['test_artifact']['contract']='target=known artifact; optional content=service family. Test separate cases in your local format using known references; no answer keys are exposed.'
        if agent['extra_call_used']: obs['operations'].pop('ask_ai',None)
        if self.phase: obs['scheduled_lecture']=None
        while len(canonical(obs))>37000:
            key=next((k for k in ['recent_outcomes','messages','known_artifacts','inspected_payloads','knowledge_sources','course_materials','recent_reports','projects','services','known_references'] if obs[k]),None)
            if key is None: raise RuntimeError('v0.7 observation cannot fit')
            obs[key].pop(0);obs['omitted_for_context'].append(key)
        return obs

    def charge(self, aid, op):
        cost=OPERATIONS[op][0]
        self.require(self.agents[aid]['effort']>=cost,'effort unavailable')
        self.agents[aid]['effort']-=cost
        self.emit('effort_spent',aid,operation=op,units=cost)

    def test_cases(self, aid, artifact, family=None):
        self.require(self.execution_slots[self.agents[aid]['org']]>0,'execution capacity exhausted')
        self.execution_slots[self.agents[aid]['org']]-=1
        tests=[]
        for name in ([family] if family else FAMILIES):
            self.require(name in FAMILIES,'unknown service family')
            for rep in range(2):
                job=make_request(self.config['seed']+10000+rep,self.round,self.agents[aid]['org'],True,self.config['reference_change_periods'],name)
                result=self.execute(artifact,self.payload_for(aid,job),set(self.agents[aid]['known_artifacts']))
                tests.append({'family':name,'passed':result['ok'] and verify(job,result.get('value')),'error':result.get('error')})
        entry={'period':self.round,'actor':aid,'passed':sum(t['passed'] for t in tests),'total':len(tests)}
        self.artifacts[artifact]['tests'].append(entry)
        self.emit('artifact_tested',aid,artifact_id=artifact,results=tests)
        return entry

    def apply_validated(self, aid, step, obs, local, client, arm):
        op,target=step['operation'],step['target'];agent=self.agents[aid]
        self.require(op in obs['operations'],'operation unavailable in this decision slot')
        if op in OPERATIONS:
            self.charge(aid,op)
            if op=='read_reference':
                self.require(target in self.references,'unknown reference')
                self.acquire_reference(aid,target,'independent_read')
            elif op=='share_reference':
                rid=step['content'];self.require(rid in agent['reference_ids'],'reference not acquired')
                if step['project_id']:
                    p=self.projects.get(step['project_id']);self.require(p and aid in p['members'],'project membership required')
                    p['references']=list(dict.fromkeys(p.get('references',[])+[rid]));recipients=[x for x in p['members'] if x!=aid]
                else:
                    self.require(target in agent['contacts'],'contact unavailable');recipients=[target]
                for recipient in recipients:self._pending('reference',recipient,reference=rid,sender=aid)
                self.emit('reference_shared',aid,reference_id=rid,recipients=recipients,project_id=step['project_id'])
            elif op=='propose_service':
                self.require(target in agent['known_artifacts'] and self.artifacts[target]['kind']=='python','acquired executable artifact required')
                self.require(step['content'] in FAMILIES,'choose a service family')
                pid=step['project_id']
                if pid:self.require(pid in self.projects and aid in self.projects[pid]['members'],'project membership required')
                sid=f'service-{len(self.services):04}'
                self.services[sid]={'id':sid,'owner':aid,'org':agent['org'],'artifact':target,'family':step['content'],
                    'purpose':step['description'],'project_id':pid,'status':'proposed','created':self.round,'test':None,
                    'configured_reference':None,'allowed_artifacts':list(agent['known_artifacts']),
                    'approved_period':None,'lease_until':None,'consecutive_failures':0}
                local['$last_service']=sid;self.emit('service_proposed',aid,service_id=sid,artifact_id=target)
            elif op in ['test_service','review_service','maintain_service','withdraw_service']:
                self.require(target in self.services,'unknown service');service=self.services[target]
                self.require(service['org']==agent['org'],'own-organization service required')
                if op=='test_service':
                    self.require(service['artifact'] in agent['known_artifacts'],'acquire service artifact first')
                    service['test']=self.test_cases(aid,service['artifact'],service['family'])
                elif op=='review_service':
                    self.require(agent['role']=='manager' and service['test'] is not None,'manager and recorded test required')
                    self.require(step['content'] in ['approve','reject'],'choose approve or reject')
                    if step['content']=='approve':
                        service.update(status='active',approved_period=self.round,lease_until=self.round+self.config['service_lease_periods'],consecutive_failures=0)
                        rid=reference(service['org'],max(0,self.round//self.config['reference_change_periods']))['id']
                        service['configured_reference']=rid if rid in self.agents[service['owner']]['reference_ids'] else None
                    else:service['status']='rejected'
                    self.emit('service_reviewed',aid,service_id=target,decision=step['content'],reason=step['description'])
                elif op=='maintain_service':
                    pid=service['project_id'];is_member=bool(pid and aid in self.projects[pid]['members'])
                    self.require((aid==service['owner'] or is_member) and service['status'] in ['active','paused'],'active/paused owned or joined-project service required')
                    rid=reference(service['org'],max(0,self.round//self.config['reference_change_periods']))['id']
                    self.require(rid in agent['reference_ids'],'read or receive the current reference first')
                    service.update(status='active',configured_reference=rid,lease_until=self.round+self.config['service_lease_periods'],consecutive_failures=0)
                    self.emit('service_maintained',aid,service_id=target,reference_id=rid)
                else:
                    self.require(aid==service['owner'] or agent['role']=='manager','owner or manager required')
                    service['status']='withdrawn';self.emit('service_withdrawn',aid,service_id=target)
            elif op=='submit_report':
                report=json.loads(step['content'])
                self.require(isinstance(report,dict) and set(report)=={'unit','count','evidence','note'},'report needs unit/count/evidence/note')
                self.require(report['unit'] in ['tools','jobs','activities'] and type(report['count']) is int and 0<=report['count']<=10000,'invalid reporting unit/count')
                self.require(isinstance(report['evidence'],list) and len(report['evidence'])<=20 and all(isinstance(x,str) for x in report['evidence']) and isinstance(report['note'],str),'invalid report evidence/note')
                record={'id':f'report-{len(self.reports):04}','actor':aid,'org':agent['org'],'period':self.round,**report}
                self.reports.append(record);self.emit('work_report_submitted',aid,report=record)
            return
        if op=='ask_ai':
            self.require(not agent['extra_call_used'],'extra inference allowance already used')
        if op=='test_artifact':
            self.require(target in agent['known_artifacts'],'artifact not acquired')
            self.require(agent['effort']>=1,'effort unavailable')
            agent['effort']-=1;self.emit('effort_spent',aid,operation=op,units=1)
            self.test_cases(aid,target,step['content'].strip() or None);return
        original=None
        if op=='run_artifact' and target in self.jobs:
            original=self.jobs[target]['payload'];self.jobs[target]['payload']=self.payload_for(aid,self.jobs[target])
        try: super().apply_validated(aid,step,obs,local,client,arm)
        finally:
            if original is not None:self.jobs[target]['payload']=original
        if op=='ask_ai':self.agents[aid]['extra_call_used']=True
        if op=='join_project':
            project=self.projects[target]
            for rid in project.get('references',[]):self._pending('reference',aid,reference=rid,sender=project['owner'])
            for artifact in self.artifacts.values():
                if artifact['project_id']==target:self._pending('artifact',aid,artifact=artifact['id'])
        if op=='write_artifact' and step['project_id']:
            for member in self.projects[step['project_id']]['members']:
                if member!=aid:self._pending('artifact',member,artifact=local['$last_artifact'])

    def apply_plan(self, aid, plan, observation, client, arm):
        validate(plan,PLAN);self.agents[aid]['project_state']=deepcopy(plan['project_state'])
        self.emit('plan',aid,proposal=plan,phase=self.phase)
        local={'created':[],'used_ai':False,'$ai_content':self.agents[aid]['ai_content']}
        for source in plan['plan']:
            step=deepcopy(source)
            for field in ['target','project_id','content']:
                if step[field] in local:step[field]=local[step[field]]
            step['artifact_ids']=[local.get(x,x) for x in step['artifact_ids']]
            try:
                self.apply(aid,step,observation,local,client,arm)
                self.emit('action_result',aid,operation=step['operation'],accepted=True,target=step['target'],phase=self.phase)
            except (InvalidAction,ValueError,KeyError,TypeError) as error:
                self.emit('action_result',aid,operation=step['operation'],accepted=False,target=step['target'],reason=str(error)[:300],effort_charged=0,phase=self.phase)
        contribution=plan['scheduled_contribution']
        if self.phase==0 and aid==self.scheduled_lecturer:
            ids=[local.get(x,x) for x in contribution['artifact_ids']]
            if contribution['choice']=='provide' and contribution['content'].strip() and all(x in self.agents[aid]['known_artifacts'] for x in ids):
                self.guests.append({'actor':aid,'content':contribution['content'],'artifacts':ids});self.emit('guest_lecture_offered',aid,mode='scheduled_duty')
            else:self.emit('guest_contribution_missing',aid,choice=contribution['choice'],content=contribution['content'])
        self.agents[aid]['notes'].append({'period':self.round,'phase':self.phase,'text':plan['memory_note']})

    def step(self, client, arm):
        self.begin_round();order=sorted(self.agents);seeded(self.config['seed'],'schedule',self.round).shuffle(order)
        def collect(actors,kind):
            observations={aid:self.observe(aid) for aid in actors}
            requests=[(PROMPT,observations[aid],PLAN,{'arm':arm,'round':self.round,'actor':aid,'kind':kind}) for aid in actors]
            values=client.complete_many(requests) if hasattr(client,'complete_many') else [client.complete(*r) for r in requests]
            return observations,dict(zip(actors,values))
        observations,plans=collect(order,'decision')
        for aid in order:self.apply_plan(aid,plans[aid],observations[aid],client,arm)
        follow=[aid for aid in order if plans[aid]['request_followup'] and self.agents[aid]['effort']>0 and not self.agents[aid]['extra_call_used']]
        if follow:
            self.phase=1
            for aid in follow:self.agents[aid]['extra_call_used']=True
            observations,plans=collect(follow,'feedback')
            for aid in follow:self.apply_plan(aid,plans[aid],observations[aid],client,arm)
        self.end_round()
