# DataAudit

[Français](README.fr.md) · [Example report](examples/audit-14.json) · [JSON Schema](docs/schema.json) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

**Can readers still access the data behind a paper?** DataAudit checks article DOIs and BibTeX bibliographies. It finds data availability statements, follows dataset references and records the evidence behind each result.

A repository listing public files and a working download both count as positive signals. A landing page, a rate limit or a timeout leaves the question open.

## GitHub Action

Check the data behind a reading list and download a searchable HTML report. Save this workflow as `.github/workflows/dataaudit.yml` and add a public BibTeX file named `refs.bib` to your repository. Run it from **Actions → Research data availability → Run workflow**.

```yaml
name: Research data availability
on: workflow_dispatch
permissions:
  contents: read

jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: ddemangel/DataAudit@v0.1.3
        with:
          bib: refs.bib
          format: html
          out: report.html
          timeout: '30'
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7
        with:
          name: data-availability
          path: report.html
          if-no-files-found: error
          retention-days: 7
```

For a single article, replace `bib: refs.bib` with `doi: '10.1038/s41597-021-00981-0'`. You can supply both inputs. Separate multiple DOIs with spaces or newlines. The action removes duplicate identifiers.

| Input | Meaning | Default |
| --- | --- | --- |
| `doi` | Article DOIs or DOI links | Supply `doi`, `bib` or both |
| `bib` | Path to a UTF-8 BibTeX file in the checked-out project | Optional with `doi` |
| `format` | `terminal`, `json` or `html` | `terminal` |
| `out` | Destination path | Log for terminal output, otherwise `report.json` or `report.html` |
| `timeout` | Seconds per HTTP request | `15` |

A successful run means the audit completed. Open the **data-availability** artifact to see which datasets have evidence of access and which need review. The workflow contacts external services and stores the report for seven days. Use public inputs and review the [privacy notes](SECURITY.md) before sharing results.

## Try it locally

Use [uv](https://docs.astral.sh/uv/) and Python 3.11 or later. Run these commands from the project root. The first command installs the project and its dependencies. The second renders the included sample without contacting any data repository.

```bash
uv sync --locked
uv run --offline dataaudit render examples/audit-14.json -o report.html
```

Open `report.html` in a browser. Filter by status, search for a title or DOI, and expand any entry to inspect the statement and HTTP checks. The command help and HTML interface are in French. JSON keys and status identifiers are in English.

## Check an article or a bibliography

```bash
uv run dataaudit audit 10.1038/s41597-021-00981-0 --timeout 35
uv run dataaudit audit --bib refs.bib --format json --out report.json
uv run dataaudit render report.json -o report.html
```

To run directly from a checkout, use `uvx --from . dataaudit version`. A standard virtual environment with `python -m pip install .` also works.

| Command or flag | What it does |
| --- | --- |
| `audit DOI...` | Accepts multiple article DOIs or doi.org links. Deduplicates normalized identifiers in input order. |
| `-b`, `--bib` | Reads a UTF-8 BibTeX file. Entries without an article DOI are skipped and counted. |
| `-f`, `--format` | Selects `terminal`, `json` or `html`. |
| `-o`, `--out` | Writes the result to a file. An existing output file is replaced. |
| `-c`, `--concurrency` | Sets the maximum number of articles in progress. Defaults to 8. |
| `--timeout` | Sets the time limit per request in seconds. Defaults to 10. |
| `--crossref-only` | Skips the Europe PMC lookup. Checks linked data resources as usual. |
| `--wayback` | Checks for archived copies of qualifying broken URLs. Off by default. |
| `render report.json` | Recomputes totals from saved statuses and renders a report offline. |
| `schema -o schema.json` | Exports the machine-readable report schema. |

## Read the evidence

DataAudit queries Crossref once per normalized DOI. If it finds no usable statement, it looks for matching open full text in Europe PMC. It reads relevant JATS sections and follows references marked as datasets. It can query Zenodo, Figshare, Dryad, GEO, ENA, PRIDE and BioStudies. Other URLs and DOIs receive a limited HTTP check.

| Status | Meaning |
| --- | --- |
| `available` | A repository lists public files, or a request returned the beginning of a recognizable file. |
| `archived` | An archived file responded when direct availability could not be confirmed. |
| `restricted` | The statement, repository or resource indicates an access restriction. |
| `on_request` | The authors offer access on request. |
| `dead_link` | Every identified resource returned HTTP 404 or 410 on a direct GET. |
| `not_stated` | The article was identified, but no statement was found in the accessible sources. |
| `unresolved` | The available evidence is inconclusive. This includes timeouts, an HTML page alone, HTTP 403 and missing metadata. |

The availability rate divides the count of `available` and `archived` articles by the total number of unique articles, including unresolved cases. A single positive resource is enough for an article to count. Inspect `records[].checks` for partial results.

## Example from 14 articles

![14 articles. One available, three on request, two restricted, one with no statement found and seven unresolved.](docs/example.svg)

The [sample bibliography](examples/bibliographie.bib) illustrates different outcomes. It is a small, deliberately selected set. Three of the seven unresolved cases involved a timeout or service error during full-text lookup. The [saved report](examples/audit-14.json) contains the observations from that run, with long statements shortened for display. A new measurement may differ.

```bash
uv run dataaudit audit -b examples/bibliographie.bib -c 3 --timeout 35 -f json -o fresh.json
```

## Scope and privacy

- The tool primarily recognizes English statements and a limited set of French phrases. It can miss unusual headings, supplements without identifiers and resources behind interactive pages.
- A positive result does not verify a complete download, scientific validity, licensing or reproducibility. The annual view groups articles by publication year at a single observation date.
- A live audit transmits article identifiers and contacts third-party resources referenced in the text. Set `DATAAUDIT_MAILTO` only if you want to supply a contact address to Crossref. The optional Wayback check sends eligible URLs to Internet Archive.
- Reports can contain source paths, public or signed URLs and excerpts. Review them before sharing. See the [security notes](SECURITY.md) for network boundaries and reporting guidance.

## Development

```bash
uv sync --locked --extra dev
uv run --locked --offline --extra dev pytest -q
uv run --locked --offline --extra dev ruff check .
uv run --locked --offline --extra dev ruff format --check .
uv build --no-sources
```

The offline suite includes 12 synthetic cases and 14 annotated article excerpts. See [validation notes in French](docs/validation.md) for live checks and limitations. The [CI workflow](.github/workflows/ci.yml) tests Python 3.11, 3.12 and 3.13 and checks the installed wheel.

The [MIT license](LICENSE) covers the software. Referenced publications and datasets retain their own licenses.
