"""Bounded, read-only HTTP requests; no redirect or secret-bearing errors."""
import json
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit

HOSTS = {"api.github.com", "dev.azure.com", "api.heroku.com"}
class APIError(RuntimeError):
    def __init__(self, code, path):
        self.code = code
        super().__init__(f"GET {path}: {code}")
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
class Client:
    def __init__(self, host, headers, timeout=30):
        if host not in HOSTS:
            raise ValueError("Unsupported host")
        self.host, self.headers, self.timeout = host, headers, timeout
        self.opener = build_opener(NoRedirect())
    def get(self, path, params=None, headers=None):
        if not path.startswith("/") or path.startswith("//") or "?" in path or "#" in path:
            raise ValueError("Expected relative API path")
        url = f"https://{self.host}{path}" + ("?" + urlencode(params) if params else "")
        req = Request(url, headers={"User-Agent": "devops-federation/0.2", **self.headers, **(headers or {})}, method="GET")
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                raw = response.read(16_000_001)
                if len(raw) > 16_000_000:
                    raise APIError("response too large", path)
                return json.loads(raw), {k.lower():v for k,v in response.headers.items()}
        except HTTPError as e:
            raise APIError(e.code, path) from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise APIError("request failed", path) from None
