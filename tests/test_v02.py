import unittest, tempfile, os
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from federation.billing import normalize_quota,github_billing
from federation.routing import route_jobs
from federation.dispatch import dispatch_one,request_spec
from federation.providers import GitHub
from federation.http import APIError
from federation.analyze import analyze_workflow,repeated_runs
from federation import web
from fastapi.testclient import TestClient

NOW=datetime(2026,12,24,12,tzinfo=timezone.utc)
SHA="a"*40
JOB={"profile":"lint","revision":SHA}
def quota():
    return {p:{"period":"2026-12","observed_at":NOW.isoformat(),"unit":u,"source":"provider_export","allowance":a,"used":0}
            for p,u,a in [("github","usd",10),("azure","minutes",100),("heroku","hours",20)]}
def profiles():
    common={"approved":True,"revision_contract":True,"os":"linux","estimated_minutes":5}
    return {"lint":{"enabled":True,"cloud_only":True,"preserve_required_checks":True,"os":"linux",
        "targets":{"github":{**common,"verified_usd_per_minute":.01,"repository":"example/project","workflow":"lint.yml","ref":"main"},
                   "azure":{**common,"organization":"example","project":"project","pipeline_id":1,"ref":"refs/heads/main"},
                   "heroku":{**common,"task":"self-check","deployed_revision":SHA,"app":"example-app","benchmarked":True,"eco_only":True,"memory_mb":128}}}}
class FakeBilling:
    def get(self,path,params=None):
        return {"usageItems":[{"product":"Actions","sku":"Linux","repositoryName":"project","unitType":"minutes","quantity":30,"grossAmount":3,"discountAmount":2,"netAmount":1},{"product":"Actions","sku":"Linux","repositoryName":"project","unitType":"minutes","quantity":10,"grossAmount":1,"discountAmount":1,"netAmount":0},{"product":"Packages","netAmount":100}]},{}
class FakeGit:
    def get(self,path,params=None):
        if path=="/repos/example/private":return {"full_name":"example/private","private":True},{}
        if path=="/repos/example/denied":raise APIError(404,path)
        if path.endswith("/contents/.github/workflows"):return [],{}
        if path.endswith("/actions/runs"):return {"workflow_runs":[]},{}
        if path.endswith("/actions/cache/usage"):return {"active_caches_count":2,"active_caches_size_in_bytes":123},{}
        raise AssertionError(path)
class V02(unittest.TestCase):
    def test_private_allowlist(self):
        data=GitHub("fixture",FakeGit()).audit(explicit_repositories=["example/private","example/denied"])
        self.assertEqual(data["visibility_counts"]["private"],1)
        self.assertEqual(data["inaccessible_repositories"][0]["status"],"inaccessible")
        self.assertEqual(data["repositories"][0]["cache_usage"]["count"],2)
    def test_actual_billing(self):
        x=github_billing("example","fixture",FakeBilling(),NOW)
        self.assertEqual((x["actions_gross"],x["actions_discount"],x["actions_net"]),(4,3,1))
        self.assertEqual(x["entries"][0]["quantity"],40)
    def test_freshness(self):
        self.assertEqual(normalize_quota(quota(),NOW)["azure"]["remaining"],100)
        self.assertEqual(normalize_quota(quota(),NOW+timedelta(hours=25))["azure"]["status"],"stale")
        q=quota();q["azure"]["unit"]="usd"
        with self.assertRaises(ValueError):normalize_quota(q,NOW)
    def test_duplicate_cache(self):
        r={"head_sha":SHA,"path":"test","event":"push"}
        self.assertEqual(repeated_runs([r,{**r,"event":"pull_request"}])["duplicate_candidate_runs"],1)
        w=analyze_workflow("test.yml","jobs:\n  lint:\n    runs-on: ubuntu-latest\n    steps:\n      - run: npm ci\n      - uses: actions/cache@v4\n        with:\n          key: static\n")
        self.assertIn("cache_key",[f["code"] for f in w["findings"]])
    def test_routing_and_duplicates(self):
        q=quota();q["github"]["used"]=10
        r=route_jobs(profiles(),[JOB,JOB],normalize_quota(q,NOW))
        self.assertEqual(r["decisions"][0]["provider"],"azure")
        self.assertEqual(r["decisions"][1]["status"],"duplicate")
    def test_stale_queues(self):
        r=route_jobs(profiles(),[JOB],normalize_quota(quota(),NOW+timedelta(hours=25)))
        self.assertEqual(r["decisions"][0]["status"],"queued")
    def test_heroku_restrictions(self):
        q=quota();q.pop("github");q.pop("azure");p=profiles()
        self.assertEqual(route_jobs(p,[JOB],normalize_quota(q,NOW))["decisions"][0]["provider"],"heroku")
        p["lint"]["requires_docker"]=True
        self.assertEqual(route_jobs(p,[JOB],normalize_quota(q,NOW))["decisions"][0]["status"],"queued")
        p["lint"]["requires_docker"]=False;p["lint"]["targets"]["heroku"]["deployed_revision"]="b"*40
        self.assertEqual(route_jobs(p,[JOB],normalize_quota(q,NOW))["decisions"][0]["status"],"queued")
    def test_dispatch_disabled(self):
        with self.assertRaises(ValueError):dispatch_one(profiles(),JOB,quota(),"unused",env={})
    def test_dispatch_ledger(self):
        env={"FEDERATION_ENABLE_DISPATCH":"1","FEDERATION_DURABLE_LEDGER":"1","GITHUB_DISPATCH_TOKEN":"fixture"}
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"ledger"; db.touch(mode=0o600)
            calls=[]
            def send(spec,env):calls.append(spec);return "fixture-id"
            a=dispatch_one(profiles(),JOB,quota(),db,env,send,NOW)
            b=dispatch_one(profiles(),JOB,quota(),db,env,send,NOW)
            self.assertEqual(a["status"],"submitted")
            self.assertEqual(b["status"],"duplicate_or_held")
            self.assertEqual(len(calls),1)
    def test_uncertain_no_retry(self):
        env={"FEDERATION_ENABLE_DISPATCH":"1","FEDERATION_DURABLE_LEDGER":"1","GITHUB_DISPATCH_TOKEN":"fixture"}
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"ledger";db.touch(mode=0o600)
            def fail(*args):raise TimeoutError()
            self.assertEqual(dispatch_one(profiles(),JOB,quota(),db,env,fail,NOW)["status"],"uncertain")
            self.assertEqual(dispatch_one(profiles(),JOB,quota(),db,env,fail,NOW)["status"],"duplicate_or_held")
    def test_web_demo_no_dispatch(self):
        with patch.object(web,"demo_mode",True):
            c=TestClient(web.app)
            self.assertEqual(c.post("/api/routing/plan",json=[JOB],headers={"X-Federation-Refresh":"1"}).status_code,403)
            self.assertEqual(c.post("/api/routing/dispatch",json=[JOB]).status_code,404)
if __name__=="__main__":unittest.main()
