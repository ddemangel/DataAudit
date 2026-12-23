"""Vérification technique des ressources sans téléchargement intégral du jeu."""

from __future__ import annotations

from urllib.parse import quote, urlencode, urlsplit

import httpx

from .extract import accession_for, normalize_doi
from .models import Check, IdentifierKind
from .network import NETWORK_ERRORS, problem, request
from .network import USER_AGENT as USER_AGENT
from .repositories import Endpoint, endpoint, interpret

DESCRIPTIONS = {
    "repository": "L’API du dépôt répertorie des fichiers publics.",
    "file": "Début d’un fichier reçu. Intégrité et exhaustivité non vérifiées.",
    "restricted": "Accès restreint ou authentification requise.",
    "metadata": "Notice ou réponse du dépôt sans fichier public confirmé.",
    "landing_page": "Page accessible, aucun fichier confirmé.",
    "missing": "Ressource introuvable après vérification par GET.",
    "error": "Vérification non concluante.",
    "archive": "Début d’un fichier reçu depuis une capture archivée.",
}


def _is_file(reply) -> bool:
    ctype = reply.headers.get("content-type", "").split(";")[0].strip().lower()
    disposition = reply.headers.get("content-disposition", "").lower()
    body = reply.body.lstrip()[:512].lower()
    if not body or b"html" in ctype.encode() or b"<html" in body or b"<!doctype html" in body:
        return False
    if ctype in {"application/problem+json", "application/xml", "text/xml"}:
        return False
    if disposition.startswith("attachment") or ctype in {
        "text/csv",
        "text/tab-separated-values",
        "application/zip",
        "application/gzip",
        "application/x-gzip",
        "application/x-tar",
        "application/x-netcdf",
        "application/x-hdf5",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.apache.parquet",
    }:
        return True
    suffix = urlsplit(reply.url).path.lower().rsplit(".", 1)[-1]
    return ctype == "application/octet-stream" and suffix in {
        "zip",
        "gz",
        "tar",
        "csv",
        "tsv",
        "xlsx",
        "parquet",
        "h5",
        "nc",
        "sav",
        "rds",
        "npy",
    }


async def _api(client, api: Endpoint, value: str, timeout: float) -> Check:
    reply = await request(client, api.url, timeout, limit=4_000_000)
    signal = "error"
    if reply.status == 200:
        try:
            signal = interpret(api, reply)
        except (ValueError, RecursionError):
            signal = "error"
    return Check(
        identifier_value=value,
        method="api",
        http_status=reply.status,
        final_url=reply.url,
        signal=signal,
        ok=signal == "repository",
        detail=f"{api.name} — {DESCRIPTIONS[signal]}",
    )


async def _probe(client, value: str, url: str, timeout: float, archive: bool = False) -> Check:
    method = "wayback" if archive else "get"
    # HEAD seul ne suffit pas. Le GET limité sert aussi si HEAD est refusé.
    if not archive:
        try:
            head = await request(client, url, timeout, method="HEAD")
            if head.status == 429:
                return Check(
                    identifier_value=value,
                    method="head",
                    http_status=429,
                    final_url=head.url,
                    signal="error",
                    detail="Quota HTTP 429.",
                )
            if 200 <= head.status < 300:
                url = head.url
        except NETWORK_ERRORS:
            pass
    reply = await request(
        client,
        url,
        timeout,
        limit=8192,
        probe=True,
        headers={"Range": "bytes=0-8191", "Accept-Encoding": "identity"},
        redirects=0 if archive else 5,
    )
    if reply.status == 416:
        reply = await request(
            client, url, timeout, limit=8192, probe=True, redirects=0 if archive else 5
        )
    if reply.status in (200, 206):
        signal = ("archive" if archive else "file") if _is_file(reply) else "landing_page"
    elif reply.status in (404, 410):
        signal = "missing"
    elif reply.status in (401, 451):
        signal = "restricted"
    else:
        signal = "error"
    return Check(
        identifier_value=value,
        method=method,
        http_status=reply.status,
        final_url=reply.url,
        ok=signal in {"file", "archive"},
        signal=signal,
        detail=DESCRIPTIONS[signal],
    )


async def check_identifier(
    client: httpx.AsyncClient, value: str, kind: IdentifierKind | None = None, timeout: float = 10.0
) -> Check:
    """Les erreurs temporaires, pages d’accueil et quotas ne prouvent pas la disparition."""
    method = "api"
    try:
        api = endpoint(value)
        if api:
            return await _api(client, api, value, timeout)
        if kind == IdentifierKind.accession or accession_for(value.upper()):
            return Check(
                identifier_value=value,
                method=method,
                signal="metadata",
                detail="Accession non prise en charge.",
            )
        method = "get"
        url = value
        if kind == IdentifierKind.doi or not value.lower().startswith(("http://", "https://")):
            normalize_doi(value)
            url = "https://doi.org/" + quote(value, safe="/")
        return await _probe(client, value, url, timeout)
    except NETWORK_ERRORS as exc:
        return Check(identifier_value=value, method=method, signal="error", detail=problem(exc))


async def check_archive(client: httpx.AsyncClient, value: str, timeout: float) -> Check:
    """Une capture répertoriée est insuffisante. On vérifie le contenu de la capture."""
    try:
        url = "https://archive.org/wayback/available?" + urlencode({"url": value})
        response = await request(client, url, timeout, limit=128_000)
        if response.status == 200:
            obj = response.json()
            snaps = obj.get("archived_snapshots") if isinstance(obj, dict) else None
            closest = snaps.get("closest") if isinstance(snaps, dict) else None
            if isinstance(closest, dict) and closest.get("available"):
                stamp = str(closest.get("timestamp", ""))
                if stamp.isdigit() and len(stamp) == 14 and str(closest.get("status")) == "200":
                    snapshot = f"https://web.archive.org/web/{stamp}id_/{value}"
                    return await _probe(client, value, snapshot, timeout, archive=True)
        return Check(
            identifier_value=value,
            method="wayback",
            http_status=response.status,
            signal="metadata",
            detail="Aucune capture exploitable confirmée.",
        )
    except NETWORK_ERRORS as exc:
        return Check(identifier_value=value, method="wayback", signal="error", detail=problem(exc))
