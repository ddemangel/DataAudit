from __future__ import annotations

import asyncio
import os
from urllib.parse import quote, urlencode

import httpx

from .extract import normalize_doi, parse_crossref_assertions, parse_jats, plain
from .models import Record, Status
from .network import NETWORK_ERRORS, metadata, problem

CROSSREF = "https://api.crossref.org/works/{doi}"
EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"


class CrossrefPacer:
    """Un appel en vol par lot, avec un intervalle minimal entre les départs."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.next_start = 0.0

    async def resolve(self, client, doi, timeout):
        async with self.lock:
            clock = asyncio.get_running_loop().time
            await asyncio.sleep(max(0, self.next_start - clock()))
            self.next_start = clock() + 0.25
            return await resolve_crossref(client, doi, timeout)


def _first(value):
    if isinstance(value, list):
        value = next(iter(value), None)
    return plain(value) if isinstance(value, str) else None


def _year(msg):
    for field in ("published-print", "published-online", "issued", "published"):
        date = msg.get(field)
        if isinstance(date, dict):
            parts = date.get("date-parts")
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                if str(parts[0][0]).isdigit():
                    return int(parts[0][0])
    return None


async def resolve_crossref(client: httpx.AsyncClient, doi: str, timeout: float = 10.0) -> Record:
    doi = normalize_doi(doi)
    url = CROSSREF.format(doi=quote(doi, safe="/"))
    contact = os.getenv("DATAAUDIT_MAILTO", "").strip()
    query = "?" + urlencode({"mailto": contact}) if contact else ""
    payload = (await metadata(client, url + query, timeout)).json()
    msg = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(msg, dict) or not msg or str(msg.get("DOI", doi)).lower() != doi:
        raise ValueError("Réponse Crossref non conforme")
    authors = msg.get("author") or []
    author = authors[0] if isinstance(authors, list) and authors else {}
    first = None
    if isinstance(author, dict):
        first = " ".join(str(author[k]) for k in ("given", "family") if author.get(k))
        first = first or author.get("name") or None
    data = parse_crossref_assertions(msg)
    if data.statement_raw:
        data.source_url = url
        data.identifiers = [i for i in data.identifiers if i.value.lower() != doi]
    return Record(
        doi=doi,
        title=_first(msg.get("title")),
        year=_year(msg),
        journal=_first(msg.get("container-title")),
        first_author=first,
        publisher=msg.get("publisher"),
        disciplines=msg.get("subject") or [],
        resolved_via="crossref",
        data_availability=data,
    )


async def _europe_document(client, url, timeout, limit=4_000_000):
    """Une seconde tentative sur échec transitoire, jamais sur une absence ou un quota."""
    try:
        return await metadata(client, url, timeout, limit)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code not in (408, 500, 502, 503, 504):
            raise
    except (TimeoutError, httpx.TransportError):
        pass
    await asyncio.sleep(0.5)
    return await metadata(client, url, timeout, limit)


async def europepmc(client: httpx.AsyncClient, record: Record, timeout: float) -> None:
    params = urlencode({"query": f'DOI:"{record.doi}"', "format": "json"})
    payload = (await _europe_document(client, f"{EUROPEPMC}/search?{params}", timeout)).json()
    if not isinstance(payload, dict) or not isinstance(payload.get("resultList"), dict):
        raise ValueError("Recherche Europe PMC non conforme")
    rows = payload["resultList"].get("result", [])
    if not isinstance(rows, list) or (not rows and payload.get("hitCount") not in (0, "0")):
        raise ValueError("Résultat incomplet")
    candidates = [
        r for r in rows if isinstance(r, dict) and str(r.get("doi", "")).lower() == record.doi
    ]
    if not candidates:
        if rows:
            raise ValueError("Réponse sans DOI correspondant")
        record.notes = "Aucun texte Europe PMC associé à ce DOI."
        return
    row = next((r for r in candidates if r.get("pmcid")), candidates[0])
    if not record.resolved_via:
        record.resolved_via = "europepmc"
        record.title = _first(row.get("title"))
        record.journal = _first(row.get("journalTitle"))
        record.first_author = str(row.get("authorString") or "").split(",")[0] or None
        if str(row.get("pubYear", "")).isdigit():
            record.year = int(row["pubYear"])
    pmcid = str(row.get("pmcid") or "")
    if not pmcid or row.get("isOpenAccess") == "N":
        record.notes = "Texte intégral ouvert indisponible dans Europe PMC."
        return
    if not (pmcid.startswith("PMC") and pmcid[3:].isdigit()):
        raise ValueError("PMCID non valide")
    url = f"{EUROPEPMC}/{pmcid}/fullTextXML"
    xml = (await _europe_document(client, url, timeout, limit=12_000_000)).body
    record.data_availability = parse_jats(xml, record.doi, url)
    if not record.data_availability.statement_raw:
        record.notes = "Aucune déclaration reconnue dans le texte consulté."


async def resolve_article(
    client: httpx.AsyncClient, doi: str, timeout: float, pacer: CrossrefPacer, crossref_only: bool
) -> Record:
    try:
        record = await pacer.resolve(client, doi, timeout)
    except NETWORK_ERRORS as exc:
        record = Record(doi=doi, notes=f"Crossref — {problem(exc)}")
    if crossref_only or record.data_availability.statement_raw:
        if record.resolved_via and not record.data_availability.statement_raw:
            record.status = Status.not_stated
        return record
    prior = record.notes
    try:
        await europepmc(client, record, timeout)
    except NETWORK_ERRORS as exc:
        record.notes = f"Europe PMC — {problem(exc)}"
        record.notes = " | ".join(x for x in (prior, record.notes) if x)
        return record
    if record.resolved_via and not record.data_availability.statement_raw:
        record.status = Status.not_stated
    if prior and record.notes != prior:
        record.notes = " | ".join(x for x in (prior, record.notes) if x)
    return record
