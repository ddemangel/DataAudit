import httpx
import pytest

from dataaudit.check import check_identifier
from dataaudit.repositories import endpoint


@pytest.mark.parametrize(
    "value,payload,expected",
    [
        (
            "10.5281/zenodo.111",
            {"id": 111, "metadata": {"access_right": "open"}, "files": [{"key": "sample.csv"}]},
            "repository",
        ),
        (
            "10.5281/zenodo.111",
            {
                "id": 222,
                "conceptrecid": "111",
                "access": {"files": "public"},
                "files": {"entries": {"file.csv": {}}},
            },
            "repository",
        ),
        (
            "10.5281/zenodo.111",
            {"id": 222, "metadata": {"access_right": "open"}, "files": [{"key": "unrelated.csv"}]},
            "metadata",
        ),
        (
            "https://zenodo.org/records/111",
            {"id": 111, "access": {"files": "restricted"}},
            "restricted",
        ),
        (
            "10.6084/m9.figshare.555.v2",
            {"id": 555, "is_public": True, "files": [{"downloadUrl": "https://example.org/file"}]},
            "repository",
        ),
        ("10.6084/m9.figshare.555", {"id": 555, "is_embargoed": True}, "restricted"),
        (
            "10.5061/dryad.xy",
            {
                "identifier": "doi:10.5061/dryad.xy",
                "visibility": "public",
                "curationStatus": "Published",
                "storageSize": 22,
                "_links": {"stash:download": {"href": "a"}},
            },
            "repository",
        ),
        ("SRR390728", [{"run_accession": "SRR390728", "fastq_ftp": "host/file.gz"}], "repository"),
        ("PRJNA123456", [], "metadata"),
        (
            "PXD000001",
            [{"projectAccessions": ["PXD000001"], "publicFileLocations": [{"value": "file"}]}],
            "repository",
        ),
        (
            "E-MTAB-513",
            {
                "accno": "E-MTAB-513",
                "section": {"subsections": [[{"files": [[{"type": "file", "path": "data.tsv"}]]}]]},
            },
            "repository",
        ),
        (
            "GSE1000",
            "^SERIES = GSE1000\n!Series_status = Public on Jan\n"
            "!Series_supplementary_file = ftp://example.org/data.tar",
            "repository",
        ),
        ("GSE1000", "<html>no results</html>", "metadata"),
    ],
)
async def test_evidence(value, payload, expected):
    def handle(request):
        assert request.method == "GET"
        if isinstance(payload, str):
            return httpx.Response(200, text=payload)
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        check = await check_identifier(client, value)
    assert check.method == "api" and check.signal == expected
    assert check.ok == (expected == "repository")


def test_endpoint_paths():
    assert endpoint("10.6084/m9.figshare.123.v2").url.endswith("/articles/123/versions/2")
    assert endpoint("10.5061/dryad.ab").url.endswith("doi%3A10.5061%2Fdryad.ab")
    assert endpoint("GSE12345").key == "GSE12345"
    assert endpoint("https://zenodo.org/records/145/files/a.zip") is None
    assert endpoint("https://notzenodo.org/records/145") is None


async def test_repo_not_found_is_not_proof_of_dead_doi():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(404))
    ) as client:
        result = await check_identifier(client, "10.5281/zenodo.1")
    assert result.signal == "error" and not result.ok
