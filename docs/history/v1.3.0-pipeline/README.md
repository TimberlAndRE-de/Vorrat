# Retired v1.3.0 release machinery

These exact pre-Issue-17 snapshots preserve the reviewed release/recovery
architecture, original artifact pins and tests for audit purposes. `.txt` files
are neither workflows nor executable application tools, and are not discovered
by the active regression suite. Do not copy them back to perform a release.
Git history also retains the original implementations and review commits.

The recovery workflow and `recover_v130.py` were one-release tools. The old
`release.yml` depended on GitHub Releases, approval variables and an environment;
all are retired from the active pipeline. Obsolete policy tests are retained here
as evidence, not requirements for the new process. General redirect, digest,
image-format and security tests remain active alongside new main-push tests.

See [the current release process](../../release-deployment.md) and the historical
[recovery report](../../ghcr-v1.3.0-recovery.md). No Git tags or GHCR artifacts
are altered by archiving this code.
