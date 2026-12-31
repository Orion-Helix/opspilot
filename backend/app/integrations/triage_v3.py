"""Closed, read-only, evidence-driven planning. No manifest access or model-provided arguments."""
import time,json,uuid
from app.integrations import lab_reader as lab
NAMES=('catalog-ready','invoice-error','checkout-oom')+tuple(f'probe-{i:02}' for i in range(1,9))
GUIDE={
 'oom':('内存超限终止','核对内存限制与历史工作集。没有趋势证据，不能认定泄漏。'),
 'exit':('进程异常退出','按退出码核对启动参数及应用日志。'),
 'backoff':('反复异常退出','核对最近一次退出码与启动依赖，勿直接重启。'),
 'cpu':('CPU 请求无法调度','核对可分配 CPU 与 requests，评估容量或配额。'),
 'selector':('节点选择条件不匹配','对照约束与节点标签，先确认期望部署区域。'),
 'config':('环境配置缺失','核对引用的 ConfigMap 名称与发布次序。'),
 'image':('本地镜像不可用','核对镜像标签、本地缓存和拉取策略。'),
 'init':('初始化失败','先核对初始化步骤的退出码与依赖。'),
 'readiness':('就绪探针失败','核对就绪条件和依赖健康度。运行中不代表可接流量。'),
 'mount':('配置卷挂载失败','对照挂载声明和 ConfigMap 的可用性。'),
 'healthy':('当前就绪','采样时 Pod 已就绪，未判断业务端到端可用性。'),
 'unknown':('证据不足','转人工复核，不执行变更。')}
def summarize(doc):
    m=doc['metadata'];s=doc.get('status',{});spec=doc['spec']
    if m.get('namespace')!=lab.NS or m.get('labels',{}).get('app') not in ('opspilot-drill','opspilot-v3'):raise ValueError('scope')
    c=spec['containers'][0]
    st=next((r for r in s.get('containerStatuses',[]) if r['name']==c['name']),{})
    state=st.get('state',{});term=state.get('terminated',{});last=st.get('lastState',{}).get('terminated',{})
    conditions={r['type']:r for r in s.get('conditions',[])}
    sched=conditions.get('PodScheduled',{})
    init=[x.get('state',{}).get('terminated',{}).get('exitCode') for x in s.get('initContainerStatuses',[])]
    return dict(uid=m['uid'],phase=s.get('phase','Unknown'),ready=conditions.get('Ready',{}).get('status')=='True',
      wait=state.get('waiting',{}).get('reason'),reason=term.get('reason'),exit=term.get('exitCode'),
      restart=st.get('restartCount',0),last_exit=last.get('exitCode'),policy=spec.get('restartPolicy'),
      init_exit=next((v for v in init if v),None),unscheduled=sched.get('reason')=='Unschedulable',
      cpu=c.get('resources',{}).get('requests',{}).get('cpu'),selector=bool(spec.get('nodeSelector')),
      readiness=bool(c.get('readinessProbe')),mount=any('configMap' in v for v in spec.get('volumes',[])),
      env=any('configMapRef' in x for x in c.get('envFrom',[])),pull=c.get('imagePullPolicy'),
      scheduling=signature(sched.get('message','')))
def signature(message):
    s=message.lower()
    if 'insufficient cpu' in s and 'affinity/selector' in s:return 'ambiguous'
    if 'insufficient cpu' in s:return 'cpu'
    if 'affinity/selector' in s:return 'selector'
    if 'configmap' in s and 'not found' in s:return 'no_config'
    if 'readiness probe failed' in s:return 'not_ready'
    if 'back-off restarting' in s:return 'restart'
    return ''
async def pod(h,name):
    if name not in NAMES:raise ValueError('scope')
    doc=(await h.get(lab.PREFIX+'/pods/'+name)).raise_for_status().json()
    return summarize(doc)
async def observe(h,name,tool,uid):
    if tool=='events':
        doc=(await h.get(lab.PREFIX+'/events',params={'fieldSelector':'involvedObject.name='+name})).raise_for_status().json()
        return [dict(reason=x['reason'],hint=signature(x.get('message',''))) for x in doc['items']
           if x.get('involvedObject',{}).get('uid')==uid and x.get('type')=='Warning'][-12:]
    if tool=='metrics':
        v=await lab.prometheus(h)
        return dict(up=v['up'],scrape=v['scrape'],uid=v['uids'].get(name),oom=name in v['pods'])
    if tool in ['termination','scheduling','startup','health']:
        s=await pod(h,name)
        keys={'termination':['reason','exit','policy','last_exit','restart','init_exit'],
              'scheduling':['unscheduled','cpu','selector','scheduling'],
              'startup':['wait','env','mount','pull','init_exit'],
              'health':['ready','readiness','restart','phase']}[tool]
        return {k:s[k] for k in ['uid']+keys}
    raise ValueError('invalid tool')
def menu(s):
    if s['unscheduled']:return ['events','scheduling']
    if s['reason']=='OOMKilled':return ['termination','metrics']
    if s['init_exit']:return ['startup','termination']
    if s['restart']>=2 or s['wait']=='CrashLoopBackOff':return ['events','termination']
    if s['reason']:return ['termination','events']
    if s['phase']=='Pending':return ['events','startup']
    if not s['ready']:return ['events','health']
    return ['health','metrics']
def validate(s,f):
    if any(isinstance(v,dict) and v.get('uid')!=s['uid'] for v in f.values()):return 'uid_changed'
    if 'metrics' in f:
        m=f['metrics']
        if not m['up'] or not -3<=time.time()-m['scrape']<30:return 'metrics_stale'
        if m['oom']!=(s['reason']=='OOMKilled'):return 'metrics_conflict'
    return ''
def classify(s,f):
    if validate(s,f):return 'unknown'
    a=f.get('scheduling',{});b=f.get('startup',{});t=f.get('termination',{});h=f.get('health',{})
    ev={(e['reason'],e['hint']) for e in f.get('events',[])}
    if a.get('unscheduled'):
        code=a['scheduling']
        if code in ('cpu','selector') and (a.get('cpu') if code=='cpu' else a.get('selector')) and (not ev or ('FailedScheduling',code) in ev):return code
    if t.get('init_exit') and t['init_exit']==b.get('init_exit'):return 'init'
    if t.get('reason')=='OOMKilled' and f.get('metrics',{}).get('oom'):return 'oom'
    if t.get('policy')=='Never' and t.get('exit') and t.get('reason')=='Error' and 'events' in f:return 'exit'
    if t.get('restart',0)>=2 and t.get('last_exit') and (s['wait']=='CrashLoopBackOff' or ('BackOff','restart') in ev):return 'backoff'
    if b.get('env') and b.get('wait')=='CreateContainerConfigError' and ('Failed','no_config') in ev:return 'config'
    if b.get('mount') and b.get('wait')=='ContainerCreating' and ('FailedMount','no_config') in ev:return 'mount'
    if b.get('pull')=='Never' and b.get('wait')=='ErrImageNeverPull' and any(r=='ErrImageNeverPull' for r,_ in ev):return 'image'
    if h.get('readiness') and not h.get('ready') and ('Unhealthy','not_ready') in ev:return 'readiness'
    if h.get('ready') and s['ready'] and h.get('phase')=='Running' and 'metrics' in f:return 'healthy'
    return 'unknown'
async def plan(pi,name,budget=6,source=lab):
    start=time.monotonic();trace=[];facts={};code='unknown';why='';calls=0;choices=0
    out=dict(name=name,trace=trace,executed=False,observed=lab.now())
    async def get(label,fn):
        nonlocal calls
        calls+=1;t=time.monotonic()
        row=dict(tool=label,ok=False);trace.append(row)
        try:
            result=await fn
            row.update(ok=True,result=result)
            return result
        except Exception as ex:
            row['error']=type(ex).__name__
            raise
        finally:row['ms']=round(1000*(time.monotonic()-t))
    try:
        async with source.client() as h:
            s=await get('pod',pod(h,name))
            out['phase']=s['phase']
            deferred=set()
            while calls<budget:
                if budget-calls<2:why='budget';break
                options=[x for x in menu(s) if x not in facts]
                options=[x for x in options if x not in deferred] or options
                if not options:break
                pick=options[0]
                if len(options)>1:
                    choices+=1
                    t=time.monotonic()
                    brief={k:s[k] for k in ['phase','ready','wait','reason','restart','unscheduled','init_exit']}
                    try:
                        result=await pi.run_json('intent',
                          '选择下一项只读核查工具。按当前证据决定。仅返回 JSON {"next":"工具名"}。只能选 allowed 中一个值。',
                          json.dumps(dict(observation=brief,allowed=options)),timeout_seconds=20)
                        proposed=result.get('next') if isinstance(result,dict) else None
                        ok=isinstance(proposed,str) and proposed in options
                        if ok:pick=proposed
                        trace.append(dict(tool='pi.plan',allowed=options,chosen=pick,ok=ok,ms=round(1000*(time.monotonic()-t))))
                    except Exception as e:trace.append(dict(tool='pi.plan',chosen=pick,ok=False,error=type(e).__name__))
                try:val=await get(pick,observe(h,name,pick,s['uid']))
                except Exception:
                    if calls+2>budget:raise
                    deferred.add(pick)
                    trace.append(dict(tool='replan',reason='read_failure',deferred=pick))
                    continue
                facts[pick]=val
                why=validate(s,facts)
                if why:
                    trace.append(dict(tool='replan',reason=why))
                    facts={}
                    if calls+3>budget:break
                    deferred.clear()
                    s=await get('pod',pod(h,name))
                    continue
                # A weak or missing event sends the planner to the Pod condition.
                # Conclude early only when the evidence contract is already satisfied.
                code=classify(s,facts)
                if code!='unknown':
                    if calls>=budget:code='unknown';why='budget';break
                    final=await get('confirm',pod(h,name))
                    if final['uid']==s['uid'] and menu(final)==menu(s) and classify(final,facts)==code and all(
                        s[k]==final[k] for k in ('reason','exit','init_exit','scheduling','ready','wait','phase')):
                        why='';break
                    code='unknown';why='pod_changed';trace.append(dict(tool='replan',reason=why))
                    s=final;facts={};deferred.clear()
            if code=='unknown' and not why:why='budget' if calls>=budget else 'insufficient_evidence'
    except Exception as ex:code='unknown';why=type(ex).__name__
    return dict(**out,code=code,title=GUIDE[code][0],next_check=GUIDE[code][1],checked=code!='unknown',error=why,
                calls=calls,decisions=choices,elapsed_ms=round(1000*(time.monotonic()-start)))
