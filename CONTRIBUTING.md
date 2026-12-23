# Contributing to DataAudit

A useful report identifies one reproducible observation. Include the command, version, operating system, date, and expected result. A public DOI or a synthetic input is usually sufficient. Remove any personal bibliography, signed URL or private metadata before opening an issue. See [SECURITY.md](SECURITY.md) for sensitive reports.

## Run the checks

From the repository root, install [uv](https://docs.astral.sh/uv/) and run the following commands.

```bash
uv sync --locked --extra dev
uv run --locked --offline --extra dev pytest -q
uv run --locked --offline --extra dev ruff check .
uv run --locked --offline --extra dev ruff format --check .
uv build --no-sources
```

Tests use mocked HTTP transports and recorded observations. Keep network-dependent experiments separate from the test suite. For an optional live check, run `uv run dataaudit audit --bib refs.bib --timeout 35`.

## Make a change

- **Extraction** — Add a short example in `tests/test_extract.py`. Cover both the intended identifier and a similar false positive.
- **Repository checks** — Use `httpx.MockTransport` and a small response payload. Include cases for a public file, an empty listing and a transient failure.
- **Classification** — State the evidence that supports the status. Distinguish a missing file from an unavailable service. Preserve the source and observation date of any public example.
- **Report format** — Update the Pydantic models first. Regenerate `docs/schema.json` with `uv run --locked --extra dev dataaudit schema -o docs/schema.json` and explain any compatibility implications.
- **Dependencies** — Update `pyproject.toml` and `uv.lock` together. Check the build from the source distribution and the HTML template inside the wheel.

Keep both READMEs aligned when a command changes. Include the result of your checks in the pull request. CI runs the offline suite on Linux with Python 3.11, 3.12 and 3.13.
