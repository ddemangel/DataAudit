import json
from pathlib import Path
from xml.sax.saxutils import escape

import jsonschema
import pytest

from dataaudit.extract import parse_jats
from dataaudit.models import AuditReport, DataAvailability, Inputs, Record, Status
from dataaudit.report import build_summary, classify, render_html, render_json

HERE = Path(__file__).parent
SYNTHETIC = json.loads((HERE / "fixtures/classification.json").read_text(encoding="utf-8"))
REAL = json.loads((HERE / "fixtures/real_articles.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SYNTHETIC, ids=lambda c: c["name"])
def test_rules(case):
    rec = Record(
        doi=case["doi"],
        checks=case.get("checks", []),
        data_availability=DataAvailability(
            statement_raw=case["statement"], identifiers=case.get("identifiers", [])
        ),
    )
    assert classify(rec).value == case["expected"]


@pytest.mark.parametrize("case", REAL, ids=lambda c: c["pmcid"])
def test_real_excerpt(case):
    # Reconstitue un JATS minimal à partir des extraits et des DOI bibliographiques relevés.
    parts = []
    refs = []
    for i, doi in enumerate(case["cited_dataset_dois"]):
        parts.append(f'<xref rid="R{i}" ref-type="bibr">{i}</xref>')
        refs.append(
            f'<ref id="R{i}"><element-citation publication-type="data">'
            f'<pub-id pub-id-type="doi">{escape(doi)}</pub-id></element-citation></ref>'
        )
    body = ""
    if case["statement_excerpt"]:
        body = (
            f"<notes><title>Data availability</title><p>{escape(case['statement_excerpt'])}"
            f"{''.join(parts)}</p></notes>"
        )
    xml = f"<article><body>{body}</body><back>{''.join(refs)}</back></article>"
    data = parse_jats(xml.encode(), case["doi"], case["source"])
    assert {i.value for i in data.identifiers} == {c["identifier_value"] for c in case["checks"]}
    rec = Record(doi=case["doi"], data_availability=data, checks=case["checks"])
    assert classify(rec).value == case["expected"], case["annotation"]


def test_summary_and_serialization():
    records = [
        Record(doi="10.1234/one", year=2023, status=Status.archived),
        Record(doi="10.1234/two", year=2021, status=Status.available),
        Record(doi="10.1234/three", year=2021, status=Status.restricted),
        Record(doi="10.1234/four", title='<script>alert("bad")</script>'),
    ]
    summary = build_summary(records)
    assert summary.total == 4 and summary.availability_rate == 0.5
    assert list(summary.by_year) == [2021, 2023]
    assert summary.by_year[2021] == {"available": 1, "restricted": 1}
    rep = AuditReport(tool_version="0.1.0", inputs=Inputs(), summary=summary, records=records)
    raw = json.loads(render_json(rep))
    schema = json.loads((HERE.parent / "docs/schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(raw, schema)
    assert raw["schema_version"] == "0.1"
    assert AuditReport.model_validate(raw) == rep
    html = render_html(rep)
    assert "<table>" in html and "50,0 %" in html
    assert "<script>alert" not in html and "&lt;script&gt;" in html
    assert "2021" in html and 'id="state"' in html


def test_empty_summary():
    assert build_summary([]).availability_rate is None


@pytest.mark.parametrize(
    "codes,expected",
    [
        ([404, 410], "dead_link"),
        ([404, 503], "unresolved"),
        ([404, 403], "unresolved"),
        ([404, 401], "restricted"),
        ([429, 404], "unresolved"),
        ([404, None], "unresolved"),
    ],
)
def test_mixed_results(codes, expected):
    ids = [{"kind": "url", "value": f"https://example.org/{i}"} for i in (0, 1)]
    rec = Record(
        doi="10.1234/test",
        data_availability={"statement_raw": "Data", "identifiers": ids},
        checks=[
            {"identifier_value": item["value"], "method": "get", "http_status": code}
            for code, item in zip(codes, ids, strict=True)
            if code is not None
        ],
    )
    assert classify(rec).value == expected
