# Independent runtime migration (v1.3.0)

Issue #4, coordinated with #5. Preserve LICENSE and historical attribution. Remove operational references to the original project and Home Assistant. Replace the supervisor runtime with a standalone Python image, retain /data/vorrat.db and /data/uploads, remove ingress header handling and update mobile identifiers and documentation. Keep Open Food Facts with our own contact URL. Disable inherited publishing until the independent GHCR pipeline is verified. Audit current tracked files for remaining references; test fresh install and existing volume migration. Do not expose the application publicly before authentication and security acceptance (#1–#3).

This first change isolates release automation and updates the OFF contact URL; the remaining migration is not yet implemented.
