import unittest
from federation.analyze import analyze_workflow,job_minutes,repeated_runs
from federation.audit import plan,inventory
from federation.demo import report
from federation.providers import GitHub, Azure, Heroku
from federation.http import Client,APIError

class AnalysisTests(unittest.TestCase):
    def test_workflow(self):
        d=analyze_workflow("ci.yml","on: [push, pull_request]\njobs:\n  test:\n    runs-on: windows-latest\n    steps:\n      - run: pip install -e .\n      - run: python -m playwright install chromium\n")
        self.assertEqual(d["events"],["push","pull_request"])
        codes={v["code"] for v in d["findings"]}
        self.assertTrue({"dual_trigger","dependency_cache","windows_runner","browser_setup"}.issubset(codes))
    def test_minutes(self):
        t={"started_at":"2026-01-01T00:00:00Z","completed_at":"2026-01-01T00:01:01Z","runner_name":"runner","conclusion":"success"}
        out=job_minutes([{**t,"labels":["ubuntu-latest"]},{**t,"labels":["self-hosted","linux"]},{**t,"runner_name":"","labels":["windows-latest"]},{**t,"labels":["custom-linux"]}])
        self.assertEqual(out,{"linux":2,"windows":0,"macos":0,"self_hosted":2,"unknown":2,"excluded":1})
    def test_repeats(self):
        x={"head_sha":"abc","path":"ci"}
        self.assertEqual(repeated_runs([{**x,"event":"push"},{**x,"event":"pull_request"}])["push_pr_overlap_groups"],1)
    def test_bad_yaml(self):
        self.assertEqual(analyze_workflow("bad","[")["findings"][0]["code"],"parse_error")
    def test_quota(self):
        x=plan(3622,1722,18,1800,1000,0,500,0)
        self.assertEqual(x["azure_windows"],1722)
        self.assertEqual(x["azure_linux"],78)
        self.assertEqual(x["github_linux"],3000)
        self.assertEqual(x["heroku_candidate_minutes"],500)
        self.assertEqual(x["queued_linux"],44)
    def test_no_credentials(self):
        self.assertTrue(all(p["status"]=="not_configured" for p in inventory(env={})["providers"].values()))
    def test_demo(self):
        self.assertEqual(report()["mode"],"demo")
    def test_reject_other_hosts(self):
        with self.assertRaises(ValueError):Client("not.example",{})
class Fake:
    def __init__(self,m):self.m=m
    def get(self,path,params=None,headers=None):
        if path not in self.m:raise APIError(404,path)
        return self.m[path],{}
class ProviderTests(unittest.TestCase):
    def test_github_fixture(self):
        import base64
        p="/repos/example/demo"
        f=Fake({"/user/repos":[{"full_name":"example/demo","visibility":"private"}],p+"/contents/.github/workflows":[{"type":"file","name":"ci.yml","path":".github/workflows/ci.yml"}],p+"/contents/.github/workflows/ci.yml":{"encoding":"base64","content":base64.b64encode(b"on: push\njobs: {}").decode()},p+"/actions/runs":{"workflow_runs":[{"id":1,"status":"completed","path":"ci.yml","head_sha":"a","event":"push"}]},p+"/actions/runs/1/jobs":{"jobs":[{"runner_name":"x","labels":["ubuntu-latest"],"started_at":"2026-01-01T00:00:00Z","completed_at":"2026-01-01T00:01:00Z"}]}})
        x=GitHub("",f).audit()["repositories"][0]
        self.assertEqual(x["minutes"]["linux"],1);self.assertEqual(x["sampled_runs"],1);self.assertEqual(len(x["workflows"]),1)
    def test_azure_fixture(self):
        f=Fake({"/demo/_apis/projects":{"value":[{"id":"p","name":"Example"}]},"/demo/p/_apis/build/builds":{"value":[{"startTime":"2026-01-01T00:00:00Z","finishTime":"2026-01-01T00:10:00Z","result":"succeeded"}]}})
        self.assertEqual(Azure("demo","",f).audit()["projects"][0]["elapsed_build_minutes"],10)
    def test_heroku_fixture(self):
        f=Fake({"/apps":[{"id":"a","name":"example","region":{"name":"us"}}],"/apps/a/dynos":[{"type":"web","size":"eco","state":"up"}]})
        self.assertEqual(Heroku("",f).audit()["apps"][0]["dynos"][0]["size"],"eco")
class WebTests(unittest.TestCase):
    def test_demo_endpoint(self):
        from fastapi.testclient import TestClient
        from federation.web import app
        c=TestClient(app)
        self.assertEqual(c.get("/api/audit").json()["report"]["mode"],"demo")
        self.assertEqual(c.post("/api/refresh").status_code,403)
        self.assertEqual(c.get("/").status_code,200)
        self.assertEqual(c.get("/api/plan").status_code,200)
