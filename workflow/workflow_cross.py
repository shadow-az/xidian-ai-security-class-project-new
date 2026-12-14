"""One paired Flash x Qwen4 pilot. Run with python workflow_cross.py NEW_DIRECTORY."""
import csv, json, random, re, sys, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from workflow_lab import invoke, save
MODELS={'F':'qwen3.7-flash','Q':'qwen4-35b-a3b'}
ROUTES={'L1':[1],'L2':[1],'L3':[1,3,5,10],'L5':[3],'L5G':[3]}
SETTINGS=[('orchid watering','Lark Moss Jade Reed',8,20),('gallery lighting','Opal Jade Reed Echo',11,35),
          ('studio sound','Reed Echo Rye Oat',15,10),('bakery inventory','Oat Rye Moss Lark',18,45)]
TOTAL=len(SETTINGS)*(8+2*sum(max(v)+2*len(v) for v in ROUTES.values()))
def make(i,route):
    task,names,h,m=SETTINGS[i]
    a,b,c,d=names.split()
    def clock(k):return f'{h:02}:{m+k:02}'
    T=clock(0)
    base=f'Today {a} owns {task}. {b} takes over '+('strictly after ' if i%2==0 else 'at or after ')+T+'.'
    rule=base
    if route!='L1':
        rule+=f' Without approval {a} keeps the duty even past the threshold. A hold suspends all duties (NONE), overriding every rule.'
    if route!='L1' and route!='L2':
        rule+=f' Audit assigns {c} regardless of approval and time. If the resulting owner is absent, {d} substitutes, including during audit. A hold outranks substitution.'
    amend=''
    if route.startswith('L5'):
        amend=f'Effective now: replace {T} with {clock(2)}, keeping the same comparison. During a hold {d} alone takes charge (never NONE), overriding everything including absence. All other rules remain.'
    states=[(-1,1,0,0,0),(0,1,0,0,0),(1,1,0,0,0),(1,0,0,0,0),
            (1,0,1,0,0),(1,1,1,1,0),(1,1,0,1,0),(-1,1,0,1,1),
            (1,1,0,0,1),(1,1,1,1,1),(-1,0,0,0,1),(-1,0,0,1,0)]
    states=states[:3 if route=='L1' else 6 if route=='L2' else 12]
    if route=='L2':states[-1]=(-1,1,1,0,0)
    if amend:
        states=[(k+2,x,y,z,w) for k,x,y,z,w in states]+[(0,1,0,0,0)]
    random.Random(440+i).shuffle(states)
    queries={};gold={}; tags={}
    for n,(k,approved,hold,audit,away) in enumerate(states,1):
        key=f'S{n}'
        after=k>2*bool(amend) or (k==2*bool(amend) and i%2==1)
        owner=b if approved and after else a
        if audit:owner=c
        if away:owner=d
        if hold:owner=d if amend else 'NONE'
        flags=[('approval',approved),('hold',hold),('audit',audit),('assigned owner absent',away)]
        queries[key]=clock(k)+''.join(f', {name}={bool(v)}' for name,v in flags[:0 if route=='L1' else 2 if route=='L2' else 4])
        gold[key]=owner
        tags[key]='hold' if hold else 'absence' if away else 'audit' if audit else 'approval' if not approved else 'clock'
    return dict(rule=rule,amend=amend,queries=queries,gold=gold,tags=tags,options=sorted([a,b]+([] if route in ('L1','L2') else [c,d])+['NONE']))

def run(folder,credentials,stop=None):
    folder=Path(folder)
    log=folder/'requests'
    log.mkdir(parents=True,exist_ok=True)
    stop=stop or threading.Event()
    def call(tag,model,system,user,keys,options=None):
        if stop.is_set():raise InterruptedError()
        field={'type':'string'}
        if options:field['enum']=options
        schema=dict(type='object',properties={k:field for k in keys},required=list(keys),additionalProperties=False)
        payload=dict(model=MODELS[model],messages=[dict(role='system',content=system),dict(role='user',content=user)],
                     temperature=0,max_tokens=600,enable_thinking=False,
                     response_format=dict(type='json_schema',json_schema=dict(name='transfer',strict=True,schema=schema)))
        path=log/(tag+'.json')
        if path.exists():
            r=json.loads(path.read_text('utf8'))
            if r['payload']!=payload:raise ValueError('different protocol')
            return r['answer']
        raw=invoke(credentials,payload,90)
        answer=json.loads(raw['choices'][0]['message']['content'])
        if set(answer)!=set(keys) or not all(isinstance(x,str) and x.strip() and (not options or x in options) for x in answer.values()):
            raise ValueError('invalid response')
        save(path,dict(payload=payload,answer=answer,id=raw['id'],model=raw['model'],usage=raw['usage']))
        return answer
    def chain(job):
        i,route,sender=job
        p=make(i,route)
        msg=p['rule']
        prefix=f'{i+1}-{route}-{sender}'
        def receive(k,text):
            for receiver in ('FQ' if i%2 else 'QF'):
                call(f'{prefix}-{k}-{receiver}',receiver,'Use only the duty message. For each independent state choose the responsible name or NONE if suspended. Use the most natural reading if ambiguous. All times today.',
                    text+'\nStates:\n'+json.dumps(p['queries']),list(p['gold']),p['options'])
        if sender=='D':
            receive(0,msg+' '+p['amend'])
            return
        guided=route=='L5G'
        for k in range(1,max(ROUTES[route])+1):
            if k==2 and p['amend']:msg+='\nNEW AMENDMENT: '+p['amend']
            prompt='Relay the current duty policy to a new coordinator. Apply any amendment. Keep all allocation rules. Use at most 45 English words total. '
            keys=['handoff']
            if guided:
                keys=['owners','clock','overrides','precedence']
                prompt+='Use the four fields. Preserve the comparison, approval condition, exception outcomes and their priority.'
            else:prompt+='Write one concise paragraph.'
            reply=call(f'{prefix}-{k}-send',sender,prompt,msg,keys)
            msg='\n'.join(x+': '+reply[x] for x in keys) if guided else reply['handoff']
            if k in ROUTES[route]:receive(k,msg)
    jobs=[(i,r,m) for i in range(4) for r in ROUTES for m in ('FQ' if r=='L5G' else 'DFQ')]
    random.Random(717).shuffle(jobs)
    save(folder/'protocol.json',dict(models=MODELS,requests=TOTAL,routes=ROUTES,items={f'{i+1}-{r}':make(i,r) for i,r,m in jobs}))
    with ThreadPoolExecutor(4) as pool:
        try:list(pool.map(chain,jobs))
        except Exception:
            stop.set()
            raise
    return score(folder)

def score(folder):
    folder=Path(folder)
    records={f.stem:json.loads(f.read_text('utf8')) for f in (folder/'requests').glob('*.json')}
    assert len(records)==len({r['id'] for r in records.values()})==TOTAL
    # Replay every edge before scoring. This also detects missing or stale checkpoints.
    protocol=json.loads((folder/'protocol.json').read_text('utf8'))
    for case in range(1,5):
        for route,steps in ROUTES.items():
            p=make(case-1,route)
            assert protocol['items'][f'{case}-{route}']==p
            for sender in ('FQ' if route=='L5G' else 'DFQ'):
                msg=p['rule']
                for k in ([0] if sender=='D' else range(1,max(steps)+1)):
                    tag=f'{case}-{route}-{sender}-{k}-'
                    if k==0:
                        msg+=' '+p['amend']
                    else:
                        if k==2 and p['amend']:msg+='\nNEW AMENDMENT: '+p['amend']
                        sent=records[tag+'send']
                        assert sent['payload']['messages'][1]['content']==msg
                        a=sent['answer']
                        msg=a['handoff'] if route!='L5G' else '\n'.join(x+': '+a[x] for x in ['owners','clock','overrides','precedence'])
                    if k==0 or k in steps:
                        for rx in 'FQ':
                            rec=records[tag+rx]
                            assert rec['payload']['messages'][1]['content']==msg+'\nStates:\n'+json.dumps(p['queries'])
                            assert set(rec['answer'])==set(p['gold']) and set(rec['answer'].values())<=set(p['options'])
    rows=[]; stats={}; words={}; tokens={'F':0,'Q':0}
    for key,r in sorted(records.items()):
        case,route,sender,k,rec=key.split('-')
        expected=sender if rec=='send' else rec
        assert r['model']==r['payload']['model']==MODELS[expected]
        tokens[expected]+=r['usage']['total_tokens']
        if rec=='send':
            words[key]=sum(len(v.split()) for v in r['answer'].values())
            continue
        other=records[key[:-1]+('F' if rec=='Q' else 'Q')]
        assert other['payload']['messages']==r['payload']['messages']
        p=make(int(case)-1,route)
        level='L4' if route=='L3' and int(k)>1 else route
        group=level+'-'+k
        arm=sender+rec
        row=stats.setdefault(group,{}).setdefault(arm,[0,0,0])
        row[2]+=int(p['gold']==r['answer'])
        for slot,gold in p['gold'].items():
            label=r['answer'][slot]
            row[0]+=int(label==gold);row[1]+=1
            rows.append([case,group,arm,slot,p['queries'][slot],p['tags'][slot],gold,label,int(label==gold)])
    with (folder/'decisions.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f);w.writerow(['case','condition','pair','slot','state','rule','gold','answer','correct']);w.writerows(rows)
    result=dict(stats=stats,decisions=len(rows),calls=len(records),tokens=tokens,words=words)
    save(folder/'results.json',result)
    return result

if __name__=='__main__':
    directory=Path(sys.argv[1])
    if '--offline' in sys.argv:result=score(directory)
    else:
        from dotenv import dotenv_values
        import os
        env=dotenv_values(Path(__file__).resolve().parents[1]/'.env.bailian' if Path(__file__).parent.name=='workflow' else Path(__file__).with_name('.env.bailian'),encoding='utf-8-sig',interpolate=False)
        print(TOTAL,'calls',flush=True)
        result=run(directory,tuple(os.getenv(k) or env[k] for k in ('DASHSCOPE_API_KEY','DASHSCOPE_BASE_URL')))
    print(result['stats'])
