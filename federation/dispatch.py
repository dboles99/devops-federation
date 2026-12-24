"""Opt-in, one-job dispatch from a private durable cloud worker. Never exposed by web.

A target is an administrator-approved equivalent job contract. A failed/ambiguous
submission is held for reconciliation; it is never automatically retried or rerouted.
"""
import base64
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import quote,urlencode
from urllib.request import Request,build_opener
from .http import NoRedirect
from .billing import normalize_quota
from .routing import route_jobs,SHA

def segment(s):
    s=str(s)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}",s):raise ValueError("Invalid target identifier")
    return quote(s,safe="")

def request_spec(provider,target,revision):
    if target.get("revision_contract") is not True or not SHA.fullmatch(revision):
        raise ValueError("Explicit revision contract required")
    if provider=="github":
        owner,repo=target["repository"].split("/")
        workflow=segment(target["workflow"]); ref=target["ref"]
        if not re.fullmatch(r"[A-Za-z0-9_./-]{1,150}",ref):raise ValueError("Invalid approved ref")
        return ("api.github.com",f"/repos/{segment(owner)}/{segment(repo)}/actions/workflows/{workflow}/dispatches",
                {"ref":ref,"inputs":{"federation_revision":revision}}, "GITHUB_DISPATCH_TOKEN",
                {"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2026-03-10"})
    if provider=="azure":
        org,project=segment(target["organization"]),segment(target["project"])
        pid=int(target["pipeline_id"])
        if pid<=0:raise ValueError("Invalid approved pipeline")
        ref=target["ref"]
        if not isinstance(ref,str) or not ref.startswith("refs/heads/") or not re.fullmatch(r"[A-Za-z0-9_./-]{1,150}",ref):
            raise ValueError("Invalid approved ref")
        return ("dev.azure.com",f"/{org}/{project}/_apis/pipelines/{pid}/runs?api-version=7.1",
                {"resources":{"repositories":{"self":{"refName":ref,"version":revision}}},"templateParameters":{"federation_revision":revision}},
                "AZURE_DISPATCH_TOKEN",{"Accept":"application/json"})
    if provider=="heroku":
        # One-off Eco tasks must be predeployed, measured, and cannot take a shell command from a job.
        if target.get("eco_only") is not True or target.get("deployed_revision")!=revision:
            raise ValueError("Heroku predeployed revision mismatch")
        task=target.get("task")
        if task not in ("self-check","demo-audit"):raise ValueError("Unsupported predeployed task")
        limit=int(float(target["estimated_minutes"])*60)
        if not 1<=limit<=900:raise ValueError("Heroku one-off limit must be 1-900 seconds")
        return ("api.heroku.com",f"/apps/{segment(target['app'])}/dynos",
                {"command":"python -m federation.smalljobs "+task,"size":"eco","attach":False,"time_to_live":limit,"type":"run"},
                "HEROKU_DISPATCH_TOKEN",{"Accept":"application/vnd.heroku+json; version=3"})
    raise ValueError("Unapproved provider")

def submit(spec,env):
    host,path,body,secret_key,headers=spec
    token=env.get(secret_key)
    if not token:raise ValueError("Separate dispatch credential is missing")
    auth="Basic "+base64.b64encode((":"+token).encode()).decode() if host=="dev.azure.com" else "Bearer "+token
    req=Request("https://"+host+path,data=json.dumps(body).encode(),method="POST",
                headers={**headers,"Authorization":auth,"Content-Type":"application/json","User-Agent":"devops-federation"})
    # No redirects, retries, raw provider responses or secrets printed.
    with build_opener(NoRedirect()).open(req,timeout=20) as res:
        payload=res.read(100000)
        if res.status not in (200,201,202,204):raise RuntimeError("Submission result uncertain")
        if payload:
            try: return str(json.loads(payload).get("id") or "accepted")
            except (ValueError,AttributeError):return "accepted"
        return "accepted"

def dispatch_one(profiles,job,quota_input,ledger,env=None,transport=None,now=None):
    env=os.environ if env is None else env
    if env.get("FEDERATION_ENABLE_DISPATCH")!="1" or env.get("FEDERATION_DURABLE_LEDGER")!="1":
        raise ValueError("Dispatch disabled; durable private cloud ledger must be explicitly enabled")
    if env.get("DYNO"):raise ValueError("Do not dispatch using ephemeral Heroku filesystem")
    ledger=Path(ledger)
    if not ledger.is_file():raise ValueError("Provision a private durable ledger file before enabling")
    if ledger.stat().st_mode & 0o077:raise ValueError("Ledger must be private (0600)")
    when=now or datetime.now(timezone.utc); quotas=normalize_quota(quota_input,when)
    period=when.strftime("%Y-%m"); submitter=transport or submit
    with closing(sqlite3.connect(str(ledger),timeout=15)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reservations (profile TEXT, revision TEXT, period TEXT, provider TEXT, amount REAL, status TEXT, provider_id TEXT, PRIMARY KEY(profile,revision))")
        db.commit();db.execute("BEGIN IMMEDIATE")
        existing=db.execute("SELECT status FROM reservations WHERE profile=? AND revision=?",(job.get("profile"),job.get("revision"))).fetchone()
        if existing:
            db.rollback();return {"status":"duplicate_or_held","prior_status":existing[0]}
        # Conservatively reserve all attempted jobs this month, including uncertain submissions.
        for p,amount in db.execute("SELECT provider, SUM(amount) FROM reservations WHERE period=? GROUP BY provider",(period,)):
            if quotas.get(p,{}).get("remaining") is not None:quotas[p]["remaining"]=max(0,quotas[p]["remaining"]-amount)
        decision=route_jobs(profiles,[job],quotas)["decisions"][0]
        if decision["status"]!="routed":db.rollback();return decision
        p=decision["provider"]; profile=profiles[job["profile"]]; target=profile["targets"][p]
        spec=request_spec(p,target,job["revision"])
        if not env.get(spec[3]):db.rollback();raise ValueError("Separate dispatch credential is missing")
        db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,?)",(job["profile"],job["revision"],period,p,decision["reserved"],"reserved",None));db.commit()
        try:
            provider_id=submitter(spec,env)
        except Exception:
            db.execute("UPDATE reservations SET status='uncertain' WHERE profile=? AND revision=?",(job["profile"],job["revision"]));db.commit()
            return {**decision,"status":"uncertain","reason":"Do not retry; reconcile the provider and ledger manually."}
        db.execute("UPDATE reservations SET status='submitted',provider_id=? WHERE profile=? AND revision=?",(provider_id,job["profile"],job["revision"]));db.commit()
        return {**decision,"status":"submitted","provider_id":provider_id}
