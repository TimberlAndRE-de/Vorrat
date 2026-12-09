# GitHub Actions artifact preflight failure (v1.3.0)

> Historical v1.3.0 record. The active process is now documented in
> [release-deployment.md](release-deployment.md); the former release and recovery
> workflows are retired. Preserve this evidence; do not use its approval steps
> for new releases.


## Evidence and cause

The complete logs of [run 48242842260](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48242842260),
job 148093938442 (`verify-original`), show successful checkout at main
`01c68fab05b2741b67fb3c28e412c433ed3c3822` and successful approval/provenance checks.
`obtain_artifact()` then failed inside `download_blob()`. Its generic exception
discarded the underlying status. The historical log alone cannot distinguish an
HTTP rejection from TLS, DNS, size or digest failures.

A temporary read-only PR diagnostic used the same `actions: read` GITHUB_TOKEN
permission and the exact fixed artifact endpoint. It made no registry writes,
requested no deployment environment, and did not invoke recovery. The
[authenticated comparison and full download](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48244325717)
at `ccf6677e6d1436ce8836992f84e04e7cb6c57e6c` reproduced:

| Initial API request | Result |
| --- | --- |
| Original transport: no User-Agent, `Accept: application/octet-stream` | HTTP 403; response identifies User-Agent requirement |
| Add User-Agent, retain octet-stream Accept | HTTP 415; response identifies Accept mismatch |
| User-Agent plus `Accept: application/vnd.github+json` | HTTP 302 to HTTPS artifact storage |
| Follow storage redirect with the corrected bounded transport | 60,748,479 bytes; original pinned ZIP SHA-256 verified |

This establishes an initial GitHub API header rejection, with a second media-type
failure hidden behind it. The reproduced original request fails before any blob
storage redirect, content-length comparison or SHA-256 calculation. It is not a
TLS/DNS or corrupt-artifact failure. Signed URLs, response bodies and credentials
were not printed. The temporary diagnostic workflow was removed after collecting
this evidence; it is not an enduring dependency on an expiring artifact.

GitHub's [artifact download endpoint](https://docs.github.com/en/rest/actions/artifacts#download-an-artifact)
is a REST API redirect operation, even though its eventual payload is a ZIP.
It requires different initial negotiation from an OCI/GHCR blob GET. GitHub's
[request guidance](https://docs.github.com/en/rest/using-the-rest-api/getting-started-with-the-rest-api)
also requires a valid User-Agent.

## Minimal correction and security boundaries

`obtain_artifact()` explicitly selects a GitHub artifact request profile. That
profile accepts only HTTPS `api.github.com/repos/<owner>/<repo>/actions/artifacts/<id>/zip`
without a query. Only its initial request gets the GitHub JSON Accept header and
`Vorrat-release-recovery/1.3.0` User-Agent. Ordinary registry blob requests retain
their existing octet-stream behavior. Metadata, authentication, manifest reads
and writes retain their existing redirect rejection.

Every redirected request starts with fresh octet-stream/identity headers and
receives no Authorization, Cookie, Referer, Proxy-Authorization or API-specific
headers, including same-origin redirects. Set-Cookie is ignored. HTTPS certificate
and hostname verification, port 443, public DNS address validation and connection
IP pinning remain mandatory. Redirect loops and excessive chains remain rejected.
The original 128 MiB artifact limit, five-redirect limit, 90-second overall
deadline, finite DNS/socket timeouts and original ZIP SHA-256 pin remain in force.

The downloader now reports fixed, sanitized categories: HTTP status and redirect
hop; URL/DNS validation; DNS, TLS and timeout failures; content encoding/length;
truncation, size limit and SHA-256 mismatch. No exception includes a destination,
signed query, response body, header or underlying exception message. A bounded
stream without Content-Length still requires the exact pinned digest.

All original artifact/run/source/configuration pins, archive validation,
independent remote image checks, immutable version tags, latest monotonicity and
owner approval gates are unchanged. Application version remains 1.3.0. No recovery
workflow or application runtime code was changed.

## Read-only state verification on 2026-12-09

Original artifact **16209702690**, `verified-release-image`, remains unexpired,
with expiry **2026-12-15 20:02:52 UTC**. Metadata identifies original run
**48148496418** and source **8a28f98224b6e0d86ea7f3dca372d840cbfde059**.
The corrected real download matched ZIP SHA-256
`164a3ae4fd206dabbd804c276720716bc8e1a95b94ae782d040b3c4330260706`.

Anonymous pull-scope GHCR GET requests at 06:31:54 UTC confirmed:

| Tag | Result |
| --- | --- |
| `v1.3.0-amd64` | Present; Docker schema2; linux/amd64; version 1.3.0; original release revision |
| `v1.3.0` | HTTP 404, manifest absent |
| `latest` | HTTP 404, manifest absent |

The tags listing contains only `v1.3.0-amd64`. Manifest SHA-256 is
`215938cb9b6c4eaad7d9525ca5660055ecfaa1aa6b0eb2ef3ec0daef1f9bd867`;
configuration SHA-256 is
`ef3e269ee0c6604f5f0f320b6a76720984c1a2a5d7f66677aa7186d46b0dd7eb`.
The configuration was downloaded, digest verified, and its architecture, version,
source, revision and license labels validated. These are dated observations,
not permission to publish or assumptions for a future recovery.

## Regression coverage and operational limits

Eight new tests cover the reproduced 403/header negotiation, distinct HTTP 415,
successful credential-free redirected ZIP verification, endpoint restriction,
malicious redirects, truncation/invalid length, digest mismatch, sanitized
TLS/DNS/timeout/read errors, size bounds and unchanged artifact pins. The existing
registry, public-address, redirect-chain, recovery and release-policy tests remain.
All 67 local release/security policy tests pass. The PR's unchanged full CI runs
backend/frontend regressions, strict Flutter analysis, localization, Docker build,
dependency consistency, Trivy, local registry redirects, authenticated smoke,
external recovery and HTTPS proxy tests. See PR #16 for its final run and counts.

Independent review and explicit owner authorization are still required before
any recovery dispatch. Follow [the recovery procedure](ghcr-v1.3.0-recovery.md),
including owner `TimberlAndRE-de`, self-review prevention disabled, administrator
bypass disabled, and separately authorized exact main deployment rule. Approval
variables and environment/repository rules were not modified. Artifact availability
and GHCR state must be checked again at execution; expiry or mismatch fails closed
and must not be bypassed with a rebuild. No recovery was dispatched, no images or
Git tags were written, and TIMBERHOME was not accessed. Issue #5 remains open.
