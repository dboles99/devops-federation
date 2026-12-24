import unittest
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from federation.auth import GitHubSignIn,FLOW_COOKIE,SESSION_COOKIE,SESSION_TTL
from fastapi.testclient import TestClient
from federation import web

class AuthTests(unittest.TestCase):
    def setUp(self):
        self.env={"FEDERATION_OAUTH_CLIENT_ID":"example","FEDERATION_OAUTH_CLIENT_SECRET":"fixture",
                  "FEDERATION_OAUTH_CALLBACK":"https://testserver/auth/callback",
                  "FEDERATION_GITHUB_USER_IDS":"42"}
        self.now=100
        self.auth=GitHubSignIn(self.env,clock=lambda:self.now,exchange=lambda code,verifier:{"id":42,"login":"example"})
    def test_flow(self):
        flow,url=self.auth.begin()
        q=parse_qs(urlsplit(url).query)
        self.assertEqual(q["code_challenge_method"],["S256"])
        self.assertNotIn("repo",url)
        session=self.auth.complete(flow,q["state"][0],"code")
        self.assertEqual(self.auth.user(session)["login"],"example")
        with self.assertRaises(ValueError): self.auth.complete(flow,q["state"][0],"code")
        self.now+=SESSION_TTL+1
        self.assertIsNone(self.auth.user(session))
    def test_wrong_state(self):
        flow,url=self.auth.begin()
        with self.assertRaises(ValueError): self.auth.complete(flow,"wrong","code")
    def test_wrong_account(self):
        self.auth.exchange=lambda *_:{"id":43}
        flow,url=self.auth.begin()
        with self.assertRaises(ValueError): self.auth.complete(flow,parse_qs(urlsplit(url).query)["state"][0],"code")
    def test_hosted_unconfigured(self):
        with patch.object(web,"demo_mode",False),patch.object(web,"identity",GitHubSignIn({})):
            c=TestClient(web.app,base_url="https://testserver")
            self.assertEqual(c.get("/").status_code,503)
            self.assertEqual(c.get("/api/audit").status_code,503)
    def test_authenticated_routes_and_logout(self):
        with patch.object(web,"demo_mode",False),patch.object(web,"identity",self.auth):
            c=TestClient(web.app,base_url="https://testserver")
            self.assertEqual(c.get("/api/audit").status_code,401)
            redir=c.get("/auth/login",follow_redirects=False)
            self.assertIn("HttpOnly",redir.headers["set-cookie"])
            self.assertIn("Secure",redir.headers["set-cookie"])
            state=parse_qs(urlsplit(redir.headers["location"]).query)["state"][0]
            callback=c.get("/auth/callback",params={"code":"fixture","state":state},follow_redirects=False)
            self.assertEqual(callback.status_code,303)
            self.assertEqual(c.get("/api/audit").status_code,200)
            self.assertEqual(c.get("/api/session").json()["login"],"example")
            self.assertEqual(c.post("/auth/logout").status_code,403)
            self.assertEqual(c.post("/auth/logout",headers={"X-Federation-Refresh":"1"}).status_code,200)
            self.assertEqual(c.get("/api/audit").status_code,401)
