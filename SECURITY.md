# Security and privacy

## Reporting a concern

If the repository's **Security** tab offers **Report a vulnerability**, use that private channel. Otherwise open an issue asking for a private contact method and leave out sensitive details. Include the affected version, impact and a minimal sanitized reproduction in the private report.

## Running audits

DataAudit is a local command-line client. An audit queries external metadata providers and may follow links that appear in publications. Treat these links, the returned content and the input bibliography as untrusted.

- Use a network environment appropriate for outbound requests. The client checks URL schemes, credentials, ports and public addresses on each redirect. Without a proxy it checks DNS results before connecting. DNS can change between checks, and configured proxies can perform their own resolution.
- When running in shared infrastructure, enforce outbound network policy separately. Isolate the process from private services, cloud metadata endpoints and credentials.
- `DATAAUDIT_MAILTO` supplies a contact address for Crossref. The optional `--wayback` lookup sends qualifying URLs to Internet Archive.
- Use `render` for local review of a saved JSON report. Opening a DOI or source link in the generated report makes a request in the browser.

## Sharing output

A JSON or HTML report can contain excerpts, bibliography paths, identifiers and URLs with query strings. Review the content before publishing. The repository excludes common report and credential files by default. Git continues to track changes to the example files already committed. Choose a different filename for new audits.
