"""Small HTTP client wrapper around urllib for service APIs."""

from __future__ import annotations

import http.cookiejar
import json as jsonlib
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping


class HttpError(Exception):
    def __init__(self, status: int | None, url: str, body: str = "", reason: str = ""):
        self.status = status
        self.url = url
        self.body = body
        detail = f"HTTP {status}" if status is not None else (reason or "request failed")
        super().__init__(f"{url}: {detail}: {body[:300]}")


@dataclass(frozen=True)
class Response:
    status: int
    text: str
    headers: Mapping[str, str]

    def json(self) -> Any:
        return jsonlib.loads(self.text)


class HttpClient:
    def __init__(
        self,
        base_url: str,
        headers: Mapping[str, str] | None = None,
        timeout: float = 15.0,
        retries: int = 3,
        backoff: float = 0.5,
        opener: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.base_url = base_url.rstrip("/")
        self.headers = dict(headers or {})
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self._sleep = sleep
        if opener is None:
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        self._opener = opener

    def _url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        return f"{self.base_url}/{path.lstrip('/')}"

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any | None = None,
        form: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        allow_status: tuple[int, ...] = (),
    ) -> Response:
        url = self._url(path)
        req_headers = {**self.headers, **dict(headers or {})}
        body: bytes | None = None
        if json is not None:
            body = jsonlib.dumps(json).encode()
            req_headers.setdefault("Content-Type", "application/json")
        elif form is not None:
            body = urllib.parse.urlencode(form).encode()
            req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

        attempts = max(1, self.retries + 1)
        for attempt in range(attempts):
            request = urllib.request.Request(
                url, data=body, headers=req_headers, method=method.upper()
            )
            try:
                with self._opener.open(request, timeout=self.timeout) as resp:
                    text = resp.read().decode(errors="replace")
                    return Response(resp.status, text, dict(resp.headers.items()))
            except urllib.error.HTTPError as exc:
                text = exc.read().decode(errors="replace")
                headers = dict(exc.headers.items())
                exc.close()
                if exc.code >= 500 and attempt < attempts - 1:
                    self._sleep(self.backoff * (2**attempt))
                    continue
                if exc.code in allow_status:
                    return Response(exc.code, text, headers)
                raise HttpError(exc.code, url, text) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt < attempts - 1:
                    self._sleep(self.backoff * (2**attempt))
                    continue
                reason = getattr(exc, "reason", str(exc))
                raise HttpError(None, url, reason=str(reason)) from exc
        raise AssertionError("unreachable")

    def get(self, path: str, **kwargs: Any) -> Response:
        return self.request("GET", path, **kwargs)

    def post_json(self, path: str, payload: Any, **kwargs: Any) -> Response:
        return self.request("POST", path, json=payload, **kwargs)

    def post_form(self, path: str, payload: Mapping[str, Any], **kwargs: Any) -> Response:
        return self.request("POST", path, form=payload, **kwargs)

    def get_json(self, path: str, **kwargs: Any) -> Any:
        return self.get(path, **kwargs).json()
