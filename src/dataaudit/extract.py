"""Normalisation, extraction des identifiants et lecture des déclarations JATS."""

from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from defusedxml import ElementTree as ET

from .models import DataAvailability, Identifier, IdentifierKind

DOI_HOSTS = {"doi.org", "dx.doi.org", "www.doi.org"}
ACCESSIONS = {
    "GSE": "GEO",
    "GSM": "GEO",
    "GDS": "GEO",
    "PRJNA": "BioProject",
    "PRJEB": "BioProject",
    "PRJDB": "BioProject",
    "E-MTAB-": "BioStudies",
    "E-GEOD-": "BioStudies",
    "PXD": "PRIDE",
    **{p + k: "SRA/ENA" for p in ("SR", "ER", "DR") for k in ("A", "R", "S", "X", "P")},
}
HEADINGS = {
    "dataavailability",
    "dataavailabilitystatement",
    "availabilityofdataandmaterials",
    "availabilityofdata",
    "availabilityofsupportingdata",
    "dataaccessibility",
    "dataaccess",
    "dataaccessstatement",
    "datasharing",
    "datasharingstatement",
    "dataandcodeavailability",
    "codeanddataavailability",
    "dataandmaterialsavailability",
    "availabilityofdataandmaterial",
    "disponibilitedesdonnees",
    "disponibilitédesdonnées",
}


def compact(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def clean_text(text: str) -> str:
    return " ".join(text.replace("\u200b", "").split())


def normalize_doi(value: str) -> str:
    """Normalise les entrées utilisateur sans supprimer la ponctuation interne du DOI."""
    value = value.strip().strip("{}").strip()
    if value.lower().startswith("doi:"):
        value = value[4:].strip()
    if value.lower().startswith(("https://", "http://")):
        url = urlsplit(value)
        if url.hostname not in DOI_HOSTS:
            raise ValueError("URL hors doi.org")
        value = unquote(url.path.lstrip("/"))
    elif value.lower().startswith(("doi.org/", "dx.doi.org/")):
        value = unquote(value.split("/", 1)[1])
    prefix, _, suffix = value.partition("/")
    registrant = prefix[3:]
    if not (
        prefix.startswith("10.")
        and 4 <= len(registrant) <= 9
        and registrant.isascii()
        and registrant.isdecimal()
        and suffix
        and len(value) <= 2048
        and not any(c.isspace() or not c.isprintable() or c in '<>"\\' for c in value)
        and not any(s in {".", ".."} for s in suffix.split("/"))
    ):
        raise ValueError("DOI non valide")
    return value.lower()


def is_on_request(statement: str | None) -> bool:
    s = clean_text((statement or "").casefold().replace("(", "").replace(")", ""))
    if any(
        negative in s
        for negative in (
            "not available upon",
            "not available on request",
            "not made available upon",
            "cannot be obtained",
            "not provided on request",
            "no data are available",
        )
    ):
        return False
    words = " " + "".join(c if c.isalnum() else " " for c in s) + " "
    words = " " + clean_text(words) + " "
    return any(
        f" {phrase} " in words
        for phrase in (
            "upon reasonable request",
            "upon request",
            "on reasonable request",
            "on request",
            "upon a reasonable request",
            "by reasonable request",
            "sur demande",
            "may be requested from",
            "can be requested from",
            "available by request",
        )
    )


def is_restricted(statement: str | None) -> bool:
    s = clean_text((statement or "").casefold()).replace("unrestricted access", "")
    return any(
        phrase in s
        for phrase in (
            "not publicly available",
            "not openly available",
            "restricted access",
            "access is restricted",
            "access to the data is restricted",
            "controlled access",
            "controlled-access",
            "under embargo",
            "subject to approval",
            "cannot be shared",
            "cannot make the data generally available",
            "cannot be made publicly available",
            "cannot be made public",
            "not publically available",
            "not available to the public",
            "accès restreint",
            "sous embargo",
            "ne sont pas accessibles au public",
        )
    )


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in {"a", "ext-link", "jats:ext-link"}:
            for name, value in attrs:
                if name in {"href", "xlink:href"} and value:
                    self.links.append(value)
        if tag in {"br", "p", "div", "jats:p"}:
            self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def plain(text: str) -> str:
    parser = _Text()
    parser.feed(text)
    parser.close()
    body = clean_text("".join(parser.parts))
    return clean_text(" ".join([body, *(v for v in parser.links if v not in body)]))


def trim_token(token: str) -> str:
    token = token.lstrip("([{<‘“").rstrip(".,;:!?…’”>")
    for left, right in (("(", ")"), ("[", "]"), ("{", "}")):
        extra = token.count(right) - token.count(left)
        while extra > 0 and token.endswith(right):
            token = token[:-1].rstrip(".,;:")
            extra -= 1
    return token


def accession_for(value: str) -> tuple[str, str] | None:
    for prefix, repository in ACCESSIONS.items():
        if value.startswith(prefix):
            digits = value[len(prefix) :]
            if digits.isascii() and digits.isdigit() and 3 <= len(digits) <= 14:
                return prefix.rstrip("-"), repository
    return None


def repository_for(value: str) -> str | None:
    value = value.lower()
    if value.startswith("10.5281/zenodo."):
        return "Zenodo"
    if value.startswith("10.6084/m9.figshare."):
        return "Figshare"
    if value.startswith("10.5061/dryad."):
        return "Dryad"
    if value.startswith(("https://", "http://")):
        host = urlsplit(value).hostname or ""
        for domain, repo in (
            ("zenodo.org", "Zenodo"),
            ("figshare.com", "Figshare"),
            ("datadryad.org", "Dryad"),
            ("plutof.ut.ee", "PlutoF"),
        ):
            if host == domain or host.endswith("." + domain):
                return repo
    return None


def extract_identifiers(statement: str) -> list[Identifier]:
    """Déduplique DOI nus et liens DOI, en conservant la casse des chemins URL."""
    groups = {k: {} for k in (IdentifierKind.doi, IdentifierKind.url, IdentifierKind.accession)}
    text = unescape(statement).replace("\u200b", "")
    for delimiter in ('"', "'", "<", ">", "«", "»", "“", "”", "|"):
        text = text.replace(delimiter, " ")
    for separator in [",", ";", "(", "[", ":"]:
        for marker in ["http://", "https://", "10."]:
            text = text.replace(separator + marker, separator + " " + marker)
    for token in text.split():
        token = trim_token(token)
        low = token.lower()
        try:
            if low.startswith(("http://", "https://")):
                url = urlsplit(token)
                if not url.hostname or url.username is not None:
                    continue
                if url.hostname not in DOI_HOSTS:
                    if url.hostname in {"creativecommons.org", "www.creativecommons.org"}:
                        continue
                    key = (url.scheme, url.netloc.lower(), url.path, url.query)
                    value = token.split("#", 1)[0]
                    groups[IdentifierKind.url].setdefault(
                        key,
                        Identifier(
                            kind=IdentifierKind.url, value=value, repository=repository_for(value)
                        ),
                    )
                    continue
                token = unquote(url.path.lstrip("/"))
            if token.lower().startswith(("10.", "doi:", "doi.org/", "dx.doi.org/")):
                key = normalize_doi(token)
                value = token if token.startswith("10.") else key
                groups[IdentifierKind.doi].setdefault(
                    key,
                    Identifier(
                        kind=IdentifierKind.doi, value=value, repository=repository_for(key)
                    ),
                )
                continue
        except ValueError:
            continue
        for part in token.translate(str.maketrans({ch: "," for ch in ";:[]()"})).split(","):
            value = trim_token(part).upper()
            match = accession_for(value)
            if match:
                prefix, repo = match
                groups[IdentifierKind.accession][value] = Identifier(
                    kind=IdentifierKind.accession,
                    value=value,
                    repository=repo,
                    accession_type=prefix,
                )
    return [item for group in groups.values() for item in group.values()]


def _statement(parts, source, doi="", source_url=None, linked=()) -> DataAvailability:
    raw = "\n".join(dict.fromkeys(t for t in parts if t))
    if not raw:
        return DataAvailability()
    ids = extract_identifiers(" ".join([raw, *linked]))
    return DataAvailability(
        statement_raw=raw,
        statement_source=source,
        source_url=source_url,
        identifiers=[i for i in ids if i.value.casefold() != doi.casefold()],
    )


def parse_crossref_assertions(msg: dict) -> DataAvailability:
    parts = []
    assertions = msg.get("assertion") or []
    if not isinstance(assertions, list):
        raise ValueError("Assertions Crossref non conformes")
    for a in assertions:
        if not isinstance(a, dict) or not isinstance(a.get("value"), str):
            continue
        group = a.get("group") or {}
        names = [a.get("name"), a.get("label")]
        if isinstance(group, dict):
            names += [group.get("label"), group.get("name")]
        if any(compact(str(n)) in HEADINGS for n in names):
            parts.append(plain(a["value"]))
    return _statement(parts, "crossref_assertion", str(msg.get("DOI", "")))


def _code_only(text: str) -> bool:
    return (
        clean_text(text)
        .casefold()
        .startswith(
            (
                "code ",
                "the code ",
                "source code ",
                "scripts ",
                "the scripts ",
                "the matlab scripts ",
                "the analysis code ",
                "analysis scripts ",
                "the software ",
                "r code ",
            )
        )
    )


def parse_jats(xml: bytes, doi: str, url: str) -> DataAvailability:
    """Lit les sections de données et suit uniquement leurs renvois bibliographiques."""
    root = ET.fromstring(xml)
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    for citation in root.iter("xref"):
        if citation.get("ref-type") == "bibr" and citation.text:
            citation.text = " [" + citation.text.strip(" []") + "]"
    if root.tag != "article":
        raise ValueError("article JATS absent")
    article_doi = root.findtext("./front/article-meta/article-id[@pub-id-type='doi']")
    if article_doi and article_doi.strip().lower() != doi.lower():
        raise ValueError("DOI du texte intégral différent")
    references = {node.get("id"): node for node in root.iter("ref") if node.get("id")}
    sections = []
    records = []
    for node in root.iter():
        if node.tag not in {"sec", "fn", "notes", "custom-meta", "boxed-text"}:
            continue
        title = compact(node.findtext("title") or node.findtext("meta-name") or "")
        kind = compact(node.get("sec-type") or node.get("notes-type") or node.get("fn-type") or "")
        if title == "datarecords":
            records.append(node)
        elif title in HEADINGS or (not title and kind in HEADINGS):
            sections.append(node)
    parts, linked = [], []
    if (
        records
        and sections
        and all(_code_only(" ".join(p.text or "" for p in n.iter("p"))) for n in sections)
    ):
        sections = []
    for section in sections or records:
        paragraphs = list(section.iter("p")) or list(section.iter("meta-value")) or [section]
        for p in paragraphs:
            content = clean_text("".join(p.itertext()))
            if _code_only(content):
                continue
            parts.append(content)
            for element in p.iter():
                href = element.get("{http://www.w3.org/1999/xlink}href") or element.get("href")
                if href and href.startswith(("http://", "https://")):
                    linked.append(href)
                if element.tag != "xref":
                    continue
                for rid in element.get("rid", "").split():
                    ref = references.get(rid)
                    if ref is None:
                        continue
                    for cit in ref.iter():
                        if cit.get("publication-type") in {"data", "dataset"}:
                            linked.extend(
                                x.text
                                for x in cit.iter("pub-id")
                                if x.get("pub-id-type") == "doi" and x.text
                            )
                            linked.extend(
                                x.get("{http://www.w3.org/1999/xlink}href", "")
                                for x in cit.iter("ext-link")
                            )
    return _statement(parts, "europepmc_fulltext", doi, url, linked)
