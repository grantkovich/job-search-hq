#!/bin/sh
# Publish the app image from this computer: `git tag v0.3.0 && git push origin v0.3.0 && scripts/release.sh`.
# One-time: gh auth refresh -h github.com -s write:packages
set -eu
cd "$(dirname "$0")/.."
tag=$(git describe --tags --exact-match HEAD) || { echo "HEAD has no version tag"; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "the checkout has uncommitted changes"; exit 1; }
sh scripts/ci.sh
version=${tag#v}
image=ghcr.io/grantkovich/job-search-hq
gh auth token | docker login ghcr.io -u grantkovich --password-stdin
docker buildx inspect jobhq >/dev/null 2>&1 || docker buildx create --name jobhq >/dev/null
docker buildx build --builder jobhq --platform linux/amd64,linux/arm64 -f deploy/Dockerfile \
  -t "$image:$version" -t "$image:${version%.*}" --provenance=mode=max --sbom=true --metadata-file .release.json --push .
digest=$(sed -n 's/.*"containerimage.digest": "\([^"]*\)".*/\1/p' .release.json); rm .release.json
echo "JOBHQ_IMAGE=$image@$digest"
