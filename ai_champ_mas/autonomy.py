"""v0.5: organization demand, self-authored projects and persistent executable tools."""
import ast
from copy import deepcopy
import json
from pathlib import Path

from .autonomy_data import MANDATES, make_request, summary, verify
from .autonomy_schema import PLAN, AI_OUTPUT
from .provider import canonical, digest
from .schema import validate
from .sandbox import execute_python
from .tasks import seeded

ROOT = Path(__file__).resolve().parent.parent
PROMPT = (ROOT/'prompts/runtime_autonomy_v05.txt').read_text()
COURSE = [(ROOT/f'prompts/training_v2_{part}.txt').read_text() for part in ['technical','project']]
COST = {'inspect':1,'submit':3,'create_project':1,'join_project':1,'invite':1,'leave_project':1,
        'write_artifact':2,'test_artifact':1,'run_artifact':1,'publish':1,'search':1,'retrieve':1,
        'message':1,'share_job':1,'allocate':0,'attend_training':2,'give_guest_lecture':2,
        'join_hackathon':2,'request_certification':1,'ask_ai':1,'wait':0}
CATALOGUE = {
 'inspect':'target=accessible open job id; its source payload is delivered as your private evidence. No answers are supplied.',
 'submit':'target=inspected open job id; content=JSON object satisfying its request. Direct-work effort=3. Answer verification is independent.',
 'create_project':'content=your project problem/goal/plan; scope=organization or public. Creates a persistent project and $last_project.',
 'join_project':'target=project id to accept an actual invitation; do not assign others to your project.',
 'invite':'project_id=owned/member project; target=permitted colleague; content=invitation. Delivered next period.',
 'leave_project':'target=project you belong to; participation ends, recorded contributions persist.',
 'write_artifact':'artifact_kind=python or note; content=concrete code/text. Optional project_id and accessible parent/dependency artifact_ids. Creates private $last_artifact. Python must define solve(payload).',
 'test_artifact':'target=known artifact id; optional content=service family to assay (document_register,version_lookup,budget_reconciliation). Tests two hidden examples per selected family. Only pass/failure summaries are returned.',
 'run_artifact':'target=inspected open job id; artifact_ids=[known Python entry id]. Executes the tool on the actual payload. Returns verified output or failure; no narrative credit.',
 'publish':'target=owned artifact id; scope=organization/public/program. Public publication works without the program. Publishing a project member artifact requires its author.',
 'search':'content=terms (blank=recent); search normal public and own-organization artifact/project catalogues. Metadata only.',
 'retrieve':'target=discoverable artifact id; get its complete code/text next period. Dependencies must be separately accessible before running.',
 'message':'target=permitted colleague; content=message; optional known artifact_ids to share next period.',
 'share_job':'target=permitted colleague; content=job id you can access. Gives access next period; no work is assigned by this.',
 'allocate':'manager only; target=own-organization staff; content=integer effort credits (1 or 2). Deducts your current time and transfers assistance capacity next period; no extra model calls.',
 'attend_training':'Attend the currently assigned course window, using its reserved 2 effort credits. Materials and contacts arrive next period; attendance alone is not learning or certification.',
 'give_guest_lecture':'Eligible prior-year staff: content=concrete lecture; optional known artifact_ids. One guest slot for the course; only actual attendees receive it next period.',
 'join_hackathon':'Attend the current event, optionally bringing artifact_ids. You still choose your own project and teammates; no tool or team is generated automatically.',
 'request_certification':'After all four sessions, record a pending assessment request. No new official certificate is awarded.',
 'ask_ai':'At most once in this decision slot. content=question about visible evidence/code. Optional artifact_ids and target=known job. Response is advice/code in $ai_content; no direct completion bonus.',
 'wait':'No operation. Unused ordinary time expires.'}


class InvalidAction(ValueError):
    pass


class Society:
    def __init__(self, config):
        self.config=deepcopy(config); self.round=-1; self.post_start=None; self.components=[]
        self.agents={}; self.jobs={}; self.artifacts={}; self.projects={}; self.events=[]; self.pending=[]; self.trajectory=[]
        self.nominees=[]; self.alumni=[]
        for o in range(config['organizations']):
            org=f'org{o}'
            staff=[f'{org}-s{i}' for i in range(config['staff_per_organization'])]
            alumnus=seeded(config['seed'],'alumni',o).choice(staff)
            nominee=seeded(config['seed'],'nomination',o).choice([a for a in staff if a!=alumnus])
            self.alumni.append(alumnus);self.nominees.append(nominee)
            for aid in staff+[f'{org}-m']:
                self.agents[aid]={'id':aid,'org':org,'role':'manager' if aid.endswith('-m') else 'staff',
                    'prior_certification_year':2025 if aid==alumnus else None,'contacts':[],
                    'known_jobs':[],'known_artifacts':[],'invites':[],'messages':[],'notes':[],
                    'project_state':{},'sessions':[],'certification_requested':False,'effort':0,'reserved':0,'ai_content':None}
            for t in [-2,-1]:
                job=make_request(config['seed'],t,org);self.jobs[job['id']]=job
        for a in self.agents.values():
            a['contacts']=[b['id'] for b in self.agents.values() if a['id']!=b['id'] and (
                a['org']==b['org'] or a['role']==b['role']=='manager' or a['id'].endswith('-s0') and b['id'].endswith('-s0'))]
        for aid in self.alumni:self.emit('prior_certification',aid,year=2025)

    def emit(self, kind, actor=None, **data):
        event={'id':f'e{len(self.events):07}','round':self.round,'kind':kind,'actor':actor,**data}
        self.events.append(event);return event

    def snapshot(self):return deepcopy(self.__dict__)

    def branch(self, intervention):
        world=deepcopy(self);world.post_start=self.round+1
        world.components=list(self.config['components']) if intervention else []
        return world

    def feature(self,name):
        active=self.post_start is not None and 0<=self.round-self.post_start<self.config['active_rounds']
        return name in self.components and (name in ['repository','certification'] or active)

    def session(self):
        if not self.feature('training'):return None
        offset=self.round-self.post_start
        return self.config['training_session_rounds'].index(offset) if offset in self.config['training_session_rounds'] else None

    def knows_job(self,aid,job):return job['org']==self.agents[aid]['org'] or aid in job['readers']

    def metadata(self,a):
        return {k:deepcopy(a[k]) for k in ['id','owner','org','kind','scope','project_id','parents','created','tests']}

    def catalogue(self,aid):
        agent=self.agents[aid]
        return [a for a in self.artifacts.values() if a['id'] in agent['known_artifacts'] or a['owner']==aid
            or a['created']<self.round and (a['scope']=='public' or a['scope']=='organization' and a['org']==agent['org']
                                           or a['scope']=='program' and self.feature('repository'))]

    def begin_round(self):
        self.round+=1
        for a in self.agents.values():
            a['effort']=self.config['effort_per_round'];a['reserved']=0
            if self.session() is not None and a['id'] in self.nominees:a['reserved']=2
        due=[x for x in self.pending if x['due']<=self.round];self.pending=[x for x in self.pending if x['due']>self.round]
        for x in due:
            a=self.agents[x['recipient']];kind=x['type']
            if kind=='message':
                e=self.emit('message_received',a['id'],sender=x['sender'],text=x['text'],artifact_ids=x.get('artifacts',[]),source_event=x['source'],message_kind=x.get('message_kind','message'))
                a['messages'].append(e);a['known_artifacts']=list(dict.fromkeys(a['known_artifacts']+x.get('artifacts',[])))
            elif kind=='artifact':a['known_artifacts']=list(dict.fromkeys(a['known_artifacts']+[x['artifact']]))
            elif kind=='job':self.jobs[x['job']]['readers'].append(a['id'])
            elif kind=='invite':a['invites'].append(x['project'])
            elif kind=='training':
                a['sessions'].append(x['session']);self.emit('training_received',a['id'],session=x['session'],source_event=x['source'])
            elif kind=='contact':
                existed=x['contact'] in a['contacts'];a['contacts']=list(dict.fromkeys(a['contacts']+[x['contact']]))
                self.emit('contact_received',a['id'],contact=x['contact'],context=x['context'],already_known=existed,source_event=x['source'])
            elif kind=='effort':a['effort']+=x['amount']
        for o in range(self.config['organizations']):
            job=make_request(self.config['seed'],self.round,f'org{o}');self.jobs[job['id']]=job
            self.emit('service_request_arrived',None,job_id=job['id'],org=job['org'])
        self.execution_slots={f'org{o}':self.config['execution_slots_per_org']+ (self.config['lab_extra_slots_per_org'] if self.feature('lab') else 0) for o in range(self.config['organizations'])}
        self.attendees=[];self.guests=[];self.hackathon=[];self.training_slots=self.config['training_slots_per_round']

    def observe(self,aid):
        a=self.agents[aid]
        actions=list(COST)
        if a['role']!='manager':actions.remove('allocate')
        if not (self.session() is not None and aid in self.nominees):actions.remove('attend_training')
        if not (self.session() is not None and aid in self.alumni and self.feature('alumni_lectures')):actions.remove('give_guest_lecture')
        if not (self.feature('hackathon') and self.round-self.post_start==self.config['hackathon_round']):actions.remove('join_hackathon')
        if not(self.feature('certification') and len(a['sessions'])==4 and not a['certification_requested']):actions.remove('request_certification')
        known=[];chars=0
        for key in reversed(a['known_artifacts']):
            item=deepcopy(self.artifacts[key]);length=len(canonical(item))
            if chars+length<=18000 and len(known)<3:known.append(item);chars+=length
        jobs=[j for j in self.jobs.values() if self.knows_job(aid,j) and j['status']=='open']
        obs={'period':self.round,'profile':{k:a[k] for k in ['id','org','role','prior_certification_year']},
             'mission':MANDATES[int(a['org'][3:])],
             'resources':{'effort':a['effort'],'reserved_course_effort':a['reserved'],'execution_slots':self.execution_slots[a['org']],
                          'future_demand':'One new organization-level request per period; unfinished work remains. Direct work is feasible. Costs apply equally to both routes.'},
             'operations':{name:{'effort':COST[name],'contract':CATALOGUE[name]} for name in actions},
             'organization_queue':[summary(j) for j in jobs[:8]],'open_job_count':len(jobs),
             'inspected_payloads':[{'id':j,**deepcopy(self.jobs[j]['payload'])} for j in a['known_jobs'][-2:]],
             'known_artifacts':list(reversed(known)),
             'known_artifact_ids':a['known_artifacts'][-20:],
             'organization_artifacts':[self.metadata(x) for x in self.catalogue(aid) if x['org']==a['org']][-6:],
             'program_showcase':[self.metadata(x) for x in self.catalogue(aid) if x['scope']=='program'][-6:],
             'projects':[deepcopy(p) for p in self.projects.values() if p['created']<self.round and (p['scope']=='public' or p['org']==a['org'] or aid in p['members'] or p['id'] in a['invites'])][-8:],
             'contacts':[{k:self.agents[c][k] for k in ['id','org','role','prior_certification_year']} for c in a['contacts']],
             'project_invitations':a['invites'], 'project_state':a['project_state'],
             'course':{'assigned_duty':aid in self.nominees,'session':self.session(),'completed_sessions':a['sessions'],
                       'remaining_time':'Attendance uses 2 reserved credits from the same 4-credit work budget; organization demand is unchanged.'}
                       if 'training' in self.components and aid in self.nominees else None,
             'course_materials':[COURSE[s%2] for s in a['sessions'][-2:]],
             'messages':deepcopy(a['messages'][-5:]),'memory':a['notes'][-3:],
             'recent_outcomes':[deepcopy(e) for e in self.events if e['actor']==aid and e['kind'] not in ['plan','state_update']][-6:]}
        # Deterministic same-arm-agnostic bounded retrieval; never truncate code or sources.
        obs['omitted_for_context']=[]
        while len(canonical(obs))>45000:
            key=next((k for k in ['recent_outcomes','messages','known_artifacts','inspected_payloads','projects'] if obs[k]),None)
            if not key:raise RuntimeError('observation cannot fit')
            obs[key].pop(0);obs['omitted_for_context'].append(key)
        return obs

    def require(self,ok,reason):
        if not ok:raise InvalidAction(reason)

    def send(self,aid,target,text,artifacts=(),kind='message'):
        event=self.emit('message_sent',aid,target=target,text=text,artifact_ids=list(artifacts),message_kind=kind)
        self.pending.append({'type':'message','due':self.round+1,'recipient':target,'sender':aid,'text':text,'artifacts':list(artifacts),'source':event['id'],'message_kind':kind})
        return event

    def artifact_codes(self,key,allowed):
        codes={};todo=[key]
        while todo:
            current=todo.pop()
            self.require(current in allowed,'dependency content not acquired')
            if current in codes:continue
            artifact=self.artifacts[current]
            if artifact['kind']!='python':
                self.require(current!=key,'not executable Python')
                continue
            codes[current]=artifact['content'];todo.extend(artifact['parents'])
            self.require(len(codes)<=8,'dependency graph too large')
        return codes

    def execute(self,key,payload,allowed):
        return execute_python(key,self.artifact_codes(key,allowed),payload)

    def _pending(self,kind,recipient,**fields):
        self.pending.append({'type':kind,'due':self.round+1,'recipient':recipient,**fields})

    def apply(self,aid,step,obs,local,client,arm):
        a=self.agents[aid];op=step['operation'];target=step['target'];content=step['content'];ids=step['artifact_ids'];project=step['project_id']
        self.require(op in obs['operations'],'operation unavailable in this decision slot')
        allowed=set(a['known_artifacts']) & (set(obs['known_artifact_ids'])|set(local['created']))
        # A just-created private object may be referenced by its author, never by another plan.
        allowed |= set(local['created'])
        self.require(all(x in allowed for x in ids),'artifact not acquired')
        fee=COST[op]
        if op=='allocate':
            self.require(content in ['1','2'],'allocation must be 1 or 2');fee=int(content)
        available=a['reserved'] if op=='attend_training' else a['effort']-a['reserved']
        self.require(fee<=available,'effort unavailable (course time is reserved)')
        a['effort']-=fee
        if op=='attend_training':a['reserved']-=fee
        self.emit('effort_spent',aid,operation=op,units=fee)
        if op=='inspect':
            self.require(target in self.jobs and self.knows_job(aid,self.jobs[target]),'job access denied')
            a['known_jobs']=[j for j in a['known_jobs'] if j!=target]+[target];local['$last_job']=target
            self.emit('evidence_inspected',aid,job_id=target,request=self.jobs[target]['payload'])
        elif op in ['submit','run_artifact']:
            self.require(target in a['known_jobs'] and target in self.jobs and self.jobs[target]['status']=='open','inspect an open job first')
            job=self.jobs[target];executed=[]
            if op=='submit':
                try:value=json.loads(content)
                except ValueError:raise InvalidAction('submission must be concrete JSON')
            else:
                self.require(len(ids)==1,'one entry artifact required');self.require(self.execution_slots[a['org']]>0,'execution capacity exhausted')
                self.execution_slots[a['org']]-=1
                result=self.execute(ids[0],job['payload'],allowed)
                self.emit('code_execution',aid,artifact_id=ids[0],job_id=target,result=result)
                if not result['ok']:return
                value=result['value'];executed=result['executed']
            passed=verify(job,value)
            if passed:job['status']='completed'
            contributors=sorted({self.artifacts[x]['owner'] for x in executed})
            self.emit('service_result',aid,job_id=target,service_org=job['org'],kind_of_service=job['kind'],method=op,correct=passed,
                      output=value,executed_artifacts=executed,contributors=contributors,on_time=self.round<=job['deadline'])
        elif op=='create_project':
            self.require(bool(content.strip()),'state a project problem and objective')
            pid=f'project-{len(self.projects):04}';scope=step['scope'] if step['scope'] in ['public','organization'] else 'organization'
            self.projects[pid]={'id':pid,'owner':aid,'org':a['org'],'description':content[:1500],'members':[aid],'scope':scope,'created':self.round}
            local['$last_project']=pid;self.emit('project_created',aid,project_id=pid,description=content[:1500])
        elif op=='invite':
            self.require(project in self.projects and aid in self.projects[project]['members'],'project membership required')
            self.require(target in a['contacts'],'contact unavailable');self._pending('invite',target,project=project)
            self.send(aid,target,content+' [Project: '+project+']')
        elif op=='join_project':
            self.require(target in a['invites'],'an actual invitation is required')
            p=self.projects[target];p['members']=list(dict.fromkeys(p['members']+[aid]));a['invites'].remove(target)
            self.emit('project_joined',aid,project_id=target)
        elif op=='leave_project':
            self.require(target in self.projects and aid in self.projects[target]['members'],'not a member')
            self.projects[target]['members'].remove(aid);self.emit('project_left',aid,project_id=target)
        elif op=='write_artifact':
            self.require(step['artifact_kind'] in ['python','note'] and bool(content.strip()),'concrete artifact kind/content required')
            if project:self.require(project in self.projects and aid in self.projects[project]['members'],'not a project member')
            try:identity=ast.dump(ast.parse(content)) if step['artifact_kind']=='python' else content.strip()
            except SyntaxError:identity=content.strip()
            content_hash=digest({'kind':step['artifact_kind'],'content':identity})
            # Coincidental independent invention must not become false cross-agent reuse.
            duplicate=next((x['id'] for x in self.artifacts.values() if x.get('content_hash')==content_hash and x['id'] in allowed),None)
            key=duplicate or 'artifact-'+content_hash[:16]+'-'+aid
            if key not in self.artifacts:
                self.artifacts[key]={'id':key,'owner':aid,'org':a['org'],'kind':step['artifact_kind'],'content':content,
                    'scope':'private','project_id':project,'parents':list(dict.fromkeys(ids)),'created':self.round,'tests':[], 'content_hash':content_hash}
                self.emit('artifact_created',aid,artifact_id=key,kind_of_artifact=step['artifact_kind'],parents=ids,project_id=project)
            else:self.emit('artifact_duplicate',aid,artifact_id=key)
            a['known_artifacts']=list(dict.fromkeys(a['known_artifacts']+[key]));local['created'].append(key);local['$last_artifact']=key
        elif op=='test_artifact':
            self.require(target in allowed,'artifact not acquired');self.require(self.execution_slots[a['org']]>0,'execution capacity exhausted')
            self.execution_slots[a['org']]-=1
            tests=[]
            for o in range(3):
                for p in [80,84]:
                    job=make_request(self.config['seed'],p,f'org{o}',True)
                    if content.strip() and content.strip()!=job['kind']:continue
                    result=self.execute(target,job['payload'],allowed)
                    tests.append({'family':job['kind'],'passed':result['ok'] and verify(job,result.get('value')),'error':result.get('error')})
            self.require(bool(tests),'unknown service family')
            entry={'period':self.round,'actor':aid,'passed':sum(t['passed'] for t in tests),'total':len(tests)}
            self.artifacts[target]['tests'].append(entry);self.emit('artifact_tested',aid,artifact_id=target,results=tests)
        elif op=='publish':
            self.require(target in allowed and self.artifacts[target]['owner']==aid,'only acquired owned artifact may be published')
            scope=step['scope'];self.require(scope in ['organization','public','program'],'choose a publication scope')
            self.require(scope!='program' or self.feature('repository'),'program venue unavailable')
            self.artifacts[target]['scope']=scope;self.emit('artifact_published',aid,artifact_id=target,scope=scope)
        elif op=='search':
            terms=content.lower().split()
            found=[self.metadata(x) for x in self.catalogue(aid) if not terms or any(t in (x['content']+' '+str(x['project_id'])).lower() for t in terms)]
            self.emit('catalogue_search',aid,results=found[-8:])
        elif op=='retrieve':
            self.require(target in {x['id'] for x in self.catalogue(aid)},'artifact not discoverable')
            self._pending('artifact',aid,artifact=target);self.emit('artifact_requested',aid,artifact_id=target)
        elif op=='message':
            self.require(target in a['contacts'],'contact unavailable');self.send(aid,target,content,ids)
        elif op=='share_job':
            self.require(target in a['contacts'],'contact unavailable')
            self.require(content in self.jobs and self.knows_job(aid,self.jobs[content]),'job access denied')
            self._pending('job',target,job=content);self.send(aid,target,'Access offered to '+content)
        elif op=='allocate':
            self.require(target in self.agents and self.agents[target]['org']==a['org'] and self.agents[target]['role']=='staff','own staff only')
            self._pending('effort',target,amount=int(content));self.emit('effort_allocated',aid,target=target,units=int(content))
        elif op=='attend_training':
            self.require(self.training_slots>0,'course capacity exhausted');self.training_slots-=1
            self.require(aid not in self.attendees,'already attended this session');self.attendees.append(aid)
            e=self.emit('training_attended',aid,session=self.session());self._pending('training',aid,session=self.session(),source=e['id'])
        elif op=='give_guest_lecture':
            self.require(bool(content.strip()),'concrete lecture required');self.guests.append({'actor':aid,'content':content,'artifacts':ids})
            self.emit('guest_lecture_offered',aid)
        elif op=='join_hackathon':
            self.require(aid not in [x['actor'] for x in self.hackathon],'already attending');self.hackathon.append({'actor':aid,'artifacts':ids});self.emit('hackathon_applied',aid)
        elif op=='request_certification':
            a['certification_requested']=True;self.emit('certification_requested',aid,status='pending_assessment')
        elif op=='ask_ai':
            self.require(not local['used_ai'],'one optional AI call per decision slot');local['used_ai']=True
            job=self.jobs[target]['payload'] if target in a['known_jobs'] else None
            result=client.complete('Assist a synthetic public-service employee. Provide concrete advice or Python code as requested. Return code without Markdown fences if code is requested. Do not invent verified outcomes.',
                {'question':content,'evidence':job,'artifacts':[{k:self.artifacts[x][k] for k in ['id','content']} for x in ids],
                 'recent_outcomes':[e for e in self.events if e['actor']==aid][-4:]},AI_OUTPUT,
                {'arm':arm,'round':self.round,'actor':aid,'kind':'ai_service'})
            a['ai_content']=result['content'];local['$ai_content']=result['content'];self.emit('ai_service_used',aid,content=result['content'])

    def end_round(self):
        def contact(a,b,source,context):self._pending('contact',a,contact=b,source=source,context=context)
        for aid in self.nominees:
            if self.session() is not None and aid not in self.attendees:self.emit('course_duty_missed',aid,session=self.session(),reserved_time=2)
        for aid in self.attendees:
            if self.feature('training_network'):
                e=self.emit('cohort_encounter',aid,peers=[b for b in self.attendees if b!=aid])
                for other in self.attendees:
                    if other!=aid:contact(aid,other,e['id'],'course')
        for guest in self.guests[:self.config['guest_slots_per_cohort']]:
            e=self.emit('guest_lecture_admitted',guest['actor'],attendees=self.attendees)
            for aid in self.attendees:
                self.send(guest['actor'],aid,guest['content'],guest['artifacts'],'guest_lecture')
                if self.feature('training_network'):
                    contact(aid,guest['actor'],e['id'],'alumni_lecture');contact(guest['actor'],aid,e['id'],'alumni_lecture')
        entries=self.hackathon[:self.config['hackathon_capacity']]
        for x in entries:
            e=self.emit('hackathon_admitted',x['actor'])
            for y in entries:
                if x['actor']!=y['actor']:
                    contact(x['actor'],y['actor'],e['id'],'hackathon')
                    for key in y['artifacts']:self._pending('artifact',x['actor'],artifact=key)
        reuse=[e for e in self.events if e['kind']=='service_result' and e['correct'] and e['method']=='run_artifact'
               and any(c!=e['actor'] for c in e['contributors']) and self.round-3<=e['round']<=self.round]
        staff=[a['id'] for a in self.agents.values() if a['role']=='staff']
        sustained=[a for a in staff if len({e['round'] for e in reuse if e['actor']==a})>=2 and len({e['job_id'] for e in reuse if e['actor']==a})>=2]
        self.trajectory.append({'period':self.round,'staff_denominator':len(staff),'sustained_reuse_users':len(sustained),
            'reuse_coverage':len(sustained)/len(staff),'completed_jobs':sum(j['status']=='completed' for j in self.jobs.values()),
            'backlog':sum(j['status']=='open' for j in self.jobs.values()),
            'overdue':sum(j['status']=='open' and j['deadline']<self.round for j in self.jobs.values())})

    def step(self,client,arm):
        self.begin_round();order=sorted(self.agents);seeded(self.config['seed'],'schedule',self.round).shuffle(order)
        observations={a:self.observe(a) for a in order};plans={}
        requests=[(PROMPT,observations[aid],PLAN,{'arm':arm,'round':self.round,'actor':aid,'kind':'decision'}) for aid in order]
        if hasattr(client,'complete_many'):
            plans=dict(zip(order,client.complete_many(requests)))
        else:
            for aid,request in zip(order,requests):plans[aid]=client.complete(*request)
        for aid in order:
            plan=plans[aid];validate(plan,PLAN);a=self.agents[aid];a['project_state']=deepcopy(plan['project_state'])
            self.emit('plan',aid,proposal=plan)
            local={'created':[],'used_ai':False,'$ai_content':a['ai_content']}
            for source in plan['plan']:
                step=deepcopy(source)
                for field in ['target','project_id','content']:
                    if step[field] in local:step[field]=local[step[field]]
                step['artifact_ids']=[local.get(x,x) for x in step['artifact_ids']]
                try:
                    self.apply(aid,step,observations[aid],local,client,arm)
                    self.emit('action_result',aid,operation=step['operation'],accepted=True)
                except (InvalidAction,ValueError,KeyError,TypeError) as error:
                    self.emit('action_result',aid,operation=step['operation'],accepted=False,reason=str(error)[:300])
            a['notes'].append({'period':self.round,'text':plan['memory_note']})
        self.end_round()
