"""Static workflow analysis. Does not evaluate expressions or run workflow code."""
import math
from datetime import datetime
import yaml

# BaseLoader preserves "on" and expressions as strings and never instantiates objects.
def analyze_workflow(path, content):
    findings = []
    def add(code, detail, severity="info"):
        findings.append({"code":code,"severity":severity,"detail":detail})
    if len(content) > 512_000:
        return {"path":path,"jobs":[],"findings":[{"code":"too_large","severity":"warning","detail":"Workflow exceeds analysis limit."}]}
    try:
        doc = yaml.load(content, Loader=yaml.BaseLoader)
    except yaml.YAMLError:
        return {"path":path,"jobs":[],"findings":[{"code":"parse_error","severity":"warning","detail":"YAML could not be parsed."}]}
    if not isinstance(doc, dict):
        doc = {}
    trigger = doc.get("on", {})
    events = [trigger] if isinstance(trigger,str) else list(trigger) if isinstance(trigger,(dict,list)) else []
    if "push" in events and "pull_request" in events:
        add("dual_trigger","Push and PR triggers coexist; compare scope and required checks before changing.")
    if not doc.get("concurrency"):
        add("no_concurrency","No workflow-level concurrency; inspect duplicate/superseded runs.")
    if isinstance(trigger,dict) and any(e in trigger for e in ["push","pull_request"]):
        if not any(isinstance(trigger.get(e),dict) and any(k in trigger[e] for k in ["paths","paths-ignore"]) for e in ["push","pull_request"]):
            add("no_path_filter","No push/PR path filters detected; consider affected-component checks without bypassing required checks.")
    jobs = []
    raw_jobs = doc.get("jobs",{})
    if not isinstance(raw_jobs,dict): raw_jobs={}
    for name,job in raw_jobs.items():
        if not isinstance(job,dict): continue
        runner=job.get("runs-on","reusable workflow" if job.get("uses") else "unknown")
        r=" ".join(map(str,runner)) if isinstance(runner,list) else str(runner)
        steps=job.get("steps",[])
        if not isinstance(steps,list): steps=[]
        # Never echo command contents; only classify known patterns.
        install=False; cache=False; browser=False; docker=False; docker_cache=False
        for step in steps:
            if not isinstance(step,dict): continue
            use=str(step.get("uses","")).lower(); run=str(step.get("run","")).lower()
            opts=step.get("with",{}); opts=opts if isinstance(opts,dict) else {}
            cache |= ("actions/cache" in use or "rust-cache" in use or str(opts.get("cache","")).lower() not in ("","false","none"))
            if "actions/cache" in use:
                key=str(opts.get("key",""))
                if not key or "hashfiles(" not in key.lower():
                    add("cache_key",f"{name}: cache key lacks a detected lockfile hash; verify invalidation and OS/toolchain separation.")
            if ("setup-node" in use or "setup-python" in use or "setup-java" in use) and str(opts.get("cache","")).lower() in ("","false"):
                add("setup_cache",f"{name}: setup action has no explicit cache option; inspect package-manager cache support.")
            install |= any(s in run for s in ["pip install","uv sync","npm ci","pnpm install","cargo build","bundle install","poetry install"])
            browser |= "playwright install" in run
            docker |= "docker/build-push-action" in use or "docker build" in run
            docker_cache |= "cache-from" in opts or "cache-to" in opts or "--cache-from" in run or "--cache-to" in run
        if install and not cache: add("dependency_cache",f"{name}: dependency install without an explicit detected cache.")
        if browser: add("browser_setup",f"{name}: browser installation detected; benchmark cached or prebuilt browsers.")
        if len(steps)>0 and job.get("strategy") and isinstance(job.get("strategy"),dict) and job["strategy"].get("matrix"):
            add("matrix_review",f"{name}: review matrix cardinality and redundant platform combinations; preserve coverage.")
        if docker and not docker_cache: add("docker_cache",f"{name}: container build without explicit cache configuration.")
        if "windows" in r.lower(): add("windows_runner",f"{name}: Windows runner; validate platform-specific tests before migration.")
        if "self-hosted" in r.lower(): add("self_hosted",f"{name}: self-hosted runner; verify cloud-only policy and availability.")
        jobs.append({"name":str(name),"runner":r,"matrix":bool(isinstance(job.get("strategy"),dict) and job["strategy"].get("matrix")),"dependency_cache":bool(cache)})
    return {"path":path,"events":events,"jobs":jobs,"findings":findings}

def rounded_minutes(start,end):
    try:
        a=datetime.fromisoformat(start.replace("Z","+00:00")); b=datetime.fromisoformat(end.replace("Z","+00:00"))
        seconds=(b-a).total_seconds()
        return math.ceil(seconds/60) if seconds>=0 else None
    except (AttributeError,ValueError,TypeError): return None

def job_minutes(jobs):
    out={"linux":0,"windows":0,"macos":0,"self_hosted":0,"unknown":0,"excluded":0}
    for job in jobs:
        if not job.get("runner_name") or job.get("conclusion")=="skipped":
            out["excluded"]+=1;continue
        m=rounded_minutes(job.get("started_at"),job.get("completed_at"))
        if m is None: out["excluded"]+=1;continue
        labels=" ".join(job.get("labels") or []).lower()
        # Only recognized standard hosted labels; larger/custom labels stay unpriced.
        label_set=set(job.get("labels") or [])
        standard_linux={"ubuntu-latest","ubuntu-24.04","ubuntu-22.04","ubuntu-26.04"}
        standard_windows={"windows-latest","windows-2022","windows-2025"}
        standard_mac={"macos-latest","macos-14","macos-15","macos-26"}
        k="self_hosted" if "self-hosted" in labels else "linux" if label_set & standard_linux else "windows" if label_set & standard_windows else "macos" if label_set & standard_mac else "unknown"
        out[k]+=m
    return out

def repeated_runs(runs):
    groups={}
    for r in runs:
        if not r.get("head_sha") or not r.get("path"): continue
        k=(r["path"],r["head_sha"])
        groups.setdefault(k,[]).append(r)
    return {"duplicate_candidate_runs":sum(max(0,len(v)-1) for v in groups.values()),"same_sha_workflow_groups":sum(len(v)>1 for v in groups.values()),"push_pr_overlap_groups":sum({"push","pull_request"}.issubset({x.get("event") for x in v}) for v in groups.values()),"cancelled":sum(x.get("conclusion")=="cancelled" for x in runs),"failed":sum(x.get("conclusion")=="failure" for x in runs)}
