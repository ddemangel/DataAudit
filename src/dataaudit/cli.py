from __future__ import annotations

import asyncio
import json
import math
from enum import StrEnum
from io import StringIO
from pathlib import Path

import httpx
import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from . import __version__
from .check import check_archive, check_identifier
from .extract import normalize_doi
from .models import AuditReport, IdentifierKind, Inputs, Record
from .network import USER_AGENT
from .report import build_summary, classify, percent, render_html, render_json
from .resolve import CrossrefPacer, resolve_article

app = typer.Typer(
    add_completion=False,
    help="Auditer la disponibilité des données de recherche.",
    pretty_exceptions_enable=False,
)
console = Console(markup=False, highlight=False)
errors = Console(stderr=True, markup=False, highlight=False)


class Format(StrEnum):
    terminal = "terminal"
    json = "json"
    html = "html"


def _load_dois(dois: list[str] | None, bib: Path | None) -> list[str]:
    values = list(dois or [])
    if bib:
        import bibtexparser
        from bibtexparser.bparser import BibTexParser

        try:
            parser = BibTexParser(ignore_nonstandard_types=False)
            database = bibtexparser.loads(bib.read_text(encoding="utf-8-sig"), parser=parser)
        except (OSError, ValueError, UnicodeError, IndexError, KeyError) as exc:
            raise typer.BadParameter(f"Lecture BibTeX impossible ({type(exc).__name__}).") from exc
        ignored = 0
        for entry in database.entries:
            value = entry.get("doi") or ""
            if not value and entry.get("url", "").lower().startswith(
                ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/")
            ):
                value = entry["url"]
            if value:
                values.append(value)
            else:
                ignored += 1
        if ignored:
            errors.print(f"Entrées BibTeX sans DOI ignorées — {ignored}")
    unique = {}
    for value in values:
        try:
            normalized = normalize_doi(value)
        except ValueError as exc:
            raise typer.BadParameter(f"DOI non valide — {value[:120]!r}") from exc
        unique[normalized] = None
    return list(unique)


async def _audit_one(
    client: httpx.AsyncClient,
    doi: str,
    timeout: float,
    *,
    pacer: CrossrefPacer | None = None,
    link_slots: asyncio.Semaphore | None = None,
    crossref_only: bool = False,
    wayback: bool = False,
) -> Record:
    record = await resolve_article(client, doi, timeout, pacer or CrossrefPacer(), crossref_only)
    if not record.data_availability.statement_raw:
        return record

    async def verify(ident):
        check = await check_identifier(client, ident.value, ident.kind, timeout=timeout)
        if (
            wayback
            and ident.kind == IdentifierKind.url
            and check.signal == "missing"
            and "?" not in ident.value
        ):
            return [check, await check_archive(client, ident.value, timeout)]
        return [check]

    async def guarded(ident):
        if link_slots is None:
            return await verify(ident)
        async with link_slots:
            return await verify(ident)

    identifiers = record.data_availability.identifiers
    for start in range(0, len(identifiers), 3):
        grouped = await asyncio.gather(*(guarded(i) for i in identifiers[start : start + 3]))
        record.checks.extend(check for batch in grouped for check in batch)
    record.status = classify(record)
    return record


async def run_audit(
    targets: list[str], concurrency: int, timeout: float, *, crossref_only: bool, wayback: bool
) -> list[Record]:
    sem = asyncio.Semaphore(concurrency)
    link_slots = asyncio.Semaphore(concurrency)
    pacer = CrossrefPacer()
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=False, limits=limits
    ) as client:

        async def guarded(doi):
            async with sem:
                return await _audit_one(
                    client,
                    doi,
                    timeout,
                    pacer=pacer,
                    link_slots=link_slots,
                    crossref_only=crossref_only,
                    wayback=wayback,
                )

        return await asyncio.gather(*(guarded(doi) for doi in targets))


def _write(path: Path, text: str):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
    except OSError as exc:
        raise typer.BadParameter(f"Écriture impossible — {path} ({exc.strerror})") from exc
    console.print(f"Fichier écrit — {path}")


def _display(report: AuditReport, fmt: Format, out: Path | None):
    if fmt == Format.json:
        _write(out or Path("report.json"), render_json(report))
        return
    if fmt == Format.html:
        _write(out or Path("report.html"), render_html(report))
        return
    n = report.summary.total
    table = Table(title=f"dataaudit — {n} article{'s' if n != 1 else ''}", show_lines=n > 1)
    table.add_column("DOI", overflow="fold", style="cyan")
    table.add_column("Année")
    table.add_column("Statut")
    table.add_column("Contrôles OK", justify="right")
    for record in report.records:
        good = sum(c.ok for c in record.checks)
        table.add_row(
            Text(record.doi),
            str(record.year or "—"),
            record.status.value,
            f"{good}/{len(record.checks)}" if record.checks else "—",
        )
    target = (
        Console(width=110, record=True, file=StringIO(), markup=False, highlight=False)
        if out
        else console
    )
    target.print(table)
    target.print("Taux de disponibilité confirmé — " + percent(report.summary.availability_rate))
    if n == 1:
        row = report.records[0]
        if row.title:
            target.print(Text(row.title))
        if row.data_availability.statement_source:
            target.print("Source — " + row.data_availability.statement_source)
        for check in row.checks:
            http = f"HTTP {check.http_status} · " if check.http_status else ""
            target.print(Text(f"{check.identifier_value} · {http}{check.detail or check.method}"))
        if row.notes:
            target.print(Text(row.notes))
    elif report.summary.by_status.get("unresolved"):
        target.print("Les cas à vérifier figurent en détail dans les formats JSON et HTML.")
    if out:
        _write(out, target.export_text().rstrip())


@app.command()
def audit(
    dois: list[str] | None = typer.Argument(None, help="Un ou plusieurs DOI d’articles."),
    bib: Path | None = typer.Option(
        None,
        "--bib",
        "-b",
        exists=True,
        dir_okay=False,
        readable=True,
        help="Bibliographie BibTeX en UTF-8.",
    ),
    out: Path | None = typer.Option(None, "--out", "-o", dir_okay=False, help="Fichier de sortie."),
    fmt: Format = typer.Option(Format.terminal, "--format", "-f"),
    concurrency: int = typer.Option(8, "--concurrency", "-c", min=1, max=64),
    timeout: float = typer.Option(
        10.0, "--timeout", min=0.1, help="Délai par requête en secondes."
    ),
    crossref_only: bool = typer.Option(False, "--crossref-only", help="Désactive Europe PMC."),
    wayback: bool = typer.Option(False, "--wayback", help="Recherche les URL mortes dans Wayback."),
):
    """Résout les articles, extrait les déclarations et contrôle les ressources."""
    if not math.isfinite(timeout):
        raise typer.BadParameter("Délai non valide.")
    if bib and out and bib.resolve() == out.resolve():
        raise typer.BadParameter("La sortie écraserait la bibliographie.")
    targets = _load_dois(dois, bib)
    if not targets:
        errors.print("Aucun DOI fourni ou trouvé dans le fichier BibTeX.")
        raise typer.Exit(1)
    records = asyncio.run(
        run_audit(targets, concurrency, timeout, crossref_only=crossref_only, wayback=wayback)
    )
    report = AuditReport(
        tool_version=__version__,
        inputs=Inputs(dois=targets, bib=str(bib) if bib else None),
        summary=build_summary(records),
        records=records,
    )
    _display(report, fmt, out)


@app.command()
def render(
    source: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    fmt: Format = typer.Option(Format.html, "--format", "-f"),
    out: Path | None = typer.Option(None, "--out", "-o", dir_okay=False),
):
    """Relit un rapport JSON hors ligne et recalcule les statistiques."""
    try:
        report = AuditReport.model_validate_json(source.read_bytes())
    except (OSError, ValueError) as exc:
        raise typer.BadParameter("Rapport JSON illisible ou non conforme.") from exc
    if report.schema_version != "0.1":
        raise typer.BadParameter("Version du schéma incompatible.")
    destination = out or (Path(f"report.{fmt.value}") if fmt != Format.terminal else None)
    if destination and destination.resolve() == source.resolve():
        raise typer.BadParameter("La sortie écraserait le rapport source.")
    report.summary = build_summary(report.records)
    _display(report, fmt, out)


@app.command()
def schema(out: Path | None = typer.Option(None, "--out", "-o", dir_okay=False)):
    """Exporte le schéma JSON du rapport."""
    text = json.dumps(AuditReport.model_json_schema(), indent=2, ensure_ascii=False)
    if out:
        _write(out, text)
    else:
        typer.echo(text)


@app.command()
def version():
    """Affiche la version installée."""
    typer.echo(f"dataaudit {__version__}")


if __name__ == "__main__":
    app()
