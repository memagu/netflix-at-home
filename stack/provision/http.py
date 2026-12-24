"""Thin requests wrapper for service APIs."""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class ApiError(Exception):
    def __init__(self, response: requests.Response):
        self.status = response.status_code
        self.body = response.text
        super().__init__(
            f"{response.request.method} {response.url} -> HTTP {self.status}: {self.body[:300]}"
        )


class Client:
    def __init__(
        self,
        base_url: str,
        headers: dict[str, str] | None = None,
        timeout: float = 15.0,
        backoff: float = 0.25,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if headers:
            self.session.headers.update(headers)
        retries = Retry(
            total=2,
            status_forcelist=(502, 503, 504),
            allowed_methods=None,
            backoff_factor=backoff,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retries)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    def request(self, method: str, path: str, **kwargs) -> requests.Response:
        response = self.session.request(
            method, f"{self.base_url}/{path.lstrip('/')}", timeout=self.timeout, **kwargs
        )
        if response.status_code >= 400:
            raise ApiError(response)
        return response

    def get(self, path: str, **kwargs) -> requests.Response:
        return self.request("GET", path, **kwargs)

    def get_json(self, path: str):
        return self.get(path).json()

    def post_json(self, path: str, payload) -> requests.Response:
        return self.request("POST", path, json=payload)

    def post_form(self, path: str, payload: dict) -> requests.Response:
        return self.request("POST", path, data=payload)
