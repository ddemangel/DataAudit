import httpx
import pytest

from dataaudit.check import check_identifier
from dataaudit.cli import _audit_one
from dataaudit.network import validate_url

DOI = "10.1234/one"


def mock(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)


def metadata(statement=None):
    msg = {"title": ["An article"], "DOI": DOI, "issued": {"date-parts": [[2021]]}}
    if statement:
        msg["assertion"] = [{"name": "data_availability", "value": statement}]
    return httpx.Response(200, json={"message": msg})


@pytest.mark.parametrize(
    "value",
    [
        "http://localhost/",
        "http://[::1]/",
        "http://127.0.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/",
        "http://10.0.1.2/",
        "http://2130706433/",
        "http://0x7f000001/",
        "https://a.internal/",
        "https://user:pass@example.org",
        "https://example.org:9000/",
        "file:///etc/hosts",
        "http://[::ffff:127.0.0.1]/",
    ],
)
def test_local_input(value):
    with pytest.raises((ValueError, httpx.InvalidURL)):
        validate_url(value)


async def test_redirect_to_private_address_is_stopped():
    def handle(request):
        assert request.url.host == "example.org"
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/a.csv"})

    async with mock(handle) as client:
        check = await check_identifier(client, "https://example.org/data")
    assert not check.ok and check.signal == "error"


async def test_single_crossref_get_and_contact(monkeypatch):
    monkeypatch.setenv("DATAAUDIT_MAILTO", "team@example.org")
    calls = []

    def handle(request):
        calls.append(request.method)
        if request.url.host == "api.crossref.org":
            assert request.url.params["mailto"] == "team@example.org"
            return metadata("Dataset https://example.org/file.csv.")
        assert "mailto" not in request.url.params
        if request.method == "HEAD":
            return httpx.Response(405)
        assert request.headers["Range"] == "bytes=0-8191"
        return httpx.Response(206, content=b"a,b\n1,2", headers={"content-type": "text/csv"})

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2)
    assert rec.status.value == "available" and rec.checks[0].method == "get"
    assert calls == ["GET", "HEAD", "GET"]
    assert "mailto" not in rec.data_availability.source_url


@pytest.mark.parametrize(
    "status,expected",
    [
        (200, "unresolved"),
        (302, "unresolved"),
        (401, "restricted"),
        (403, "unresolved"),
        (404, "dead_link"),
        (410, "dead_link"),
        (429, "unresolved"),
        (503, "unresolved"),
    ],
)
async def test_head_or_landing_page_is_insufficient(status, expected):
    def handle(request):
        if request.url.host == "api.crossref.org":
            return metadata("https://example.org/file.csv")
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-type": "text/csv"})
        return httpx.Response(
            status, headers={"content-type": "text/html"}, text="<html>Login</html>"
        )

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2)
    assert rec.status.value == expected
    assert rec.checks[0].http_status == status
    assert not rec.checks[0].ok


async def test_timeout_unknown():
    def handle(request):
        if request.url.host == "api.crossref.org":
            return metadata("https://example.org/file.csv")
        raise httpx.ReadTimeout("timeout")

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2)
    assert rec.status.value == "unresolved"
    assert rec.checks[0].signal == "error"


@pytest.mark.parametrize("ctype,status", [("text/csv", "archived"), ("text/html", "dead_link")])
async def test_optional_archive(ctype, status):
    def handle(request):
        match request.url.host:
            case "api.crossref.org":
                return metadata("https://example.org/file.csv")
            case "archive.org":
                return httpx.Response(
                    200,
                    json={
                        "archived_snapshots": {
                            "closest": {
                                "status": "200",
                                "available": True,
                                "timestamp": "20220304040506",
                            }
                        }
                    },
                )
            case "web.archive.org":
                assert "20220304040506id_" in str(request.url)
                return httpx.Response(200, headers={"Content-Type": ctype}, content=b"x,y\n1,2")
            case "example.org":
                return httpx.Response(404)
        raise AssertionError(request.url)

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2, wayback=True)
    assert rec.status.value == status
    assert [c.method for c in rec.checks] == ["get", "wayback"]


async def test_europepmc_fallback_matching_doi():
    def handle(request):
        if request.url.host == "api.crossref.org":
            return metadata()
        if request.url.path.endswith("search"):
            return httpx.Response(
                200,
                json={
                    "resultList": {
                        "result": [
                            {"doi": "10.1234/wrong", "pmcid": "PMC9"},
                            {"doi": DOI, "pmcid": "PMC123", "isOpenAccess": "Y"},
                        ]
                    }
                },
            )
        assert request.url.path.endswith("/PMC123/fullTextXML")
        return httpx.Response(
            200,
            content=(
                b'<article><notes notes-type="data-availability">'
                b"<p>Available upon request.</p></notes></article>"
            ),
        )

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2)
    assert rec.status.value == "on_request"
    assert rec.data_availability.statement_source == "europepmc_fulltext"


async def test_europepmc_bad_xml_not_absence():
    def handle(request):
        if request.url.host == "api.crossref.org":
            return metadata()
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200, json={"resultList": {"result": [{"doi": DOI, "pmcid": "PMC1"}]}}
            )
        return httpx.Response(200, content=b"<article>")

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2)
    assert rec.status.value == "unresolved" and "Europe PMC" in rec.notes


async def test_europepmc_retry_and_no_crossref_retry():
    calls = []

    def handle(request):
        calls.append(request.url.host)
        if request.url.host == "api.crossref.org":
            return metadata()
        if len(calls) == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"hitCount": 0, "resultList": {"result": []}})

    async with mock(handle) as client:
        rec = await _audit_one(client, DOI, 2)
    assert calls == ["api.crossref.org", "www.ebi.ac.uk", "www.ebi.ac.uk"]
    assert rec.status.value == "not_stated"


@pytest.mark.parametrize(
    "content", [b"{}", b"null", b"not-json", b'{"message":{"DOI":"10.1234/x"}}']
)
async def test_crossref_malformed(content):
    async with mock(lambda r: httpx.Response(200, content=content)) as client:
        rec = await _audit_one(client, DOI, 2, crossref_only=True)
    assert rec.status.value == "unresolved" and "Crossref" in rec.notes
