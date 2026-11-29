from .schema import obj, array, string

OPERATIONS = ['inspect','submit','create_project','join_project','invite','leave_project','write_artifact',
              'test_artifact','run_artifact','publish','search','retrieve','message','share_job','allocate',
              'attend_training','give_guest_lecture','join_hackathon','request_certification','ask_ai','wait']
STEP = obj({'operation':{'type':'string','enum':OPERATIONS},'target':string(120,True),
            'project_id':string(120,True),'artifact_ids':array(string(120),4),
            'content':string(10000),'artifact_kind':{'type':['string','null'],'enum':['python','note',None]},
            'scope':{'type':['string','null'],'enum':['private','organization','public','program',None]}})
PLAN = obj({'project_state':obj({k:string(400) for k in ['problem','objective','working_hypothesis','next_checkpoint','collaboration_needs']}),
            'plan':array(STEP,6),'brief_reason':string(400),'memory_note':string(500)})
AI_OUTPUT = obj({'content':string(10000)})
