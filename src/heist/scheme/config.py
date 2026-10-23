"""Validated subset of the existing Manhattan scheme document."""

import codecs
from dataclasses import dataclass
import json
import re
from typing import Any
from urllib.parse import urlsplit


class SchemeValidationError(ValueError):
    pass


_COMPLEX = {
    "children", "orchestration", "heists", "templatedconfig", "configscope",
    "localconfigs", "extends", "inherit", "inheritance", "$ref", "template",
    "templates", "templateguid", "templateid", "parent", "parents",
}
_BROWSER_SUPPORTED = {
    "HeadConfigGroup", "Charset", "ConnectTimeout", "ReadTimeout", "FollowRedirects",
    "EnableRandomDelay", "RandomDelayMin", "RandomDelayMax", "ProxyStrategy",
    "SystemProxy", "ProxyGroup",
}
_BROWSER_UNSUPPORTED = {
    "AgentConfusion", "SocketTimeout", "WriteTimeout", "FollowSslRedirects",
    "RetryOnConnectionFailure", "EnableCookieJar", "EnableRequestLimit", "MaxRequests",
    "MaxRequestsPerHost", "EnableConnectionPool", "MaxIdleConnections", "KeepAliveSeconds",
    "Proxy", "ProxyUrl", "ProxyType", "ProxyAuth", "ProxyUsername", "ProxyPassword",
    "Verify", "VerifySSL", "VerifyTls", "Cert", "Headers", "UserAgent",
}
_KNOWN_ROOT = {"HeistURL", "RetrysHttpError", "RetrysDelay", "HttpBrowser"}
_ROOT_UNSUPPORTED = {
    "HeistType", "HeistArch", "HookScriptEnable", "BeforeScript", "FinalScript", "ErrorScript",
    "MaximumThread", "TaskFrom", "TaskTo", "FragBase", "FragRange", "WorkingMode", "WorkingPath",
    "FromDeathPoint", "Metier", "FailureConf", "IndexPath", "SpoilPath", "SubHref",
}
_TEMPLATE_EXPRESSION = re.compile(r"\$\{|#\{|\{\{|\{%")
_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")


def _reject_complex(value: Any, path: str = "scheme") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise SchemeValidationError(f"{path} keys must be strings")
            if key.lower() in _COMPLEX:
                raise SchemeValidationError(f"Unsupported lightweight scheme field: {path}.{key}")
            _reject_complex(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_complex(item, f"{path}[{index}]")
    elif isinstance(value, str) and _TEMPLATE_EXPRESSION.search(value):
        raise SchemeValidationError(f"Template expressions are unsupported: {path}")


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise SchemeValidationError(f"{name} must be an integer between {minimum} and {maximum}")
    return value


def _boolean(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise SchemeValidationError(f"{name} must be a boolean")
    return value


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise SchemeValidationError(f"{name} must be text without control characters")
    return value.strip()


def _proxy(value: Any, name: str) -> str:
    if not isinstance(value, dict) or set(value) != {"host", "port"}:
        raise SchemeValidationError(f"{name} only supports host and port (HTTP, no authentication)")
    host = _text(value["host"], name + ".host")
    if not host or any(c in host for c in "/@?#\\") or any(c.isspace() for c in host):
        raise SchemeValidationError(f"{name}.host is invalid")
    port = _integer(value["port"], name + ".port", 1, 65535)
    authority = f"[{host}]" if ":" in host and not host.startswith("[") else host
    url = f"http://{authority}:{port}"
    try:
        if not urlsplit(url).hostname or urlsplit(url).port != port:
            raise ValueError()
    except ValueError as error:
        raise SchemeValidationError(f"{name}.host is invalid") from error
    return url


@dataclass(frozen=True)
class LightweightScheme:
    _json: str
    heist_url: str | None
    retry_count: int
    retry_delay_seconds: float
    connect_timeout_seconds: float
    read_timeout_seconds: float
    follow_redirects: bool
    charset: str
    headers: tuple[tuple[str, str], ...]
    proxy_strategy: str
    proxy_url: str | None
    random_delay_min_seconds: float
    random_delay_max_seconds: float

    @classmethod
    def from_mapping(cls, body: dict[str, Any]) -> "LightweightScheme":
        if not isinstance(body, dict):
            raise SchemeValidationError("Scheme must be a JSON object")
        _reject_complex(body)
        for key in body:
            if key.lower() in {name.lower() for name in _KNOWN_ROOT} and key not in _KNOWN_ROOT:
                raise SchemeValidationError(f"Scheme key casing is invalid: {key}")
            if key.lower() in {name.lower() for name in _ROOT_UNSUPPORTED}:
                raise SchemeValidationError(f"Unsupported lightweight scheme field: {key}")
        try:
            serialized = json.dumps(body, allow_nan=False, ensure_ascii=True)
        except (ValueError, TypeError) as error:
            raise SchemeValidationError("Scheme must contain finite JSON values") from error
        if len(serialized.encode("utf-8")) > 256 * 1024:
            raise SchemeValidationError("Scheme must be at most 256 KiB")
        browser = body.get("HttpBrowser", {})
        if not isinstance(browser, dict):
            raise SchemeValidationError("HttpBrowser must be an object")
        for key in browser:
            if key in _BROWSER_UNSUPPORTED:
                raise SchemeValidationError(f"Unsupported lightweight HTTP setting: {key}")
            known = _BROWSER_SUPPORTED | _BROWSER_UNSUPPORTED
            if key.lower() in {name.lower() for name in known} and key not in known:
                raise SchemeValidationError(f"HttpBrowser key casing is invalid: {key}")
        url = _text(body.get("HeistURL", ""), "HeistURL")
        if url:
            try:
                parsed = urlsplit(url)
                if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError()
                parsed.port
            except ValueError as error:
                raise SchemeValidationError("HeistURL must be an HTTP(S) URL without credentials") from error
        retries = _integer(body.get("RetrysHttpError", 0), "RetrysHttpError", 0, 10)
        retry_delay = _integer(body.get("RetrysDelay", 0), "RetrysDelay", 0, 300000) / 1000
        connect = _integer(browser.get("ConnectTimeout", 20000), "ConnectTimeout", 1, 300000) / 1000
        read = _integer(browser.get("ReadTimeout", 20000), "ReadTimeout", 1, 300000) / 1000
        follow = _boolean(browser.get("FollowRedirects", True), "FollowRedirects")
        charset = _text(browser.get("Charset", "UTF-8"), "Charset")
        try:
            codecs.lookup(charset)
        except LookupError as error:
            raise SchemeValidationError("Charset is not a supported encoding") from error
        groups = browser.get("HeadConfigGroup", [])
        if not isinstance(groups, list) or len(groups) > 1:
            raise SchemeValidationError("HeadConfigGroup supports at most one entry")
        headers: dict[str, str] = {}
        if groups:
            if not isinstance(groups[0], dict):
                raise SchemeValidationError("HeadConfigGroup entry must be an object")
            for name, value in groups[0].items():
                text = _text(value, "HeadConfigGroup." + name)
                if name == "AgentName":
                    continue
                name = "User-Agent" if name == "UserAgent" else name
                if not _HEADER_NAME.fullmatch(name) or name.lower() in {"host", "content-length", "transfer-encoding", "proxy-authorization"}:
                    raise SchemeValidationError(f"Unsupported request header: {name}")
                if any(existing.lower() == name.lower() for existing in headers):
                    raise SchemeValidationError(f"Duplicate request header: {name}")
                try:
                    text.encode("ascii")
                except UnicodeEncodeError as error:
                    raise SchemeValidationError(f"Request header {name} must be ASCII") from error
                headers[name] = text
        strategy = browser.get("ProxyStrategy", "NoProxy")
        if not isinstance(strategy, str) or strategy not in {"NoProxy", "SystemOnly", "ProxyGroup"}:
            raise SchemeValidationError("ProxyStrategy must be NoProxy, SystemOnly or ProxyGroup")
        proxies = browser.get("ProxyGroup", [])
        if not isinstance(proxies, list) or len(proxies) > 1:
            raise SchemeValidationError("ProxyGroup supports at most one HTTP proxy")
        proxy_url = _proxy(proxies[0], "ProxyGroup[0]") if proxies else None
        if "SystemProxy" in browser:
            _proxy(browser["SystemProxy"], "SystemProxy")
        if strategy == "ProxyGroup" and proxy_url is None:
            raise SchemeValidationError("ProxyGroup requires one HTTP proxy")
        random_enabled = _boolean(browser.get("EnableRandomDelay", False), "EnableRandomDelay")
        minimum = _integer(browser.get("RandomDelayMin", 0), "RandomDelayMin", 0, 300000)
        maximum = _integer(browser.get("RandomDelayMax", 0), "RandomDelayMax", 0, 300000)
        if maximum < minimum:
            raise SchemeValidationError("RandomDelayMax must be >= RandomDelayMin")
        return cls(serialized, url or None, retries, retry_delay, connect, read, follow, charset,
                   tuple(headers.items()), strategy, proxy_url if strategy == "ProxyGroup" else None,
                   minimum / 1000 if random_enabled else 0, maximum / 1000 if random_enabled else 0)

    @classmethod
    def from_json(cls, content: str) -> "LightweightScheme":
        import json5
        if not isinstance(content, str):
            raise SchemeValidationError("Scheme content must be text")
        if len(content.encode("utf-8")) > 256 * 1024:
            raise SchemeValidationError("Scheme must be at most 256 KiB")
        try:
            body = json5.loads(content, allow_duplicate_keys=False)
        except ValueError as error:
            raise SchemeValidationError("Scheme content must be valid JSON5 without duplicate keys") from error
        return cls.from_mapping(body)

    def to_dict(self) -> dict[str, Any]:
        return json.loads(self._json)
