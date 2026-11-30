#!/usr/bin/env bash
# Write a copy of an args file whose digest-pinned images point at run-scoped local tags of the
# same image IDs. Kurtosis contacts the registry for every digest-pinned image, even one already
# present, so a slow link fails the launch with "context deadline exceeded"; a local tag needs no
# registry. Pulls any image not yet present first. Records each tag in the run's resources.md.
# Remove the tags at cleanup with `docker rmi <tag>`; the source images stay.
# Usage: localize-images.sh <args-file> <run> <out-file>
set -euo pipefail
if [[ $# -ne 3 ]]; then
  echo "usage: $0 <args-file> <run> <out-file>" >&2
  exit 2
fi
args="$1"
run="$2"
out="$3"
resources="${VERIFY_EVIDENCE_DIR:-$HOME/ValidationReviews}/$run/resources.md"
cp "$args" "$out"
for ref in $(grep -oE '[^ "]+@sha256:[0-9a-f]{64}' "$args" | sort -u); do
  if ! docker image inspect "$ref" >/dev/null 2>&1; then
    docker pull -q "$ref" >/dev/null
  fi
  name="${ref%%@*}"
  repo="${name%:*}"
  tag="latest"
  [[ "$name" == *:* ]] && tag="${name##*:}"
  local_ref="local/${repo##*/}:$tag-$run"
  docker tag "$ref" "$local_ref"
  id="$(docker image inspect "$local_ref" --format '{{.Id}}')"
  [[ -f "$resources" ]] && echo "| image tag | $local_ref $id (of $ref) | $(date -u +%FT%TZ) | present |" >> "$resources"
  sed -i.bak "s#$ref#$local_ref#g" "$out" && rm -f "$out.bak"
done
if grep -q '@sha256:' "$out"; then
  echo "$out still holds a digest-pinned image" >&2
  exit 1
fi
