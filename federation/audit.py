import os
from datetime import datetime,timezone
from .providers import GitHub, Azure, Heroku
from .http import APIError
from .billing import github_billing,configured_quotas

def inventory(days=30,max_repos=100,max_runs=100,sample=10, env=None):
    e=os.environ if env is None else env
    report={"schema_version":2,"mode":"live","generated_at":datetime.now(timezone.utc).isoformat(),"days":days,"limits":{"repositories":max_repos,"runs_per_repo":max_runs,"sample_per_repo":sample},"providers":{}}
    definitions={
        "github":(bool(e.get("GITHUB_TOKEN")),lambda:GitHub(e["GITHUB_TOKEN"]).audit(days,max_repos,max_runs,sample,[x.strip() for x in e.get("GITHUB_REPOSITORIES","").split(",") if x.strip()] or None)),
        "azure":(bool(e.get("AZURE_DEVOPS_ORG") and e.get("AZURE_DEVOPS_PAT")),lambda:Azure(e["AZURE_DEVOPS_ORG"],e["AZURE_DEVOPS_PAT"]).audit(days,max_repos,max_runs)),
        "heroku":(bool(e.get("HEROKU_API_KEY")),lambda:Heroku(e["HEROKU_API_KEY"]).audit(max_repos))}
    for name,(ready,run) in definitions.items():
        if not ready:report["providers"][name]={"status":"not_configured"};continue
        try: report["providers"][name]=run()
        except APIError as exc: report["providers"][name]={"status":"error","error":str(exc)}
        except Exception: report["providers"][name]={"status":"error","error":"Unexpected provider response; review API access and retry."}
    report["quota"]=configured_quotas(e)
    if e.get("GITHUB_BILLING_TOKEN") and e.get("GITHUB_BILLING_USERNAME"):
        try:report["billing"]=github_billing(e["GITHUB_BILLING_USERNAME"],e["GITHUB_BILLING_TOKEN"])
        except (APIError,ValueError,TypeError):report["billing"]={"status":"unavailable","note":"Check Plan read permission and enhanced billing availability."}
    else:report["billing"]={"status":"not_configured","note":"Separate GitHub billing token with Plan: read is required."}
    return report

def cost(minutes,public=False):
    rates={"linux":.006,"windows":.010,"macos":.062}
    return round(sum(minutes.get(k,0)*v for k,v in rates.items()) if not public else 0,2)

def plan(linux,windows,github_credit=18,azure_minutes=1800,heroku_hours=1000,used_heroku_hours=0,portable_small=0,reserve=.1):
    """Illustrative planning, not dispatch. Allocate Azure to Windows first."""
    if any(x<0 for x in [linux,windows,github_credit,azure_minutes,heroku_hours,used_heroku_hours,portable_small]) or not 0<=reserve<=1:
        raise ValueError("Non-negative usage and reserve from 0 to 1 required")
    az=int(azure_minutes*(1-reserve)); aw=min(windows,az); al=min(linux,az-aw)
    left_w=windows-aw;left_l=linux-al
    gh=github_credit*(1-reserve); gw=min(left_w,int((gh+1e-9)/.010)); gh-=gw*.010
    gl=min(left_l,int((gh+1e-9)/.006))
    # Only explicitly confirmed small Linux jobs are eligible; dyno minutes are nominal.
    h=min(left_l-gl,portable_small,max(0,int((heroku_hours*(1-reserve)-used_heroku_hours)*60)))
    return {"azure_windows":aw,"azure_linux":al,"github_windows":gw,"github_linux":gl,"heroku_candidate_minutes":h,"queued_windows":left_w-gw,"queued_linux":left_l-gl-h,"notes":["Nominal capacity, not equivalent performance. Heroku candidates require an eligibility and RAM benchmark. No job is dispatched."]}
