"""Trace-only RCA. No fixture names or injection flags are inputs."""
from collections import defaultdict
def infer(rows):
    def stop(why):return dict(checked=False,roots=[],paths=[],reason=why)
    if not rows:return stop('empty')
    by={s['span']:s for s in rows}
    if len(by)!=len(rows) or len(set(r['trace'] for r in rows))!=1:return stop('conflicting_trace')
    children=defaultdict(list)
    for r in rows:
        if r['end']<r['start']:return stop('negative_duration')
        p=r['parent']
        if p is not None:
            if p not in by:return stop('missing_parent')
            if by[p]['start']>r['start'] or r['end']>by[p]['end']:return stop('clock_conflict')
        children[p].append(r)
    if len(children[None])!=1:return stop('entry_conflict')
    if any(len(children[s['span']])!=s['fanout'] for s in rows):return stop('incomplete_trace')
    entry=children[None][0];visited=set();evidence=[];paths=[]
    def walk(s,path):
        if s['span'] in visited:raise ValueError('cycle')
        visited.add(s['span']);line=path+[s['service']]
        deps=children[s['span']]
        # Subtract the union of nested spans, including overlapping calls.
        cursor=s['start'];net=0
        for child in sorted(deps,key=lambda x:x['start']):
            net+=max(0,child['end']-max(cursor,child['start']))
            cursor=max(cursor,child['end'])
            walk(child,line)
        own=(s['end']-s['start']-net)/1e6
        failed=s['status']>=500
        downstream=any(c['status']>=500 for c in deps)
        if not failed and downstream:raise ValueError('inconsistent_status')
        if failed and (not downstream or own>=200):
            evidence.append(dict(service=s['service'],status=s['status'],self_ms=round(own,2),
                support='local_delay' if own>=200 else 'failed_without_failed_child'))
            paths.append(line)
    try:walk(entry,[])
    except ValueError as ex:return stop(str(ex))
    if len(visited)!=len(rows):return stop('disconnected')
    return dict(checked=True,roots=sorted(set(e['service'] for e in evidence)),paths=paths,
        reason='observed_boundary' if evidence else 'healthy',evidence=evidence,
        affected=sorted(set(s['service'] for s in rows if s['status']>=500)))
def simple(rows):
    failed=[s for s in rows if s['status']>=500]
    if not failed:return []
    return [max(failed,key=lambda s:s['end']-s['start'])['service']]
def deepest(rows):
    failing=[s for s in rows if s['status']>=500]
    ids={s['parent'] for s in failing}
    return sorted({s['service'] for s in failing if s['span'] not in ids})
