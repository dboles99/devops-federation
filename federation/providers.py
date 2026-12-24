"""GET-only provider inventory. No build dispatch, deployments or billing changes."""
import base64
from datetime import datetime, timezone, timedelta
from urllib.parse import quote
from .http import Client, APIError
from .analyze import analyze_workflow, job_minutes, repeated_runs, rounded_minutes

def q(s): return quote(str(s),safe="")
def now(): return datetime.now(timezone.utc)
def stamp(t): return t.isoformat().replace("+00:00","Z")
def paged_gh(client,path,key=None,limit=100,params=None):
    items=[]; page=1
    while len(items)<limit:
        data,h=client.get(path,{**(params or {}),"per_page":min(100,limit-len(items)),"page":page})
        batch=data[key] if key else data
        if not isinstance(batch,list): raise APIError("unexpected response",path)
        items.extend(batch)
        if 'rel="next"' not in h.get("link",""): return items[:limit],False
        if not batch: break
        page+=1
    return items[:limit],True

class GitHub:
    def __init__(self,token,client=None):
        self.client=client or Client("api.github.com",{"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"})
    def audit(self,days=30,max_repos=100,max_runs=100,sample=10,explicit_repositories=None):
        c=self.client; repos,truncated=([],False) if explicit_repositories else paged_gh(c,"/user/repos",limit=max_repos,params={"affiliation":"owner,collaborator,organization_member","sort":"pushed","direction":"desc"})
        results=[]; inaccessible=[]
        # Explicit targets cover selected private repositories omitted from discovery.
        # Exact owner/name only; GET requests never widen token permissions.
        if explicit_repositories:
            import re
            wanted=list(dict.fromkeys(explicit_repositories))
            if len(wanted)>max_repos or any(not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",name) for name in wanted):
                raise ValueError("Invalid explicit repository selection")
            repos=[]
            for full in wanted:
                owner,name=full.split("/",1)
                try:
                    repo,_=c.get(f"/repos/{q(owner)}/{q(name)}")
                    repos.append(repo)
                except APIError as exc:
                    inaccessible.append({"name":full,"status":"inaccessible","code":str(exc.code)})
            truncated=False
        for repo in repos:
            full=repo["full_name"]; owner,name=full.split("/",1); p=f"/repos/{q(owner)}/{q(name)}"
            row={"name":full,"visibility":repo.get("visibility","private" if repo.get("private") else "public"),"archived":bool(repo.get("archived")),"workflows":[],"warnings":[],"runs_observed":0,"sampled_runs":0,"minutes":{}}
            results.append(row)
            try:
                files,_=c.get(p+"/contents/.github/workflows")
                if not isinstance(files,list): files=[]
                for f in files:
                    if f.get("type")!="file" or not f.get("name","").lower().endswith((".yml",".yaml")):continue
                    try:
                        data,_=c.get(p+"/contents/"+"/".join(q(s) for s in f["path"].split("/")))
                        if data.get("encoding")!="base64": raise APIError("unsupported file encoding",f["path"])
                        content=base64.b64decode(data["content"]).decode("utf-8")
                        row["workflows"].append(analyze_workflow(f["path"],content))
                    except (APIError,ValueError,KeyError,UnicodeError) as e: row["warnings"].append(f"Workflow unavailable: {f.get('name','unknown')}")
            except APIError as e:
                row["warnings"].append("Workflow directory missing or inaccessible" if e.code==404 else str(e))
            try:
                cache,_=c.get(p+"/actions/cache/usage")
                row["cache_usage"]={"status":"connected","bytes":cache.get("active_caches_size_in_bytes"),"count":cache.get("active_caches_count")}
            except APIError:row["cache_usage"]={"status":"unavailable"}
            try:
                runs,limited=paged_gh(c,p+"/actions/runs","workflow_runs",max_runs,{"created":">="+stamp(now()-timedelta(days=days))})
                row["runs_observed"]=len(runs); row["runs_truncated"]=limited; row.update(repeated_runs(runs))
                completed=[r for r in runs if r.get("status")=="completed"]
                n=min(sample,len(completed))
                # Evenly spaced over retrieved chronological run history. No extrapolation.
                selected=[completed[(2*i+1)*len(completed)//(2*n)] for i in range(n)] if n else []
                for run in selected:
                    try:
                        jobs,limited=paged_gh(c,p+f"/actions/runs/{q(run['id'])}/jobs","jobs",1000,{"filter":"all"})
                        if limited: row["warnings"].append("Job limit reached; observed minutes incomplete")
                        for k,v in job_minutes(jobs).items(): row["minutes"][k]=row["minutes"].get(k,0)+v
                        row["sampled_runs"]+=1
                    except APIError as e: row["warnings"].append(str(e))
            except APIError as e: row["warnings"].append(str(e))
        return {"status":"connected","inventory_truncated":truncated,"repositories":results,"inaccessible_repositories":inaccessible,"visibility_counts":{"public":sum(r["visibility"]=="public" for r in results),"private":sum(r["visibility"]=="private" for r in results),"internal":sum(r["visibility"]=="internal" for r in results)},"notes":["Observed sampled job minutes only; public standard runners and self-hosted minutes are not charged. Billing exports remain authoritative.","GitHub API limits filtered searches; increase limits or use narrower periods for a census."]}

class Azure:
    def __init__(self,org,pat,client=None):
        self.org=q(org); auth=base64.b64encode(f":{pat}".encode()).decode()
        self.client=client or Client("dev.azure.com",{"Authorization":"Basic "+auth,"Accept":"application/json"})
    def _pages(self,path,limit,params):
        rows=[]; token=None; seen=set()
        while len(rows)<limit:
            args={**params,"$top":min(100,limit-len(rows)),"api-version":"7.1"}
            if token:args["continuationToken"]=token
            data,h=self.client.get(path,args); batch=data.get("value",[]);rows.extend(batch)
            token=h.get("x-ms-continuationtoken")
            if not token:return rows[:limit],False
            if token in seen or not batch:break
            seen.add(token)
        return rows[:limit],True
    def audit(self,days=30,max_projects=100,max_builds=100):
        prefix=f"/{self.org}/_apis/projects"; projects,truncated=self._pages(prefix,max_projects,{})
        results=[]
        for p in projects:
            row={"name":p["name"],"builds_observed":0,"elapsed_build_minutes":0,"failed":0,"cancelled":0,"warnings":[]}; results.append(row)
            try:
                builds,limited=self._pages(f"/{self.org}/{q(p['id'])}/_apis/build/builds",max_builds,{"minTime":stamp(now()-timedelta(days=days)),"queryOrder":"finishTimeDescending"})
                row["builds_observed"]=len(builds);row["builds_truncated"]=limited
                row.update(repeated_runs([{"head_sha":b.get("sourceVersion"),"path":str((b.get("definition") or {}).get("id","")),"event":b.get("reason"),"conclusion":{"failed":"failure","canceled":"cancelled"}.get(b.get("result"),b.get("result"))} for b in builds]))
                for b in builds:
                    row["elapsed_build_minutes"]+=rounded_minutes(b.get("startTime"),b.get("finishTime")) or 0
            except APIError as e:row["warnings"].append(str(e))
        return {"status":"connected","inventory_truncated":truncated,"projects":results,"notes":["Elapsed build duration is not hosted job billing and may include parallel stages. Use Azure usage/parallel-job settings to verify remaining quota."]}

class Heroku:
    def __init__(self,key,client=None):
        self.client=client or Client("api.heroku.com",{"Authorization":f"Bearer {key}","Accept":"application/vnd.heroku+json; version=3"})
    def _pages(self,path,limit=100):
        rows=[]; header={"Range":"id ..; max="+str(min(limit,100))}; seen=set()
        while len(rows)<limit:
            data,h=self.client.get(path,headers=header);rows.extend(data)
            nxt=h.get("next-range")
            if not nxt:return rows[:limit],False
            if nxt in seen or not data: break
            seen.add(nxt);header={"Range":nxt}
        return rows[:limit],True
    def audit(self,max_apps=100):
        apps,truncated=self._pages("/apps",max_apps);rows=[]
        for a in apps:
            row={"name":a["name"],"region":(a.get("region") or {}).get("name"),"dynos":[],"warnings":[]};rows.append(row)
            try:
                dynos,limited=self._pages(f"/apps/{q(a['id'])}/dynos",100)
                row["dynos"]=[{k:d.get(k) for k in ["type","size","state"]} for d in dynos];row["dynos_truncated"]=limited
            except APIError as e:row["warnings"].append(str(e))
        return {"status":"connected","inventory_truncated":truncated,"apps":rows,"notes":["Current dyno inventory is not monthly Eco-hour usage or student-credit balance. Enter verified allowance and usage manually."]}
