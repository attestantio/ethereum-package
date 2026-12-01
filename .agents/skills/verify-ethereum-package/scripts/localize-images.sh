#!/usr/bin/env bash
# Write a copy of an args file whose digest-pinned image fields point at run-scoped local tags of
# the same image IDs. Kurtosis contacts the registry for every digest-pinned image, even one already
# present, so a slow link fails the launch with "context deadline exceeded"; a local tag needs no
# registry. Pulls any image not yet present first, and records each tag in the run's resources.md.
# Only `...image:` fields are rewritten. Remove the tags at cleanup with `docker rmi <tag>`, which
# keeps the image. Not for fixtures that require digest pins (certmanager).
# Usage: localize-images.sh <args-file> <run> <out-file>
set -euo pipefail
usage() { echo "usage: $0 <args-file> <run> <out-file>" >&2; exit 2; }
[[ $# -eq 3 && -f "$1" ]] || usage
args="$1"
run="$2"
out="$3"
[[ ! -e "$out" || ! "$out" -ef "$args" ]] || { echo "$out is the args file; write the copy elsewhere" >&2; usage; }
resources="${VERIFY_EVIDENCE_DIR:-$HOME/ValidationReviews}/$run/resources.md"
[[ -f "$resources" ]] || { echo "$resources not found; create the run with new-run.sh first" >&2; exit 1; }

# The value of every `...image:` field, unquoted and without a trailing comment.
image_values() {
  awk '/^[[:space:]-]*[A-Za-z0-9_]*image:[[:space:]]/ {
    v = $0; sub(/^[^:]*image:[[:space:]]*/, "", v); sub(/[[:space:]]+#.*$/, "", v); sub(/[[:space:]]+$/, "", v)
    gsub(/^["\047]|["\047]$/, "", v); print v
  }' "$1"
}

map="$(mktemp)"
trap 'rm -f "$map"' EXIT
for ref in $(image_values "$args" | grep -E '@sha256:[0-9a-f]+$' | sort -u); do
  name="${ref%%@*}"
  last="${name##*/}"
  if [[ "$last" == *:* ]]; then tag="${last##*:}"; base="${last%%:*}"; else tag=latest; base="$last"; fi
  digest="${ref##*@sha256:}"
  local_ref="local/$base:$tag-${digest:0:12}-$run"
  if docker image inspect "$local_ref" >/dev/null 2>&1; then
    echo "$local_ref already exists; pick a new run name" >&2
    exit 1
  fi
  docker image inspect "$ref" >/dev/null 2>&1 || docker pull -q "$ref" >/dev/null
  docker tag "$ref" "$local_ref"
  id="$(docker image inspect "$local_ref" --format '{{.Id}}')"
  echo "| image tag | $local_ref $id (of $ref) | $(date -u +%FT%TZ) | present |" >> "$resources"
  printf '%s\t%s\n' "$ref" "$local_ref" >> "$map"
done

# Replace each mapped value in image fields only, keeping any quotes around it.
awk -F '\t' 'NR == FNR { to[$1] = $2; next }
  /^[[:space:]-]*[A-Za-z0-9_]*image:[[:space:]]/ {
    for (ref in to) { i = index($0, ref); if (i) { $0 = substr($0, 1, i - 1) to[ref] substr($0, i + length(ref)); break } }
  }
  { print }' "$map" "$args" > "$out"

if image_values "$out" | grep -q '@sha256:'; then
  echo "$out still holds a digest-pinned image" >&2
  exit 1
fi
