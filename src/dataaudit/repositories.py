"""Associe un identifiant à une API, puis exige un indice de fichiers publics."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, unquote, urlencode, urlsplit

from .extract import accession_for, repository_for


@dataclass(frozen=True)
class Endpoint:
    name: str
    key: str
    url: str


def endpoint(value: str) -> Endpoint | None:
    key = value.upper()
    accession = accession_for(key)
    if accession:
        _, name = accession
        if name == "GEO":
            url = f"https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={key}&targ=self&form=text&view=brief"
        elif name == "PRIDE":
            url = f"https://www.ebi.ac.uk/pride/ws/archive/v2/projects/{key}/files?pageSize=1"
        elif name == "BioStudies":
            url = f"https://www.ebi.ac.uk/biostudies/api/v1/studies/{key}"
        else:
            params = urlencode(
                dict(
                    accession=key,
                    result="read_run",
                    fields="run_accession,fastq_ftp,submitted_ftp,sra_ftp",
                    format="json",
                    limit=1,
                ),
                safe=",",
            )
            url = "https://www.ebi.ac.uk/ena/portal/api/filereport?" + params
        return Endpoint(name, key, url)
    name = repository_for(value)
    key = value.lower()
    if key.startswith(("https://", "http://")):
        path = unquote(urlsplit(key).path).strip("/")
        parts = path.split("/")
        if name == "Zenodo" and len(parts) == 2 and parts[0] in ("records", "record"):
            key = "10.5281/zenodo." + parts[-1]
        elif name == "Figshare" and parts[0] == "articles":
            numbers = [x for x in parts if x.isdecimal()]
            if len(numbers) not in {1, 2}:
                return None
            key = "10.6084/m9.figshare." + ".v".join(numbers)
        elif name == "Dryad" and "doi:10.5061/dryad." in path:
            key = path.split("doi:", 1)[-1]
        else:
            return None
    if name == "Zenodo":
        recid = key.removeprefix("10.5281/zenodo.")
        if recid.isdigit():
            return Endpoint(name, recid, f"https://zenodo.org/api/records/{recid}")
    if name == "Figshare":
        recid, _, version = key.removeprefix("10.6084/m9.figshare.").partition(".v")
        if recid.isdigit() and (not version or version.isdigit()):
            url = "https://api.figshare.com/v2/articles/" + recid
            return Endpoint(name, recid, url + (f"/versions/{version}" if version else ""))
    if name == "Dryad" and key.startswith("10.5061/dryad."):
        url = "https://datadryad.org/api/v2/datasets/" + quote("doi:" + key, safe="")
        return Endpoint(name, key, url)
    return None


def _has_study_files(obj) -> bool:
    if isinstance(obj, dict):
        if obj.get("path") and obj.get("type") == "file":
            return True
        return any(_has_study_files(obj.get(k)) for k in ("files", "subsections"))
    if isinstance(obj, list):
        return any(_has_study_files(item) for item in obj)
    return False


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def interpret(api: Endpoint, reply) -> str:
    """Retourne repository, restricted ou metadata. Une notice seule reste insuffisante."""
    name, key = api.name, api.key
    if name == "GEO":
        lines = reply.body.decode("utf-8", "replace").splitlines()
        exact = any(line.startswith("^") and line.endswith("= " + key) for line in lines)
        public = any("_status = Public" in line for line in lines)
        files = any("_supplementary_file = " in line and "://" in line for line in lines)
        return "repository" if exact and public and files else "metadata"
    data = reply.json()
    obj = _dict(data)
    if name == "Zenodo" and key in (
        str(obj.get("id")),
        str(obj.get("conceptrecid")),
        str(_dict(obj.get("parent")).get("id")),
    ):
        access = _dict(obj.get("access")).get("files") or _dict(obj.get("metadata")).get(
            "access_right"
        )
        if access in ("restricted", "closed", "embargoed"):
            return "restricted"
        files = obj.get("files")
        entries = _dict(files).get("entries")
        has_files = any(f.get("key") or f.get("links") for f in _rows(files)) or bool(entries)
        if has_files and access in ("public", "open"):
            return "repository"
    if name == "Figshare" and str(obj.get("id")) == key:
        if obj.get("is_embargoed") or obj.get("is_public") is False:
            return "restricted"
        if obj.get("is_public") and any(f.get("downloadUrl") for f in _rows(obj.get("files"))):
            return "repository"
    if name == "Dryad" and str(obj.get("identifier")).lower() == "doi:" + key:
        visibility = str(obj.get("visibility", "")).lower()
        status = str(obj.get("curationStatus", "")).lower()
        if visibility in ("restricted", "private", "embargoed") or status == "embargoed":
            return "restricted"
        link = _dict(_dict(obj.get("_links")).get("stash:download")).get("href")
        size = str(obj.get("storageSize", ""))
        if (
            visibility == "public"
            and status == "published"
            and link
            and size.isdigit()
            and int(size)
        ):
            return "repository"
    if name == "PRIDE" and any(
        isinstance(row.get("projectAccessions"), list)
        and key in row["projectAccessions"]
        and row.get("publicFileLocations")
        for row in _rows(data)
    ):
        return "repository"
    if name in ("BioProject", "SRA/ENA"):
        for row in _rows(data):
            if key[:3] in ("SRR", "ERR", "DRR") and row.get("run_accession") != key:
                continue
            if row.get("run_accession") and any(
                row.get(k) for k in ("fastq_ftp", "submitted_ftp", "sra_ftp")
            ):
                return "repository"
    if name == "BioStudies" and obj.get("accno") == key and _has_study_files(obj.get("section")):
        return "repository"
    return "metadata"
