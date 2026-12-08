#!/bin/sh
# Modern CI builder only. The NAS pulls Docker schema2/gzip; it never builds.
set -eu
version=$(python3 -c 'from pathlib import Path; import sys; sys.path.insert(0,"backend/scripts"); from release_policy import version; print(version(Path(".")))')
revision=$(git rev-parse HEAD)
if [ -n "${RELEASE_VERSION:-}" ] && [ "$RELEASE_VERSION" != "$version" ]; then
  echo 'Release version differs from application' >&2
  exit 1
fi
docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
  --build-arg APP_VERSION="$version" --build-arg VCS_REF="$revision" \
  --build-arg SOURCE_DATE_EPOCH="$(git show -s --format=%ct HEAD)" \
  --output type=docker,dest=verified-image.tar,compression=gzip,force-compression=true,oci-mediatypes=false \
  -f vorrat/Dockerfile -t vorrat .
python3 backend/scripts/verify_release_image.py verified-image.tar "$version" "$revision" > verified-image.json
sha256sum verified-image.tar > verified-image.tar.sha256
docker load -i verified-image.tar
