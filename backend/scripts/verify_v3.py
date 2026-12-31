"""Test the local QA instance only. Append-only records. Fixtures never enter the planner."""
from verify_gpu import h,db,cache,login,status,post,out,json,datetime,timezone
from pathlib import Path
import sys,time,random,statistics,subprocess
folder=out/'v3'
cases=json.loads((out.parent/'bench/v3/incidents.json').read_bytes())
def run(repeats=5):
    tag=datetime.now().strftime('%Y%m%d-%H%M%S')
    dst=folder/('lab-'+tag+'.json')
    report=dict(started=datetime.now(timezone.utc).isoformat(),runs=[],expected=cases,complete=False,controls={},before=status())
    def save():dst.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    def req(targets,expected=200,**kw):
        r=h.post('/demo/v3/plan',json=dict(targets=targets,**kw))
        if r.status_code!=expected:raise ValueError((r.status_code,r.text[:100]))
        if expected!=200:return expected
        data=r.json()
        assert db.v3_incidents.find_one({'_id':data['_id']})==data
        assert cache.get('lab:v3:last:'+uid)==data['_id']
        assert not data['executed']
        return data
    first=['probe-01']
    report['controls']['anonymous']=req(first,401)
    h.headers['Authorization']='Bearer '+post('auth/login',username='db_owner',password='admin123')['token']
    report['controls']['scope']=req(first,403)
    uid=login()['user']['id']
    report['controls']['outside']=req(['unknown'],422)
    report['controls']['duplicate']=req(first*2,422)
    report['controls']['write']=req(first,422,execute=True)
    report['controls']['budget']=req(['checkout-oom'],budget=2)
    assert not report['controls']['budget']['checked']
    save()
    rng=random.Random(5090)
    for i in range(repeats):
        keys=list(cases);rng.shuffle(keys)
        size=1 if not i else 3+i%2
        for off in range(0,len(keys),size):
            targets=keys[off:off+size]
            result=req(targets)
            result['pass']=all(r['checked'] and cases[r['name']]==r['code'] for r in result['results'])
            report['runs'].append(result);save()
            print(i,[(r['name'],r['code'],r['error'],r['elapsed_ms']) for r in result['results']],flush=True)
    rows=[r for run in report['runs'] for r in run['results']]
    assert len(rows)==repeats*len(cases)
    report['after']=status()
    report['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.used,utilization.gpu','--format=csv,noheader'],text=True).strip()
    plans=[step for r in rows for step in r['trace'] if step['tool']=='pi.plan']
    report['stats']=dict(observations=len(rows),correct=sum(r['code']==cases[r['name']] for r in rows),
        mixed=sum(len(run['results'])>1 for run in report['runs']),
        passed_mixed=sum(len(run['results'])>1 and run['pass'] for run in report['runs']),
        model_choices=len(plans),valid_choices=sum(step['ok'] for step in plans),p50_ms=statistics.median(r['elapsed_ms'] for r in rows),
        p95_ms=sorted(r['elapsed_ms'] for r in rows)[int(.95*len(rows))],calls=sum(r['calls'] for r in rows))
    report['complete']=True;save();print(dst.name,report['stats'])
    if '--compare' in sys.argv:
        r=h.post('/demo/v3/compare',json={'query':'容器内存涨到上限后退出，应该先确认什么？'})
        report['compare']=r.json();save()
        assert r.is_success and '5090' in report['compare']['gpu'] and len(report['compare']['orders'])==5
    assert report['stats']['correct']==len(rows) and report['stats']['valid_choices']>0
if __name__=='__main__':run(1 if '--quick' in sys.argv else 5)
