"""Minimal HTTP client abstraction used by remote adapters."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from http.client import HTTPResponse
from typing import Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from skillctl.domain.errors import SkillctlError


class HttpError(SkillctlError):
    """Raised when an HTTP request cannot be completed."""


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """Status, raw body and headers returned by an HTTP client."""

    status: int
    body: bytes
    headers: Mapping[str, str]


class HttpClient(Protocol):
    """Perform GET requests and return responses without raising on HTTP status."""

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> HttpResponse: ...


class UrllibHttpClient:
    """Standard-library HTTP client with a bounded timeout."""

    _timeout: float

    def __init__(self, timeout: float = 15.0) -> None:
        self._timeout = timeout

    def get(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> HttpResponse:
        request_headers = {"User-Agent": "skillctl", "Accept": "*/*"}
        if headers is not None:
            request_headers.update(headers)
        request = Request(url, headers=request_headers, method="GET")
        try:
            response = cast(HTTPResponse, urlopen(request, timeout=self._timeout))
            with response:
                return HttpResponse(
                    status=response.status,
                    body=response.read(),
                    headers=dict(response.headers.items()),
                )
        except HTTPError as exc:
            return HttpResponse(
                status=exc.code,
                body=exc.read(),
                headers=dict(exc.headers.items()),
            )
        except (URLError, TimeoutError, OSError) as exc:
            raise HttpError(f"request to {url} failed: {exc}") from exc
