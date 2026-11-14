"""Active execution budgets; approval and recovery waiting have separate lifetimes."""
def elapsed(run, now):
    excluded=run.get('inactive_seconds',0) if run.get('timing_mode')=='active-v1' else 0
    if run.get('timing_mode')=='active-v1' and run.get('inactive_since') is not None:
        excluded+=max(0,now-run['inactive_since'])
    if run.get('agent_timing_version')==1 and run.get('query_inactive_since') is not None:
        excluded+=max(0,now-run['query_inactive_since'])
    return max(0,now-run['created_at']-excluded)

def agent_elapsed(run, agent_id, now):
    if run.get('agent_timing_version')==1:
        meter=run.get('agent_meters',{}).get(agent_id,{})
        return meter.get('seconds',0)+max(0,elapsed(run,now)-meter['started']) if 'started' in meter else meter.get('seconds',0)
    if run.get('timing_mode')=='active-v1' and agent_id in run.get('agent_active_started',{}):
        return max(0,elapsed(run,now)-run['agent_active_started'][agent_id])
    return max(0,now-run.get('agent_started_at',{}).get(agent_id,now))

def transition(run, target, now):
    if run.get('timing_mode')!='active-v1':return
    inactive=target in {'paused_for_approval','blocked','failed','cancelled','rejected','completed'}
    if inactive:
        resume_query_clock(run,now)
        run.setdefault('inactive_since',now)
    elif run.get('inactive_since') is not None:
        run['inactive_seconds']=run.get('inactive_seconds',0)+max(0,now-run.pop('inactive_since'))


def begin_agent(run, agent_id, now):
    if run.get('agent_timing_version')==1:
        run.setdefault('agent_meters',{}).setdefault(agent_id,dict(seconds=0)).setdefault('started',elapsed(run,now))

def end_agent(run, agent_id, now):
    if run.get('agent_timing_version')==1:
        meter=run.get('agent_meters',{}).get(agent_id,{})
        seconds=agent_elapsed(run,agent_id,now)
        meter.pop('started',None);meter['seconds']=seconds

def resume_query_clock(run, now):
    if run.get('agent_timing_version')==1 and run.get('query_inactive_since') is not None:
        run['inactive_seconds']=run.get('inactive_seconds',0)+max(0,now-run.pop('query_inactive_since'))


def begin_step(run,node_id,now):
    if run.get('agent_timing_version')==1:
        run.setdefault('step_meters',{}).setdefault(node_id,dict(seconds=0)).setdefault('started',elapsed(run,now))

def step_elapsed(run,node_id,now):
    if run.get('agent_timing_version')==1:
        meter=run.get('step_meters',{}).get(node_id,{})
        return meter.get('seconds',0)+max(0,elapsed(run,now)-meter['started']) if 'started' in meter else meter.get('seconds',0)
    return max(0,now-run.get('node_started_at',{}).get(node_id,now))

def end_step(run,node_id,now):
    if run.get('agent_timing_version')==1:
        meter=run.get('step_meters',{}).get(node_id,{})
        seconds=step_elapsed(run,node_id,now);meter.pop('started',None);meter['seconds']=seconds
