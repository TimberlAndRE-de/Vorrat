# Vorrat v2.0.0 pre-release audit

**Release recommendation: NO-GO.** Passing CI does not offset the reproduced
inventory/history integrity defects and everyday input problems, or complete the
outstanding physical acceptance gates. This is an audit-only report, not release
or deployment authorization.

| Audit identity | Value |
| --- | --- |
| Repository | TimberlAndRE-de/Vorrat |
| Audited branch/head | develop at `971d723280dd0f15515ed4c1a03e0c60b933fc0c` |
| Audit branch | `audit/v2.0.0`, created directly from that verified head |
| Application version | **1.3.1**, unchanged; 2.0.0 remains planned |
| Audit date | 2026-12-09, Europe/Berlin |
| Baseline hosted CI | [48366475122 — success](https://github.com/TimberlAndRE-de/Vorrat/actions/runs/48366475122), publishing skipped |
| Documentation PR checks | [Audit branch Actions](https://github.com/TimberlAndRE-de/Vorrat/actions?query=branch%3Aaudit%2Fv2.0.0); exact final SHA/run recorded in the PR and handoff |

## Reports and evidence

- [Technical/architectural audit](technical-audit.md): inherited catalog, stock,
  CSV/history, concurrency, media and smart-feature interactions.
- [Security/privacy audit](security-audit.md): threat model, authorization,
  authentication, external requests, upload/OCR, pipeline and conditional risks.
- [UI/UX/accessibility audit](ui-ux-audit.md): journey evidence, viewport results,
  screenshots and simulated-versus-physical limits.
- [Release readiness](release-readiness.md): upgrade, environment, proxy,
  recovery, rollback and separately authorized physical acceptance checklist.
- [Machine-readable findings](findings.json): all required fields and exact
  baseline file/line references for each stable finding ID.
- [Test results and reproducibility](test-results.md), [screenshots](screenshots/)
  and [sanitized evidence](evidence/README.md).

## Findings summary

| Category | Critical | High | Medium | Low | Informational | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| TECH | 0 | 3 | 5 | 1 | 0 | 9 |
| SEC | 0 | 0 | 1 | 1 | 0 | 2 |
| UX | 0 | 1 | 3 | 0 | 0 | 4 |
| REL | 0 | 1 | 0 | 0 | 0 | 1 |
| **Total** | **0** | **5** | **9** | **2** | **0** | **16** |

All findings have concrete source/evidence references. SEC-002 is an observed
hardening gap with conditional impact, not an exploited vulnerability. REL-001
is an open acceptance gate, not an application exploit. Unverified browser,
device and infrastructure hypotheses are listed as limitations, not invented
confirmed findings. Each finding appears in only its category report; related
findings cross-reference one another.

The most important confirmed results are:

- **TECH-001:** a stale stock integer and even its stale UUID header can mutate
  a different replacement batch; a recycled Undo integer can reverse another
  consumption. A stale absolute quantity edit also overwrites a concurrent use.
- **TECH-002:** merging 2 kg with 3 pcs produces 5 pcs without conversion; unit
  edits and outstanding Undo can likewise reinterpret amounts.
- **TECH-009:** deleting an exhausted product removes consumption/waste history
  without that loss being disclosed by the ordinary confirmation.
- **UX-002:** entering `1,5` in the actual DE/EN batch form submits quantity `1`.
- **TECH-003 / UX-003:** CSV loses `use_by`, and the ordinary batch list labels a
  retained `use_by` as MHD/BBD.
- **TECH-004:** equality at the low-stock threshold produces a warning/shopping
  entry but no notification.

The existing positive-correction/merge notification rearming fix remains intact;
its 19 regression tests passed. This audit does not relabel that resolved review
finding as a new failure. It identifies different interactions missed by the
earlier feature-specific reviews.

## Prioritized remediation roadmap

1. **Mandatory application fixes before v2.0.0:** TECH-001, TECH-002 and TECH-009
   first, then UX-002, TECH-003/UX-003, TECH-004, UX-001/UX-004 and SEC-001. These
   ten findings require a corrected implementation or an explicitly reviewed
   product-policy resolution, desired-behavior regressions, complete CI and
   independent re-review. No fixes are implemented in this PR.
2. **Recommended before v2.0.0:** TECH-005 (network work outside writer lock),
   TECH-006 (history lifetime filtering), TECH-008 (measured query/lock budgets)
   and SEC-002 (evaluate runtime containment with actual volume ownership).
3. **Suitable for a maintenance release after prioritization:** TECH-007 and
   limited stale comments/dead helpers. Keep fixes narrow; no microservices,
   additional database, broker or new n8n installation is warranted.
4. **Mandatory physical acceptance:** REL-001. The previous backup deferral ends
   at v2.0.0. Authorize and record actual Synology/Docker 20.10.3, reverse proxy,
   existing `/data` bind ownership, clean backup/isolated restore/revocation/
   rollback, browser/native/PWA/camera and existing-n8n delivery acceptance.

There are **11 blocking findings/gates** in the machine-readable report (the ten
application findings above plus REL-001). Even if the nonblocking improvements
are deferred, the current baseline is not ready for a production GO. Reassess
after remediation at a newly pinned head; do not treat this report as approval
of a future release commit.

## Methodology and limits

The review combined repository-wide source tracing, architecture/migration and
prior-review inspection, all existing tests, independent synthetic defect probes,
role-based negative security checks, real isolated HTTPS/registry/recovery runs,
actual local OCR, SQLite benchmarks/query plans and actual-widget screenshots.
It did not stop at recently changed files or infer correctness from test counts.

All retained inventory, users, labels, images, identifiers and credentials were
synthetic. Tests used disposable local containers/volumes and controlled OFF
fixtures; no intrusive third-party service tests or production inspection took
place. All source references are pinned to the audited baseline. The docs PR
does not modify app code, schemas/migrations, dependencies or workflows.

The same assistant continuation previously participated in implementation. This
is a fresh evidence-led critical review, **not organizationally independent
external-personnel sign-off**. A separate human/agent review of these findings
and any fixes remains appropriate. No physical target or full release-browser
end-to-end session was available; widget tests do not establish native/PWA
acceptance, screen-reader conformance or production performance. See the explicit
coverage and limitations in each report.

No individual finding issues were created, existing issues closed, app version
changed, PR merged, Git tag/release created, GHCR image published, production
Compose/settings modified, second n8n deployed, workflow activated or TIMBERHOME
accessed. All such actions remain outside this audit.
