from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Status(StrEnum):
    available = "available"
    dead_link = "dead_link"
    archived = "archived"
    on_request = "on_request"
    not_stated = "not_stated"
    restricted = "restricted"
    unresolved = "unresolved"


class IdentifierKind(StrEnum):
    url = "url"
    doi = "doi"
    accession = "accession"
    unknown = "unknown"


class Identifier(BaseModel):
    kind: IdentifierKind
    value: str
    repository: str | None = None
    accession_type: str | None = None


class DataAvailability(BaseModel):
    statement_raw: str | None = None
    statement_source: str | None = None
    source_url: str | None = None
    identifiers: list[Identifier] = Field(default_factory=list)


class Check(BaseModel):
    identifier_value: str
    method: str
    http_status: int | None = None
    final_url: str | None = None
    ok: bool = False
    detail: str | None = None
    signal: str | None = None


class Record(BaseModel):
    doi: str
    title: str | None = None
    year: int | None = None
    journal: str | None = None
    first_author: str | None = None
    publisher: str | None = None
    disciplines: list[str] = Field(default_factory=list)
    resolved_via: str | None = None
    data_availability: DataAvailability = Field(default_factory=DataAvailability)
    checks: list[Check] = Field(default_factory=list)
    status: Status = Status.unresolved
    notes: str | None = None


class Inputs(BaseModel):
    dois: list[str] = Field(default_factory=list)
    bib: str | None = None


class Summary(BaseModel):
    total: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    by_year: dict[int, dict[str, int]] = Field(default_factory=dict)
    availability_rate: float | None = None


class AuditReport(BaseModel):
    schema_version: str = "0.1"
    tool_version: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    inputs: Inputs
    summary: Summary
    records: list[Record]
