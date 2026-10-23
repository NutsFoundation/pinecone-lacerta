"""Per-execution HTTP settings; retries apply only to idempotent reads."""

import asyncio
import random

import httpx

from heist.scheme.config import LightweightScheme


class SchemeHttpClient:
    def __init__(self, config: LightweightScheme) -> None:
        self.config = config
        self._client = httpx.AsyncClient(
            headers=dict(config.headers), follow_redirects=config.follow_redirects,
            timeout=httpx.Timeout(config.read_timeout_seconds, connect=config.connect_timeout_seconds),
            default_encoding=config.charset, trust_env=config.proxy_strategy == "SystemOnly",
            proxy=config.proxy_url,
        )

    async def __aenter__(self):
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *args):
        await self._client.__aexit__(*args)

    async def get(self, url: str, *, params=None, max_response_bytes: int = 4 * 1024 * 1024) -> httpx.Response:
        return await self.request("GET", url, params=params, max_response_bytes=max_response_bytes)

    async def request(self, method: str, url: str, *, params=None,
                      max_response_bytes: int = 4 * 1024 * 1024) -> httpx.Response:
        method = method.upper()
        if method not in {"GET", "HEAD"}:
            raise ValueError("Scheme HTTP client supports GET and HEAD only")
        if type(max_response_bytes) is not int or max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be a positive integer")
        for attempt in range(self.config.retry_count + 1):
            if self.config.random_delay_max_seconds:
                await asyncio.sleep(random.uniform(self.config.random_delay_min_seconds,
                                                   self.config.random_delay_max_seconds))
            try:
                async with self._client.stream(method, url, params=params) as response:
                    response.raise_for_status()
                    content = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        content.extend(chunk)
                        if len(content) > max_response_bytes:
                            raise ValueError("HTTP response exceeds max_response_bytes")
                    headers = [(name, value) for name, value in response.headers.multi_items()
                               if name.lower() not in {"content-encoding", "content-length"}]
                    result = httpx.Response(response.status_code, headers=headers,
                                            content=bytes(content), request=response.request,
                                            extensions=response.extensions)
                    result.encoding = self.config.charset
                    return result
            except (httpx.TransportError, httpx.HTTPStatusError) as error:
                retryable = not isinstance(error, httpx.HTTPStatusError) or error.response.status_code in {408, 429, 500, 502, 503, 504}
                if not retryable or attempt == self.config.retry_count:
                    raise
                await asyncio.sleep(self.config.retry_delay_seconds)
        raise AssertionError("Unreachable retry state")
