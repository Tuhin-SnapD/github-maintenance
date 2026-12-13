"""Shared GitHub REST API client using standard library HTTP with graceful error handling."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass
class ApiResponse:
    """Structured response from GitHub REST API."""

    status: int
    data: Any
    next_url: str | None = None
    error: str | None = None


class GitHubClient:
    """Minimal authenticated GitHub REST API client (never logs credentials)."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: str | None = None, timeout: int = 20) -> None:
        self._token = token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "github-maintenance-platform/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    @staticmethod
    def _parse_next_link(link_header: str | None) -> str | None:
        if not link_header:
            return None
        match = re.search(r'<([^>]+)>;\s*rel="next"', link_header)
        return match.group(1) if match else None

    def get(self, path_or_url: str) -> ApiResponse:
        """Perform a GET request against the GitHub REST API."""
        url = path_or_url if path_or_url.startswith("http") else f"{self.BASE_URL}{path_or_url}"
        req = urllib.request.Request(url, headers=self._headers(), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw else None
                return ApiResponse(
                    status=resp.status,
                    data=data,
                    next_url=self._parse_next_link(resp.headers.get("Link")),
                )
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            return ApiResponse(status=exc.code, data=None, error=body[:400])
        except Exception as exc:
            return ApiResponse(status=0, data=None, error=str(exc))

    def get_paginated(self, path: str) -> tuple[list[Any], int | None]:
        """Retrieve all pages of a list endpoint."""
        items: list[Any] = []
        next_url: str | None = path
        last_status: int | None = None
        while next_url:
            resp = self.get(next_url)
            last_status = resp.status
            if resp.status >= 400 or resp.status == 0:
                return items, resp.status
            if isinstance(resp.data, list):
                items.extend(resp.data)
            elif resp.data is not None:
                items.append(resp.data)
            next_url = resp.next_url
        return items, last_status

    def post(self, path: str, payload: dict[str, Any]) -> ApiResponse:
        """Perform a POST request against the GitHub REST API."""
        return self._write("POST", path, payload)

    def patch(self, path: str, payload: dict[str, Any]) -> ApiResponse:
        """Perform a PATCH request against the GitHub REST API."""
        return self._write("PATCH", path, payload)

    def _write(self, method: str, path: str, payload: dict[str, Any]) -> ApiResponse:
        url = f"{self.BASE_URL}{path}"
        body = json.dumps(payload).encode("utf-8")
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return ApiResponse(status=resp.status, data=json.loads(raw) if raw else None)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            return ApiResponse(status=exc.code, data=None, error=err_body[:400])
        except Exception as exc:
            return ApiResponse(status=0, data=None, error=str(exc))


def resolve_gh_token() -> str:
    """Resolve token from env or `gh auth token` without printing it."""
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        val = os.environ.get(var, "").strip()
        if val:
            return val
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return ""
