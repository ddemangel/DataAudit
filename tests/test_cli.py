import json
from importlib.metadata import version
from pathlib import Path

import httpx
import jsonschema
import pytest
from typer.testing import CliRunner

from dataaudit import cli
from dataaudit.cli import app
from dataaudit.models import Record

runner = CliRunner()
DOI = "10.1038/s41597-021-00981-0"


def test_version_and_schema(tmp_path):
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == f"dataaudit {version('dataaudit-cli')}"
    path = tmp_path / "sub" / "schema.json"
    assert runner.invoke(app, ["schema", "-o", str(path)]).exit_code == 0
    schema = json.loads(path.read_bytes())
    assert json.loads(runner.invoke(app, ["schema"]).stdout) == schema
    assert schema["properties"]["schema_version"]["default"] == "0.1"
    assert schema["$defs"]["Status"]["enum"] == [
        "available",
        "dead_link",
        "archived",
        "on_request",
        "not_stated",
        "restricted",
        "unresolved",
    ]


def test_bibtex_case_and_order(tmp_path):
    bib = tmp_path / "library.bib"
    bib.write_text(
        """@article{x, DOI={https://doi.org/10.1111/A}}
    @article{y, url={https://doi.org/10.1111/B}}
    @misc{z, title={Article without DOI}}""",
        encoding="utf-8-sig",
    )
    assert cli._load_dois(["doi:10.1111/a", "10.1234/ONE"], bib) == [
        "10.1111/a",
        "10.1234/one",
        "10.1111/b",
    ]


def test_action_arguments(tmp_path, monkeypatch):
    bib = tmp_path / "Research papers.bib"
    bib.write_text("@article{a, doi={10.1234/test}}", encoding="utf-8")
    report = tmp_path / "Report with spaces.json"

    async def audit(targets, concurrency, timeout, **kwargs):
        assert targets == [DOI, "10.1234/test"]
        assert timeout == 15
        return [Record(doi=doi) for doi in targets]

    monkeypatch.setattr(cli, "run_audit", audit)
    args = ["audit", "--format=json", "--timeout=15", f"--bib={bib}", f"--out={report}"]
    result = runner.invoke(app, [*args, "--", DOI])
    assert result.exit_code == 0, result.exception
    result_data = json.loads(report.read_bytes())
    assert result_data["inputs"]["dois"] == [DOI, "10.1234/test"]
    assert result_data["summary"]["total"] == 2
    assert runner.invoke(app, [*args, "--", "--wayback"]).exit_code == 2


def test_full_cli_and_offline_render(tmp_path, monkeypatch):
    client_cls = httpx.AsyncClient
    calls = []

    def handler(req):
        calls.append(str(req.url))
        assert req.url.host == "api.crossref.org"
        assert req.extensions["timeout"]["read"] == 2
        return httpx.Response(
            200,
            json={
                "message": {
                    "DOI": DOI,
                    "title": ["Data & references"],
                    "assertion": [{"name": "data_availability", "value": "Data on request."}],
                }
            },
        )

    def fake_client(**kwargs):
        return client_cls(transport=httpx.MockTransport(handler), trust_env=False, **kwargs)

    monkeypatch.setattr(cli.httpx, "AsyncClient", fake_client)
    monkeypatch.delenv("DATAAUDIT_MAILTO", raising=False)
    bib = Path(__file__).parents[1] / "refs.bib"
    result = tmp_path / "out.json"
    html = tmp_path / "nested" / "output.html"
    common = ["audit", "--bib", str(bib), "--timeout", "2"]
    r = runner.invoke(app, [*common, "-f", "json", "-o", str(result)])
    assert r.exit_code == 0, r.exception
    doc = json.loads(result.read_bytes())
    schema = json.loads((bib.parent / "docs/schema.json").read_bytes())
    jsonschema.validate(doc, schema)
    assert doc["schema_version"] == "0.1"
    assert doc["summary"]["by_status"] == {"on_request": 1}
    r = runner.invoke(app, ["render", str(result), "-o", str(html)])
    assert r.exit_code == 0, r.exception
    assert "Data &amp; references" in html.read_text("utf-8")
    assert calls == [f"https://api.crossref.org/works/{DOI}"]
    r = runner.invoke(app, [*common, DOI, "https://doi.org/" + DOI.upper()])
    assert r.exit_code == 0 and DOI in r.stdout and "on_request" in r.stdout
    assert len(calls) == 2
    r = runner.invoke(app, [*common, "-f", "html", "-o", str(html)])
    assert r.exit_code == 0 and html.read_text("utf-8").startswith("<!doctype html>")


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["bad"],
        ["https://example.org/10.2222/paper"],
        ["10.1/test"],
        ["10.1234/"],
        [DOI, "-f", "pdf"],
        [DOI, "--timeout", "0"],
        [DOI, "-c", "0"],
        [DOI, "-c", "65"],
        ["-b", "non-existing.bib"],
    ],
)
def test_bad_arguments(args):
    result = runner.invoke(app, ["audit", *args])
    assert result.exit_code in {1, 2}
    assert isinstance(result.exception, SystemExit)


def test_overwrite_input_refused(tmp_path):
    path = tmp_path / "bib.bib"
    path.write_text("@article{a,doi={10.1234/test}}", encoding="utf-8")
    assert (
        runner.invoke(app, ["audit", "-b", str(path), "-o", str(path), "-f", "json"]).exit_code == 2
    )
    assert path.read_text("utf-8").startswith("@article")


def test_offline_render_rejects_bad_json(tmp_path):
    path = tmp_path / "report.json"
    path.write_text("{}", encoding="utf-8")
    assert runner.invoke(app, ["render", str(path)]).exit_code == 2


def test_supplied_example_is_consistent(tmp_path):
    root = Path(__file__).parents[1]
    source = root / "examples" / "audit-14.json"
    data = json.loads(source.read_bytes())
    jsonschema.validate(data, json.loads((root / "docs" / "schema.json").read_bytes()))
    assert cli._load_dois([], root / "examples" / "bibliographie.bib") == data["inputs"]["dois"]
    assert len(data["records"]) == data["summary"]["total"] == 14
    output = tmp_path / "audit.html"
    run = runner.invoke(app, ["render", str(source), "-o", str(output)])
    assert run.exit_code == 0, run.exception
    assert output.read_text("utf-8").count("<details>") == 14
