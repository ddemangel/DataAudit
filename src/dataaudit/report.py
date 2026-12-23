from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC
from importlib.resources import files
from urllib.parse import quote

from jinja2 import Environment, StrictUndefined

from .extract import is_on_request, is_restricted
from .models import AuditReport, Record, Status, Summary

AVAILABLE_LIKE = {Status.available, Status.archived}
LABELS = {
    "available": "Disponibles",
    "archived": "Archivées",
    "restricted": "Accès restreint",
    "on_request": "Sur demande",
    "dead_link": "Liens morts",
    "not_stated": "Sans déclaration repérée",
    "unresolved": "À vérifier",
}


def classify(record: Record) -> Status:
    raw = record.data_availability.statement_raw
    if not raw or not raw.strip():
        return Status.not_stated
    live = [c for c in record.checks if c.method != "wayback"]
    if any(c.ok and (c.http_status is None or 200 <= c.http_status < 300) for c in live):
        return Status.available
    if any(c.ok and c.method == "wayback" and c.signal == "archive" for c in record.checks):
        return Status.archived
    if is_restricted(raw) or any(
        c.signal == "restricted" or (c.method != "api" and c.http_status in (401, 451))
        for c in live
    ):
        return Status.restricted
    if is_on_request(raw):
        return Status.on_request
    targets = {i.value for i in record.data_availability.identifiers}
    if (
        targets
        and targets == {c.identifier_value for c in live}
        and all(c.method == "get" and c.http_status in (404, 410) for c in live)
    ):
        return Status.dead_link
    return Status.unresolved


def build_summary(records: list[Record]) -> Summary:
    counts = Counter(r.status.value for r in records)
    by_year = defaultdict(Counter)
    for record in records:
        if record.year is not None:
            by_year[record.year][record.status.value] += 1
    total = len(records)
    return Summary(
        total=total,
        by_status=dict(counts),
        by_year=dict(sorted(by_year.items())),
        availability_rate=(sum(counts[s.value] for s in AVAILABLE_LIKE) / total if total else None),
    )


def render_json(report: AuditReport) -> str:
    return report.model_dump_json(indent=2)


def percent(value: float | None) -> str:
    return "—" if value is None else f"{100 * value:.1f}".replace(".", ",") + " %"


def render_html(report: AuditReport) -> str:
    env = Environment(
        autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True
    )
    env.filters["doiurl"] = lambda value: "https://doi.org/" + quote(value, safe="/")
    template = env.from_string(files("dataaudit").joinpath("report.html.j2").read_text("utf-8"))
    summary = report.summary
    annual = []
    for year, counts in sorted(summary.by_year.items()):
        n = sum(counts.values())
        n_ok = sum(counts.get(s.value, 0) for s in AVAILABLE_LIKE)
        if n:
            annual.append((year, n_ok, n, round(100 * n_ok / n, 2)))
    return template.render(
        report=report,
        summary=summary,
        labels=LABELS,
        years=annual,
        rate=percent(summary.availability_rate),
        generated=report.generated_at.astimezone(UTC).strftime("%d/%m/%Y · %H:%M UTC"),
        confirmed=sum(summary.by_status.get(s.value, 0) for s in AVAILABLE_LIKE),
        stated=sum(bool(r.data_availability.statement_raw) for r in report.records),
        controls=sum(len(r.checks) for r in report.records),
    )
