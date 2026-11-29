"""v0.8: neutral discovery, versioned preparation, feedback and optional joint work."""
from collections import Counter
from copy import deepcopy
import json
from .autonomy_v07 import Society as Previous, ROOT, reference, FAMILIES
from .autonomy_v08_schema import PLAN
from .provider import canonical
from .schema import validate
from .tasks import seeded

PROMPT=(ROOT/'prompts/runtime_autonomy_v08.txt').read_text()
CONTRACTS={
 'prepare_artifact':(1,'target=acquired Python version. One-time preparation per actor/version, including dependencies. Required equally for your own and borrowed code before test, run or service proposal; no correctness bonus.'),
 'revise_artifact':(1,'target=acquired Python version; content=JSON list of 1..4 {old,new} unique exact replacements; description=new purpose/limits. Creates your private immutable $last_artifact. Changed characters <=320 and <=25% of old length cost1; larger edits cost2. Retains existing dependencies and records derivation separately. No automatic publication or deployment.'),
 'open_issue':(1,'target=known artifact; content=your question/failure/request. Creates $last_issue. Visible to its owner and actors who have acquired it; no job payload or request is generated automatically. Helping is optional.'),
 'respond_issue':(1,'target=visible issue; content=your response. Optional known artifact_ids attach code to the requester next period. Reply does not resolve a job or guarantee a repair.'),
 'open_work_item':(1,'target=joined project id; content=your proposed work item/partial finding. Creates $last_item. Nobody is assigned work. Members can contribute notes and evidence.'),
 'update_work_item':(1,'target=joined project work item; content=JSON {status:open|working|done|abandoned,note:string}. Optional known artifact_ids record your contribution. Status is a self-report, not verified completion; no free work or skill.'),
 'stage_service_revision':(1,'target=owned or joined-project service in your organization; artifact_ids=[prepared replacement version], content=reason. Stages a pending version. Old service state continues until the pending version is tested and your manager approves it; no automatic code swap.')}


def edit_content(old, edits):
    if not isinstance(edits,list) or not 1<=len(edits)<=4:raise ValueError('provide1..4 exact replacements')
    new=old;changed=0
    for e in edits:
        if not isinstance(e,dict) or set(e)!={'old','new'} or not all(isinstance(v,str) for v in e.values()):raise ValueError('replacement needs old/new strings')
        a,b=e['old'],e['new']
        if not a or new.count(a)!=1 or a==b:raise ValueError('old text must occur exactly once and change')
        prefix=0
        while prefix<min(len(a),len(b)) and a[prefix]==b[prefix]:prefix+=1
        suffix=0
        while suffix<min(len(a),len(b))-prefix and a[-1-suffix]==b[-1-suffix]:suffix+=1
        changed+=max(len(a)-prefix-suffix,len(b)-prefix-suffix)
        new=new.replace(a,b,1)
    if len(new)>10000:raise ValueError('revised content exceeds schema limit')
    return new,changed,1 if changed<=320 and changed<=max(1,len(old))*0.25 else 2


class Society(Previous):
    def __init__(self,c):
        super().__init__(c);self.issues={};self.work_items={}
        for agent in self.agents.values():agent.update(prepared_artifacts=[],code_focus=None)

    def metadata(self,artifact):
        result=super().metadata(artifact)
        result['test_count_total']=len(result['tests']);result['tests']=result['tests'][-4:]
        return result

    def begin_round(self):
        due=[deepcopy(x) for x in self.pending if x['due']<=self.round+1 and x['type'] in ['artifact','message']]
        super().begin_round()
        for x in due:
            ids=[x['artifact']] if x['type']=='artifact' else x.get('artifacts',[])
            agent=self.agents[x['recipient']]
            for key in ids:
                agent['known_artifacts']=[k for k in agent['known_artifacts'] if k!=key]+[key]
                agent['code_focus']=key

    def test_cases(self,aid,artifact,family=None):
        result=super().test_cases(aid,artifact,family)
        rid=reference(self.agents[aid]['org'],max(0,self.round//self.config['reference_change_periods']))['id']
        cases=self.events[-1]['results']
        result['by_family']={name:{'passed':sum(t['passed'] for t in cases if t['family']==name),'cases':sum(t['family']==name for t in cases)} for name in sorted({t['family'] for t in cases})}
        result.update(organization=self.agents[aid]['org'],families=[family] if family else list(FAMILIES),
                      reference_id=rid,reference_available=rid in self.agents[aid]['reference_ids'])
        self.artifacts[artifact]['tests'][-1].update(result)
        self.emit('test_scope_recorded',aid,artifact_id=artifact,scope=deepcopy(result))
        return result

    def usage_ledger(self):
        ledger={k:{'run_attempts':0,'runtime_errors':0,'correct_jobs':0,'other_user_correct_jobs':0,
                   'other_org_correct_jobs':0,'test_batches':0,'support_requests':0,'support_replies':0,
                   'last_use_period':None} for k in self.artifacts}
        roots={}
        for e in self.events:
            if e['kind']=='code_execution':
                key=e['artifact_id'];row=ledger[key];row['run_attempts']+=1
                row['runtime_errors']+=not e['result']['ok'];row['last_use_period']=e['round']
                roots[(e['round'],e['actor'],e['job_id'])]=key
            elif e['kind']=='service_result' and e['method'] in ['run_artifact','deployed_service'] and e['correct']:
                key=roots.get((e['round'],e['actor'],e['job_id']))
                if key is not None:
                    row=ledger[key];row['correct_jobs']+=1
                    row['other_user_correct_jobs']+=e['actor']!=self.artifacts[key]['owner']
                    row['other_org_correct_jobs']+=self.agents[e['actor']]['org']!=self.artifacts[key]['org']
            elif e['kind']=='artifact_tested':ledger[e['artifact_id']]['test_batches']+=1
            elif e['kind'] in ['support_issue_opened','support_issue_response']:
                ledger[e['artifact_id']]['support_requests' if e['kind']=='support_issue_opened' else 'support_replies']+=1
        return ledger

    def issue_visible(self,aid,issue):
        artifact=self.artifacts[issue['artifact']]
        return (issue['created']<self.round or issue['requester']==aid) and (aid in [issue['requester'],artifact['owner']] or issue['artifact'] in self.agents[aid]['known_artifacts'])

    def observe(self,aid):
        obs=super().observe(aid);a=self.agents[aid];ledger=self.usage_ledger()
        obs['operations'].update({op:{'effort':fee,'contract':contract} for op,(fee,contract) in CONTRACTS.items()})
        obs['operations']['search']['contract']='Search descriptions, source text and project descriptions with space-separated OR keywords. Blank lists recent discoverable entries. Metadata only; no private access is granted.'
        obs['operations']['retrieve']['contract']='target=discoverable artifact id; full content arrives NEXT period, and this version becomes recent/focused even if already known. Preparation is separate.'
        obs['operations']['test_service']['contract']+=' If a pending revision exists, test that candidate rather than the active version; preparation is required.'
        if 'review_service' in obs['operations']:obs['operations']['review_service']['contract']+=' A pending revision needs its own recorded test; approval atomically deploys that revision next period.'
        obs['prepared_artifact_ids']=list(a['prepared_artifacts'])
        focus=a['code_focus']
        if focus in a['known_artifacts'] and focus not in [x['id'] for x in obs['known_artifacts']]:
            art=deepcopy(self.artifacts[focus]);art['tests']=art['tests'][-4:]
            obs['known_artifacts']=(obs['known_artifacts']+[art])[-3:]
        for art in obs['known_artifacts']:art['tests']=art['tests'][-4:]
        for name in ['known_artifacts','organization_artifacts','program_showcase']:
            for art in obs[name]:
                art['recorded_use']=deepcopy(ledger[art['id']]);art['revision_of']=self.artifacts[art['id']].get('revision_of')
        owned=[k for k,v in self.artifacts.items() if v['owner']==aid][-8:]
        obs['own_artifact_usage']=[{'artifact_id':k,**ledger[k]} for k in owned]
        obs['feedback_meaning']='Counts are actual logged root-tool runs, tests and voluntary support actions, not quality endorsements or estimated labor savings. No actor identity, payload or output is disclosed by aggregate cross-organization use counts.'
        obs['organization_workloads']=[{'org':f'org{o}','mission':['Resident-service administration','Regulatory and records support','Budget and program administration'][o],
            'expected_new_requests_per_period':self.config['jobs_per_org_period'],
            'recent_arrival_families':dict(Counter(j['kind'] for j in self.jobs.values() if j['org']==f'org{o}' and self.round-3<=j['created']<=self.round))}
            for o in range(self.config['organizations'])]
        obs['workload_directory_note']='Modeled public aggregate demand directory available equally in N/I; no other organization job records, answers or private outputs are revealed.'
        obs['support_issues']=[{**deepcopy(x),'responses':[deepcopy(y) for y in x['responses'] if y['period']<self.round or y['actor']==aid]} for x in self.issues.values() if self.issue_visible(aid,x)][-6:]
        obs['project_work_items']=[{**deepcopy(x),'contributions':[deepcopy(y) for y in x['contributions'] if y['period']<self.round or y['actor']==aid]} for x in self.work_items.values() if aid in self.projects[x['project']]['members'] and (x['created']<self.round or x['author']==aid)][-6:]
        searches=[e for e in self.events if e['actor']==aid and e['kind']=='catalogue_search']
        obs['last_search']=deepcopy(searches[-1]) if searches else None
        obs['cost_assumptions']={'new_code':2,'small_exact_revision':1,'larger_revision':2,'preparation_per_actor_version':1,
            'search':1,'retrieve':1,'support_message':1,'direct_job_after_inspection':3,'code_run_after_inspection':1,
            'note':'Engineering assumptions, not empirical time prices. Small patches use the stated character threshold. Setup applies equally to own/borrowed code. Supporting users is voluntary and charged when performed; no collaboration reward.'}
        while len(canonical(obs))>43000:
            key=next((k for k in ['recent_outcomes','messages','last_search','own_artifact_usage','support_issues','project_work_items','recent_reports','knowledge_sources','course_materials','projects','known_artifacts','inspected_payloads'] if obs.get(k)),None)
            if key is None:raise RuntimeError('v0.8 observation cannot fit')
            if key=='last_search':obs[key]=None
            else:obs[key].pop(0)
            obs['omitted_for_context'].append(key)
        return obs

    def require_prepared(self,aid,key):
        self.require(key in self.agents[aid]['known_artifacts'],'artifact not acquired')
        codes=self.artifact_codes(key,set(self.agents[aid]['known_artifacts']))
        self.require(all(k in self.agents[aid]['prepared_artifacts'] for k in codes),'prepare executable artifact and dependencies first')

    def spend(self,aid,op,fee):
        self.require(self.agents[aid]['effort']>=fee,'effort unavailable')
        self.agents[aid]['effort']-=fee;self.emit('effort_spent',aid,operation=op,units=fee)

    def apply_validated(self,aid,st,obs,local,client,arm):
        op=st['operation'];target=st['target'];a=self.agents[aid]
        self.require(op in obs['operations'],'operation unavailable in this decision slot')
        if op=='search':
            self.spend(aid,op,1);terms=st['content'].lower().split()
            found=[self.metadata(x) for x in self.catalogue(aid) if not terms or any(t in (x.get('description','')+' '+x['content']+' '+str(x['project_id'])).lower() for t in terms)]
            projects=[deepcopy(p) for p in self.projects.values() if p['created']<self.round and (p['scope']=='public' or p['org']==a['org'] or aid in p['members'] or p['id'] in a['invites']) and (not terms or any(t in p['description'].lower() for t in terms))]
            self.emit('catalogue_search',aid,results=found[-8:],projects=projects[-8:]);return
        if op=='prepare_artifact':
            self.require(target in a['known_artifacts'] and self.artifacts[target]['kind']=='python','acquire executable version first')
            self.require(target not in a['prepared_artifacts'],'version already prepared')
            self.spend(aid,op,1);a['prepared_artifacts'].append(target)
            self.emit('artifact_prepared',aid,artifact_id=target);return
        if op=='revise_artifact':
            self.require(target in a['known_artifacts'] and self.artifacts[target]['kind']=='python','acquire executable version first')
            self.require(bool(st['description'].strip()),'describe revision purpose and limits')
            new,changed,fee=edit_content(self.artifacts[target]['content'],json.loads(st['content']))
            self.require(a['effort']>=fee,'effort unavailable')
            # Reuse the same immutable creation/permission path at its normal cost;
            # fund only the difference for the small-edit transaction, then relabel it.
            a['effort']+=2-fee;before=len(self.events)
            write={**st,'operation':'write_artifact','target':None,'content':new,'artifact_kind':'python',
                   'artifact_ids':list(dict.fromkeys(self.artifacts[target]['parents']+st['artifact_ids']))}
            super().apply_validated(aid,write,obs,local,client,arm)
            for event in self.events[before:]:
                if event['kind']=='effort_spent' and event['operation']=='write_artifact':event.update(operation=op,units=fee)
            key=local['$last_artifact']
            if self.artifacts[key]['owner']==aid and key!=target:self.artifacts[key]['revision_of']=target
            self.emit('artifact_revised',aid,artifact_id=key,base_artifact=target,changed_characters=changed,fee=fee);return
        if op in ['open_issue','respond_issue']:
            self.spend(aid,op,1);self.require(bool(st['content'].strip()),'provide concrete issue or response')
            if op=='open_issue':
                self.require(target in a['known_artifacts'],'acquire artifact before requesting support')
                key=f'issue-{len(self.issues):04}'
                self.issues[key]={'id':key,'artifact':target,'requester':aid,'created':self.round,'question':st['content'],'responses':[]}
                local['$last_issue']=key;self.emit('support_issue_opened',aid,issue_id=key,artifact_id=target)
            else:
                self.require(target in self.issues and self.issue_visible(aid,self.issues[target]),'issue unavailable')
                item=self.issues[target];self.require(all(k in a['known_artifacts'] for k in st['artifact_ids']),'response artifact not acquired')
                item['responses'].append({'actor':aid,'period':self.round,'content':st['content'],'artifact_ids':st['artifact_ids']})
                if st['artifact_ids']:self.send(aid,item['requester'],st['content'],st['artifact_ids'],'support_response')
                self.emit('support_issue_response',aid,issue_id=target,artifact_id=item['artifact'])
            return
        if op in ['open_work_item','update_work_item']:
            self.spend(aid,op,1)
            if op=='open_work_item':
                self.require(target in self.projects and aid in self.projects[target]['members'],'join project first')
                self.require(bool(st['content'].strip()),'describe your proposed work item')
                key=f'work-item-{len(self.work_items):04}'
                self.work_items[key]={'id':key,'project':target,'author':aid,'created':self.round,'description':st['content'],'contributions':[]}
                local['$last_item']=key;self.emit('work_item_opened',aid,item_id=key,project_id=target)
            else:
                self.require(target in self.work_items,'unknown work item');item=self.work_items[target]
                self.require(aid in self.projects[item['project']]['members'] and (item['created']<self.round or item['author']==aid),'visible joined-project item required')
                note=json.loads(st['content']);self.require(isinstance(note,dict) and set(note)=={'status','note'} and note['status'] in ['open','working','done','abandoned'] and isinstance(note['note'],str),'work item needs status/note')
                self.require(all(k in a['known_artifacts'] for k in st['artifact_ids']),'contribution artifact not acquired')
                item['contributions'].append({'actor':aid,'period':self.round,**note,'artifact_ids':st['artifact_ids']})
                self.emit('work_item_contribution',aid,item_id=target,project_id=item['project'],status=note['status'])
                for member in self.projects[item['project']]['members']:
                    if member!=aid:
                        for key in st['artifact_ids']:self._pending('artifact',member,artifact=key,sender=aid)
            return
        if op=='stage_service_revision':
            self.spend(aid,op,1);self.require(target in self.services,'unknown service');s=self.services[target]
            self.require(s['org']==a['org'] and (s['owner']==aid or s['project_id'] and aid in self.projects[s['project_id']]['members']),'own or joined local service required')
            self.require(len(st['artifact_ids'])==1,'one candidate version required');key=st['artifact_ids'][0];self.require_prepared(aid,key)
            self.require(not s.get('pending_revision'),'a revision is already pending')
            s['pending_revision']={'artifact':key,'proposer':aid,'allowed_artifacts':list(a['known_artifacts']),'test':None,'reason':st['content']}
            self.emit('service_revision_staged',aid,service_id=target,artifact_id=key);return
        if op in ['test_service','review_service'] and target in self.services and self.services[target].get('pending_revision'):
            s=self.services[target];pending=s['pending_revision'];self.require(s['org']==a['org'],'own-organization service required');self.spend(aid,op,1)
            if op=='test_service':
                self.require_prepared(aid,pending['artifact']);pending['test']=self.test_cases(aid,pending['artifact'],s['family'])
            else:
                self.require(a['role']=='manager' and pending['test'] is not None,'manager and candidate test required')
                self.require(st['content'] in ['approve','reject'],'choose approve or reject')
                if st['content']=='approve':
                    rid=reference(s['org'],max(0,self.round//self.config['reference_change_periods']))['id']
                    old=s['artifact'];s.update(artifact=pending['artifact'],allowed_artifacts=pending['allowed_artifacts'],test=deepcopy(pending['test']),
                        status='active',approved_period=self.round,lease_until=self.round+self.config['service_lease_periods'],consecutive_failures=0,
                        configured_reference=rid if rid in self.agents[pending['proposer']]['reference_ids'] else None)
                    self.emit('service_version_deployed',aid,service_id=target,previous_artifact=old,artifact_id=s['artifact'])
                self.emit('service_revision_reviewed',aid,service_id=target,decision=st['content']);s['pending_revision']=None
            return
        if op in ['test_artifact','propose_service']:self.require_prepared(aid,target)
        if op=='run_artifact':
            self.require(len(st['artifact_ids'])==1,'one entry artifact required');self.require_prepared(aid,st['artifact_ids'][0])
        if op=='test_service':
            self.require(target in self.services,'unknown service');self.require_prepared(aid,self.services[target]['artifact'])
        if op=='submit_report':
            report=json.loads(st['content'])
            if isinstance(report,dict) and isinstance(report.get('evidence'),list):
                report['evidence']=[local.get(k,k) for k in report['evidence']]
                self.require(all(isinstance(k,str) and not k.startswith('$') for k in report['evidence']),'unresolved report evidence placeholder')
                st={**st,'content':json.dumps(report)}
        super().apply_validated(aid,st,obs,local,client,arm)
        if op=='read_reference':a['reference_ids']=[k for k in a['reference_ids'] if k!=target]+[target]
        if op in ['write_artifact','revise_artifact']:a['code_focus']=local.get('$last_artifact')

    def apply_plan(self,aid,plan,observation,client,arm):
        validate(plan,PLAN);self.agents[aid]['project_state']=deepcopy(plan['project_state'])
        self.emit('plan',aid,proposal=plan,phase=self.phase)
        local={'created':[],'used_ai':False,'$ai_content':self.agents[aid]['ai_content']}
        for source in plan['plan']:
            st=deepcopy(source)
            for field in ['target','project_id','content']:
                if st[field] in local:st[field]=local[st[field]]
            st['artifact_ids']=[local.get(k,k) for k in st['artifact_ids']]
            try:
                self.apply(aid,st,observation,local,client,arm)
                self.emit('action_result',aid,operation=st['operation'],accepted=True,target=st['target'],phase=self.phase)
            except (ValueError,KeyError,TypeError) as error:
                self.emit('action_result',aid,operation=st['operation'],accepted=False,target=st['target'],reason=str(error)[:300],effort_charged=0,phase=self.phase)
        contribution=plan['scheduled_contribution']
        if self.phase==0 and aid==self.scheduled_lecturer:
            ids=[local.get(k,k) for k in contribution['artifact_ids']]
            if contribution['choice']=='provide' and contribution['content'].strip() and all(k in self.agents[aid]['known_artifacts'] for k in ids):
                self.guests.append({'actor':aid,'content':contribution['content'],'artifacts':ids});self.emit('guest_lecture_offered',aid,mode='scheduled_duty')
            else:self.emit('guest_contribution_missing',aid,choice=contribution['choice'])
        self.agents[aid]['notes'].append({'period':self.round,'phase':self.phase,'text':plan['memory_note']})

    def step(self,client,arm):
        self.begin_round();order=sorted(self.agents);seeded(self.config['seed'],'schedule',self.round).shuffle(order)
        def collect(actors,kind):
            obs={aid:self.observe(aid) for aid in actors}
            req=[(PROMPT,obs[aid],PLAN,{'arm':arm,'round':self.round,'actor':aid,'kind':kind}) for aid in actors]
            vals=client.complete_many(req) if hasattr(client,'complete_many') else [client.complete(*r) for r in req]
            return obs,dict(zip(actors,vals))
        observations,plans=collect(order,'decision')
        for aid in order:self.apply_plan(aid,plans[aid],observations[aid],client,arm)
        follow=[aid for aid in order if plans[aid]['request_followup'] and self.agents[aid]['effort']>0 and not self.agents[aid]['extra_call_used']]
        if follow:
            self.phase=1
            for aid in follow:self.agents[aid]['extra_call_used']=True
            observations,plans=collect(follow,'feedback')
            for aid in follow:self.apply_plan(aid,plans[aid],observations[aid],client,arm)
        self.end_round()
