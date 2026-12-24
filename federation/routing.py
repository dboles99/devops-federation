"""Automatic, fail-closed route selection for opt-in cloud CI profiles.

Selection does not grant execution permission. Incoming jobs cannot define targets.
"""
import re
from .billing import number, UNITS

PROVIDERS=("github","azure","heroku")
SHA=re.compile(r"^[0-9a-f]{40}$")
ID=re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

def route_jobs(profiles,jobs,quotas,reserve=.15):
    reserve=number(reserve)
    if reserve>=1:raise ValueError("Reserve must be less than 1")
    if not isinstance(profiles,dict) or not isinstance(jobs,list) or len(jobs)>100:
        raise ValueError("Invalid routing input")
    balances={p: max(0,number(q["remaining"])-number(q.get("allowance",q["remaining"]))*reserve)
              if q.get("unit")==UNITS[p] and q.get("status")=="verified" and q.get("remaining") is not None else None
              for p in PROVIDERS for q in [quotas.get(p,{})]}
    result=[]; seen=set()
    for j in jobs:
        if not isinstance(j,dict): raise ValueError("Invalid job")
        jid=j.get("profile"); revision=j.get("revision","")
        if not isinstance(jid,str) or not ID.fullmatch(jid) or not isinstance(revision,str) or not SHA.fullmatch(revision):
            raise ValueError("Job must use a registered profile and exact commit SHA")
        if (jid,revision) in seen:
            result.append({"profile":jid,"revision":revision,"status":"duplicate","reason":"Identical profile and revision already planned."});continue
        seen.add((jid,revision))
        profile=profiles.get(jid,{})
        row={"profile":jid,"revision":revision,"status":"queued"}
        if profile.get("enabled") is not True or profile.get("cloud_only") is not True or profile.get("preserve_required_checks") is not True:
            result.append({**row,"reason":"Profile not explicitly opted in or required-check equivalence unverified."});continue
        os_name=profile.get("os")
        if os_name not in ("linux","windows","macos"):
            result.append({**row,"reason":"Runner OS unknown."});continue
        targets=profile.get("targets",{})
        candidates=[]
        for p in profile.get("preference",["github","azure","heroku"]):
            if p not in PROVIDERS or p not in targets or balances[p] is None: continue
            target=targets[p]
            if target.get("approved") is not True or target.get("revision_contract") is not True or target.get("os")!=os_name:continue
            if p=="azure" and os_name=="macos":continue
            if p=="heroku" and (os_name!="linux" or profile.get("requires_docker") or
                                target.get("benchmarked") is not True or target.get("eco_only") is not True or
                                not 0<number(target.get("memory_mb",0))<=512 or
                                target.get("deployed_revision")!=revision or target.get("task") not in ("self-check","demo-audit")):continue
            minutes=number(target.get("estimated_minutes"))
            if minutes<=0 or (p=="heroku" and minutes>15):continue
            if p=="github":
                # Rates are provided by the verified profile, not embedded as current prices.
                cost=minutes*number(target.get("verified_usd_per_minute"))
            elif p=="azure":cost=minutes
            else:cost=minutes/60
            if cost<=balances[p]+1e-9:
                candidates.append((p,cost,target))
        if not candidates:
            result.append({**row,"reason":"No compatible approved provider with fresh verified capacity after reserve."});continue
        p,cost,target=candidates[0]
        balances[p]-=cost
        result.append({**row,"status":"routed","provider":p,"reserved":round(cost,6),
                       "unit":quotas[p]["unit"],"estimated_minutes":number(target["estimated_minutes"]),
                       "target":target.get("name","approved target"),"reason":"Approved equivalent target fits verified allowance."})
    return {"mode":"planning_only","decisions":result,"remaining_after_reserve":balances,
            "notes":["No provider jobs have been launched. Unknown/stale quota queues jobs.",
                     "Routing reservations are advisory until a durable dispatch ledger and equivalent job targets are activated."]}
