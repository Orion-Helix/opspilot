from verify_gpu import h,login,out,time,json,post,status
def run():
    path='/demo/v4/compare'
    q={'query':'Pod OOMKilled 先核对什么'}
    assert h.post(path,json=q).status_code==401
    h.headers['Authorization']='Bearer '+post('auth/login',username='db_owner',password='admin123')['token']
    assert h.post(path,json=q).status_code==403
    login()
    assert h.post(path,json={'query':' '}).status_code==422
    r=h.post(path,json=q)
    assert r.is_success,r.text[:120]
    v=r.json()
    assert '5090' in v['device']['gpu']
    assert set(v['orders'])=={'calibrated','v4','dual'}
    record=dict(status=status(),query=q,response=v,top1={k:arr[0] for k,arr in v['orders'].items()})
    name=out/'v4'/('gpu-demo-'+str(time.time_ns())+'.json')
    name.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    print(name.name,record['top1'])
if __name__=='__main__':run()
