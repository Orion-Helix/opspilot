"""Live isolated API verification. Never write to the interview database."""
from verify_gpu import h,db,cache,login,post,status,out,json,time
dest=out/'v4'
def main():
    root=dest/'cascade-1798554418514502900'
    src=[x for x in map(json.loads,(root/'observations.jsonl').read_bytes().splitlines()) if x['role']=='incident']
    oracle=json.loads((root/'oracle.json').read_bytes())
    report=dict(before=status(),checks={},items=[])
    def req(trace,mode='normal',expected=200,**kwargs):
        r=h.post('/demo/v4/replay',json=dict(trace=trace,mode=mode,**kwargs))
        assert r.status_code==expected,(r.status_code,r.text[:120])
        if expected!=200:return expected
        d=r.json()
        assert db.v4_graph_replays.find_one({'_id':d['_id']})==d
        assert cache.get('lab:v4:last:'+uid)==d['_id']
        assert not d['executed']
        return d
    t=src[0]['trace']
    checks=report['checks']
    checks['anonymous']=req(t,expected=401)
    h.headers['Authorization']='Bearer '+post('auth/login',username='db_owner',password='admin123')['token']
    checks['scope']=req(t,expected=403)
    uid=login()['user']['id']
    checks['unknown']=req('0'*32,expected=404)
    checks['extra']=req(t,expected=422,execute=True)
    for r in src:
        for mode in ('normal','missing','mixed'):
            z=req(r['trace'],mode)
            assert z['result']['checked']==(mode=='normal')
            if mode=='normal':assert z['result']['roots']==oracle[r['trace']]['expected']
            report['items'].append(z)
    report.update(after=status(),verified=len(report['items']))
    assert report['verified']==288
    p=dest/('api-'+str(time.time_ns())+'.json')
    p.write_text(json.dumps(report,ensure_ascii=False,indent=1),encoding='utf8')
    print(p.name,checks,report['verified'])
if __name__=='__main__':main()
