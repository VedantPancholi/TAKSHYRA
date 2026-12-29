"""Dependency-free reporting client for the development API.

Imports only Python's standard library, so a reporting job need not import the
server or cloud SDKs. No automatic retries: persist and replay the exact report.
"""

import base64
import ipaddress
import json
import re
from http.client import HTTPException as HTTPProtocolError
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID


class ReportingError(RuntimeError):
    def __init__(self, status: int | None = None):
        self.status = status
        super().__init__(f"Report delivery failed (HTTP {status})" if status else
                         "Report delivery failed; keep the report and retry when reachable")


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ReportingClient:
    def __init__(self, base_url: str, *, tenant: str, username: str, password: str,
                 timeout: float = 10):
        url = urlsplit(base_url)
        try:
            loopback = ipaddress.ip_address(url.hostname or "").is_loopback
        except ValueError:
            loopback = url.hostname == "localhost"
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or url.path not in {"", "/"}
                or (url.scheme != "https" and not (url.scheme == "http" and loopback))):
            raise ValueError("Use an HTTPS origin, or loopback HTTP for local development")
        if (not re.fullmatch(r"[a-z0-9-]{1,50}", tenant) or not username or not password
                or ":" in username or any(c in username + password for c in "\r\n")
                or not 0 < timeout <= 120):
            raise ValueError("Invalid reporter credentials, tenant or timeout")
        self._base_url = base_url.rstrip("/") + "/api/v1"
        self._headers = {
            "Content-Type": "application/json", "X-Tenant-Slug": tenant,
            "Authorization": "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode(),
        }
        self._timeout = timeout
        self._opener = build_opener(NoRedirects())

    def _post(self, path: str, payload: dict) -> dict:
        body = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        if len(body) > 8192:
            raise ValueError("Report exceeds 8192 bytes")
        request = Request(self._base_url + path, data=body, headers=self._headers, method="POST")
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                if response.status not in {200, 201}:
                    raise ReportingError(response.status)
                data = response.read(65537)
                if len(data) > 65536:
                    raise ReportingError(response.status)
                result = json.loads(data)
                if not isinstance(result, dict):
                    raise ReportingError(response.status)
                return result
        except HTTPError as exc:
            status = exc.code
            exc.close()
            raise ReportingError(status) from None
        except (URLError, OSError, ValueError, HTTPProtocolError):
            raise ReportingError() from None

    def register(self, name: str) -> dict:
        return self._post("/pipelines", {"name": name})

    def report(self, pipeline_id: str, report: dict) -> dict:
        return self._post(f"/pipelines/{UUID(pipeline_id)}/observations", report)
