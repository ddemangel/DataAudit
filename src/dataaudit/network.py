"""Requêtes bornées et redirections explicites pour les liens issus des articles."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
from dataclasses import dataclass
from urllib.request import getproxies, proxy_bypass
from xml.etree.ElementTree import ParseError

import httpx

from . import __version__

USER_AGENT = f"dataaudit/{__version__}"
NETWORK_ERRORS = (
    httpx.HTTPError,
    httpx.InvalidURL,
    OSError,
    ValueError,
    TimeoutError,
    RecursionError,
    ParseError,
)
REDIRECTS = {301, 302, 303, 307, 308}


@dataclass
class Reply:
    status: int
    url: str
    headers: httpx.Headers
    body: bytes

    def json(self):
        return json.loads(self.body)


def _public(addr: str) -> bool:
    ip = ipaddress.ip_address(addr)
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def validate_url(url: str) -> httpx.URL:
    parsed = httpx.URL(url)
    host = parsed.host.lower().rstrip(".")
    if (
        parsed.scheme not in {"https", "http"}
        or not host
        or parsed.userinfo
        or parsed.port is not None
        or len(url) > 8192
        or "%" in host
        or "\\" in host
    ):
        raise ValueError("Adresse ou port refusé")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if (
            "." not in host
            or host.endswith(
                (
                    ".localhost",
                    ".local",
                    ".internal",
                    ".lan",
                    ".home",
                    ".test",
                    ".invalid",
                    ".onion",
                )
            )
            or host.split(".")[-1].isdigit()
            or host.startswith("0x")
        ):
            raise ValueError("Adresse locale ou ambiguë") from None
    else:
        if not _public(host):
            raise ValueError("Adresse non publique")
    return parsed


async def validate_host(url: httpx.URL) -> None:
    # Avec un proxy, la résolution finale du nom est déléguée à ce dernier.
    if getproxies().get(url.scheme) or getproxies().get("all"):
        if not proxy_bypass(url.host):
            return
    addresses = await asyncio.get_running_loop().getaddrinfo(
        url.host, url.port or (443 if url.scheme == "https" else 80), type=socket.SOCK_STREAM
    )
    if not addresses or not all(_public(row[4][0]) for row in addresses):
        raise ValueError("Résolution vers une adresse non publique")


async def request(
    client: httpx.AsyncClient,
    url: str,
    timeout: float,
    *,
    method: str = "GET",
    limit: int = 2_000_000,
    probe: bool = False,
    redirects: int = 5,
    headers: dict | None = None,
) -> Reply:
    """Ferme le flux après un échantillon ou refuse un document trop volumineux."""
    async with asyncio.timeout(timeout):
        for step in range(redirects + 1):
            target = validate_url(url)
            await validate_host(target)
            async with client.stream(
                method, target, headers=headers, timeout=timeout, follow_redirects=False
            ) as response:
                status = response.status_code
                if status in REDIRECTS and response.headers.get("location"):
                    if step == redirects:
                        raise ValueError("Trop de redirections")
                    url = str(target.join(response.headers["location"]))
                    continue
                buffer = bytearray()
                if method != "HEAD" and 200 <= status < 300:
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        if len(buffer) + len(chunk) > limit and not probe:
                            raise ValueError("Document trop volumineux")
                        buffer.extend(chunk[: limit - len(buffer)])
                        if probe and len(buffer) >= limit:
                            break
                return Reply(status, str(response.url), response.headers, bytes(buffer))
    raise ValueError("Aucune réponse")


def problem(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return "HTTP " + str(exc.response.status_code)
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "délai dépassé"
    return type(exc).__name__


async def metadata(
    client: httpx.AsyncClient, url: str, timeout: float, limit: int = 4_000_000
) -> Reply:
    result = await request(client, url, timeout, limit=limit)
    if not 200 <= result.status < 300:
        req = httpx.Request("GET", result.url)
        raise httpx.HTTPStatusError(
            f"HTTP {result.status}",
            request=req,
            response=httpx.Response(result.status, request=req),
        )
    return result
