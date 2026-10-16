import asyncio
import json
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class JsonTransport(Protocol):
    async def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        raise NotImplementedError

    async def post(self, url: str, body: dict[str, Any]) -> Any:
        raise NotImplementedError


class UrllibJsonTransport:
    def __init__(self, timeout_seconds: int = 30, user_agent: str = "Pinecone-Lacerta/0.1") -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent

    async def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return await asyncio.to_thread(self._request, "GET", self._url(url, params), None)

    async def post(self, url: str, body: dict[str, Any]) -> Any:
        return await asyncio.to_thread(self._request, "POST", url, body)

    def _request(self, method: str, url: str, body: dict[str, Any] | None) -> Any:
        content = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Accept": "application/json", "User-Agent": self.user_agent}
        if content is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = Request(url, data=content, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                text = response.read().decode("utf-8")
        except HTTPError as exc:
            message = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {url}: {message}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"HTTP request failed: {url}") from exc
        if not text.strip():
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"HTTP response is not JSON: {url}") from exc

    def _url(self, url: str, params: dict[str, Any] | None) -> str:
        if not params:
            return url
        query = urlencode({key: value for key, value in params.items() if value is not None})
        return f"{url}{'&' if '?' in url else '?'}{query}" if query else url
