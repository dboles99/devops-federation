"""Identity-only GitHub OAuth, with one-time state and server-side sessions."""
import base64
import hashlib
import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from .http import NoRedirect

FLOW_COOKIE = "__Host-federation-flow"
SESSION_COOKIE = "__Host-federation-session"
FLOW_TTL = 600
SESSION_TTL = 8 * 3600
MAX_ENTRIES = 1024

class LoginError(ValueError):
    """Fixed, non-secret diagnostic category; never include provider response."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code

class GitHubSignIn:
    def __init__(self, env=None, clock=time.monotonic, exchange=None):
        env = os.environ if env is None else env
        self.client_id = env.get("FEDERATION_OAUTH_CLIENT_ID", "")
        self.client_secret = env.get("FEDERATION_OAUTH_CLIENT_SECRET", "")
        self.callback = env.get("FEDERATION_OAUTH_CALLBACK", "")
        self.allowed = {i.strip() for i in env.get("FEDERATION_GITHUB_USER_IDS", "").split(",") if i.strip()}
        self.clock = clock
        self.exchange = exchange or self._exchange
        self.flows, self.sessions = {}, {}
        self.lock = threading.Lock()

    @property
    def configured(self):
        u = urlsplit(self.callback)
        return bool(self.client_id and self.client_secret and self.allowed and
                    all(i.isdecimal() for i in self.allowed) and
                    u.scheme == "https" and u.netloc and not u.username and not u.password and
                    not u.query and not u.fragment and u.path == "/auth/callback")

    def _put(self, store, token, value, ttl):
        now = self.clock()
        for key in list(store):
            if store[key][0] <= now:
                del store[key]
        if len(store) >= MAX_ENTRIES:
            raise ValueError("Session capacity reached")
        store[token] = (now + ttl, value)

    def begin(self):
        if not self.configured:
            raise ValueError("Identity provider not configured")
        flow, state, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        with self.lock:
            self._put(self.flows, flow, (state, verifier), FLOW_TTL)
        url = "https://github.com/login/oauth/authorize?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.callback,
            "scope": "", "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "allow_signup": "false",
        })
        return flow, url

    def complete(self, flow, state, code):
        if not self.configured or not flow or not state or not code:
            raise LoginError("missing_login_input")
        with self.lock:
            stored = self.flows.pop(flow, None)
        if not stored or stored[0] <= self.clock():
            raise LoginError("login_expired_or_missing")
        if not secrets.compare_digest(stored[1][0], state):
            raise LoginError("state_mismatch")
        identity = self.exchange(code, stored[1][1])
        uid = str(identity.get("id", ""))
        if uid not in self.allowed:
            raise LoginError("account_not_allowed")
        token = secrets.token_urlsafe(32)
        with self.lock:
            self._put(self.sessions, token, {"id": uid, "login": str(identity.get("login", ""))}, SESSION_TTL)
        return token

    def user(self, token):
        with self.lock:
            stored = self.sessions.get(token)
            if stored and stored[0] > self.clock() and stored[1]["id"] in self.allowed:
                return stored[1]
            self.sessions.pop(token, None)
        return None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    def _exchange(self, code, verifier):
        # OAuth credentials never enter the audit adapter or its output.
        opener = build_opener(NoRedirect())
        request = Request("https://github.com/login/oauth/access_token",
                          data=urlencode({"client_id": self.client_id, "client_secret": self.client_secret,
                                          "code": code, "redirect_uri": self.callback,
                                          "code_verifier": verifier}).encode(),
                          headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded",
                                   "User-Agent": "devops-federation"}, method="POST")
        try:
            with opener.open(request, timeout=15) as response:
                result = json.loads(response.read(65536))
            token = result.get("access_token")
            # This dedicated OAuth app must never have access to repository scopes.
            if not token:
                # Only report preselected categories, never raw provider data.
                reason = result.get("error")
                raise LoginError({
                    "incorrect_client_credentials": "oauth_client_credentials_invalid",
                    "bad_verification_code": "oauth_code_invalid",
                    "redirect_uri_mismatch": "oauth_callback_mismatch",
                    "incorrect_code_verifier": "oauth_pkce_mismatch",
                }.get(reason, "oauth_exchange_rejected"))
            if (result.get("scope") or "").strip():
                raise LoginError("unexpected_oauth_scope")
            request = Request("https://api.github.com/user",
                              headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                                       "User-Agent": "devops-federation"})
            with opener.open(request, timeout=15) as response:
                return json.loads(response.read(65536))
        except LoginError:
            raise
        except (OSError, ValueError, TypeError, KeyError):
            raise LoginError("oauth_provider_request_failed") from None
