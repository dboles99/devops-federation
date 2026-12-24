"""Provider billing observations and explicit, verified quota snapshots."""
from datetime import datetime, timezone
from math import isfinite
from urllib.parse import quote
import json
from .http import Client, APIError

UNITS = {"github":"usd", "azure":"minutes", "heroku":"hours"}
MAX_AGE_SECONDS = 24*3600

def number(value):
    if isinstance(value,bool): raise ValueError("Invalid numeric value")
    n=float(value)
    if not isfinite(n) or n<0: raise ValueError("Nonnegative finite number required")
    return n

def github_billing(username,token,client=None,now=None):
    """Actual enhanced billing API report, not an inferred allowance balance."""
    when=now or datetime.now(timezone.utc)
    c=client or Client("api.github.com",{"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2026-03-10"})
    result,_=c.get("/users/"+quote(username,safe="")+"/settings/billing/usage",{"year":when.year,"month":when.month})
    rows=result.get("usageItems")
    if not isinstance(rows,list): raise ValueError("Invalid billing report")
    groups={}
    for item in rows:
        if str(item.get("product","")).lower()!="actions": continue
        sku=str(item.get("sku","unknown"))
        repo=str(item.get("repositoryName") or "unattributed")
        unit=str(item.get("unitType","unknown"))
        k=(repo,sku,unit)
        g=groups.setdefault(k,{"repository":repo,"sku":sku,"unit":unit,"quantity":0.0,"gross":0.0,"discount":0.0,"net":0.0})
        for key,src in (("quantity","quantity"),("gross","grossAmount"),("discount","discountAmount"),("net","netAmount")):
            g[key]+=number(item.get(src,0))
    entries=list(groups.values())
    return {"status":"connected","source":"GitHub enhanced billing API","period":when.strftime("%Y-%m"),"currency":"USD",
            "actions_gross":round(sum(r["gross"] for r in entries),4),
            "actions_discount":round(sum(r["discount"] for r in entries),4),
            "actions_net":round(sum(r["net"] for r in entries),4),
            "entries":entries,"note":"Billed Actions usage, including discounts; not a statement of remaining included allowance."}

def normalize_quota(data,now=None):
    """A verified private input has explicit units, period, observation time and provenance."""
    now=now or datetime.now(timezone.utc)
    if not isinstance(data,dict): raise ValueError("Quota must be a mapping")
    out={}
    for provider,unit in UNITS.items():
        raw=data.get(provider)
        if raw is None:
            out[provider]={"status":"unknown","unit":unit,"remaining":None}
            continue
        if not isinstance(raw,dict) or raw.get("unit")!=unit:
            raise ValueError("Wrong quota unit: "+provider)
        if raw.get("period")!=now.strftime("%Y-%m"):
            out[provider]={"status":"stale","unit":unit,"remaining":None}
            continue
        observed=datetime.fromisoformat(str(raw.get("observed_at","")).replace("Z","+00:00"))
        if observed.tzinfo is None: raise ValueError("Observation requires timezone")
        age=(now-observed).total_seconds()
        allowance,used=number(raw["allowance"]),number(raw["used"])
        src=raw.get("source")
        if src not in {"provider_dashboard","provider_export","provider_api"}:
            raise ValueError("Verified provider provenance required")
        net=raw.get("net_cost_usd")
        out[provider]={"status":"verified" if 0<=age<=MAX_AGE_SECONDS else "stale","unit":unit,
                       "period":raw["period"],"observed_at":observed.isoformat(),"source":src,
                       "allowance":allowance,"used":used,
                       "remaining":max(0,allowance-used) if 0<=age<=MAX_AGE_SECONDS else None,
                       "net_cost_usd":number(net) if net is not None else None}
    return out

def configured_quotas(env):
    try:return normalize_quota(json.loads(env.get("FEDERATION_QUOTA_JSON") or "{}"))
    except (ValueError,TypeError,KeyError,OverflowError):return {k:{"status":"invalid","unit":v,"remaining":None} for k,v in UNITS.items()}
