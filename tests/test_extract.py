from dataaudit.extract import extract_identifiers, is_on_request, parse_crossref_assertions
from dataaudit.models import IdentifierKind


def test_extracts_doi_url_and_accession():
    found = extract_identifiers(
        "Data at https://example.org/data, DOI 10.1234/ABC and accession GSE12345."
    )
    assert [item.kind for item in found] == [
        IdentifierKind.doi,
        IdentifierKind.url,
        IdentifierKind.accession,
    ]
    assert found[0].value == "10.1234/ABC"
    assert found[1].value == "https://example.org/data"


def test_on_request():
    assert is_on_request("Data are available upon reasonable request.")
    assert not is_on_request("Data are available in the repository.")


def test_crossref_assertion():
    result = parse_crossref_assertions(
        {"assertion": [{"name": "Data availability", "value": "https://example.org/data"}]}
    )
    assert result.statement_source == "crossref_assertion"
    assert len(result.identifiers) == 1


def test_doi_aliases_and_balanced_parentheses():
    found = extract_identifiers(
        "Dataset (https://doi.org/10.1234/A(b)). DOI:10.1234/a(b) "
        "https://example.org/Data.csv and https://example.org/data.csv."
    )
    assert [i.value for i in found] == [
        "10.1234/A(b)",
        "https://example.org/Data.csv",
        "https://example.org/data.csv",
    ]


def test_accession_with_citations_and_case():
    result = extract_identifiers("Dataset (PXD014557)14,60, gse123456, GSE123456 and SRR390728.")
    assert [i.value for i in result] == ["PXD014557", "GSE123456", "SRR390728"]


def test_crossref_multiple_assertions_skip_self_and_empty():
    data = parse_crossref_assertions(
        {
            "DOI": "10.1111/paper",
            "assertion": [
                {"name": "data_availability", "value": "  "},
                {
                    "label": "Data availability statement",
                    "value": 'See <a href="https://doi.org/10.5281/zenodo.111">Zenodo</a> and 10.1111/paper.',
                },
                {"group": {"label": "Data access"}, "value": "GSE12345"},
                {"name": "Ethics", "value": "https://example.org/ignore"},
            ],
        }
    )
    assert [i.value for i in data.identifiers] == ["10.5281/zenodo.111", "GSE12345"]


def test_request_negation_and_unrestricted():
    from dataaudit.extract import is_restricted

    assert is_on_request("Disponible sur demande.")
    assert not is_on_request("Data are not available upon reasonable request.")
    assert not is_restricted("Unrestricted access is available.")


def test_jats_avoid_other_references_and_code():
    from dataaudit.extract import parse_jats

    xml = b"""<article xmlns="urn:jats" xmlns:xlink="http://www.w3.org/1999/xlink">
    <body><sec><title>Initial and final data availability</title><p>10.1234/unused</p></sec>
    <notes notes-type="data-availability"><title>Code availability</title>
    <p>10.1234/source</p></notes><sec><title>Data availability</title>
    <p>Data at <ext-link xlink:href="https://example.org/a.csv">this link</ext-link>
    <xref rid="R1">1</xref>.</p></sec></body><back>
    <ref id="R1"><element-citation publication-type="data">
    <pub-id pub-id-type="doi">10.1234/data</pub-id></element-citation></ref>
    <ref id="R2"><element-citation publication-type="data">
    <pub-id pub-id-type="doi">10.1234/unrelated</pub-id></element-citation></ref>
    </back></article>"""
    data = parse_jats(xml, "10.1234/article", "https://example.org/test")
    assert [i.value for i in data.identifiers] == ["10.1234/data", "https://example.org/a.csv"]


def test_citation_immediately_after_identifier():
    from dataaudit.extract import parse_jats

    xml = b"""<article><notes><title>Data availability</title><p>
    10.1234/abc<sup><xref ref-type="bibr" rid="CR1">7</xref></sup>.</p></notes></article>"""
    data = parse_jats(xml, "10.1234/paper", "https://example.org/article")
    assert [i.value for i in data.identifiers] == ["10.1234/abc"]
