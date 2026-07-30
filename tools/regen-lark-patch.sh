#!/usr/bin/env bash
# Regenerate patches/lark.py against a LOCALLY-CACHED rockchin/langbot image.
#
# This script NEVER pulls. Pulling is an explicit upgrade action that you
# perform yourself before invoking this script. This avoids accidentally
# drifting the running server's version on first-time deploy.
#
# When to use:
#
#   First-time deploy (LangBot already running at version X):
#     bash tools/regen-lark-patch.sh
#     docker compose up -d langbot
#
#   Upgrade LangBot (from version X to Y):
#     docker compose pull langbot        # 1. you pull explicitly
#     bash tools/regen-lark-patch.sh     # 2. regenerate patch from new image
#     docker compose up -d langbot       # 3. restart
#
# Fails loudly if the patcher can't find the header divs or the footer
# disclaimer — leaves the existing patches/lark.py untouched so the
# container keeps running on the previous patch.
#
# Usage:  bash regen-lark-patch.sh [image_tag]
#   image_tag defaults to "latest".

set -euo pipefail

IMAGE_TAG="${1:-latest}"
IMAGE="rockchin/langbot:${IMAGE_TAG}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

IN_CONTAINER_PATH="/app/src/langbot/pkg/platform/sources/lark.py"

# Refuse to run if the image is not cached locally — `docker create` below
# would otherwise trigger an implicit pull and silently upgrade the host.
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "!! image ${IMAGE} is not present locally." >&2
    echo "!! this script refuses to auto-pull to avoid version drift." >&2
    echo "!! if this is an upgrade, run first:  docker compose pull langbot" >&2
    echo "!! if this is first-time deploy, verify LangBot is running:" >&2
    echo "!!   docker ps --filter name=langbot" >&2
    exit 2
fi

# Show which version we're patching against so mismatches are obvious.
VERSION=$(docker run --rm --entrypoint cat "$IMAGE" /app/pyproject.toml \
    | grep '^version' | head -1 || echo 'unknown')
echo ">> patching against ${IMAGE} (${VERSION})"

UPSTREAM_TMP="$(mktemp -d)"
CONTAINER_NAME="langbot-patch-extract-$$"
cleanup() {
    docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
    rm -rf "$UPSTREAM_TMP"
}
trap cleanup EXIT

echo ">> extracting upstream lark.py"
# `docker create` (not run) + cp: works on a never-started container,
# avoids any entrypoint side effects, and never triggers a pull thanks
# to the image-inspect gate above.
docker create --name "$CONTAINER_NAME" --entrypoint /bin/true "$IMAGE" >/dev/null
docker cp "${CONTAINER_NAME}:${IN_CONTAINER_PATH}" "${UPSTREAM_TMP}/lark.py"

echo ">> dry-run check"
python3 "${SCRIPT_DIR}/_patch_lark.py" --dry-run "${UPSTREAM_TMP}/lark.py"

echo ">> patching"
mkdir -p "${DEPLOY_ROOT}/patches"
python3 "${SCRIPT_DIR}/_patch_lark.py" \
    "${UPSTREAM_TMP}/lark.py" \
    "${DEPLOY_ROOT}/patches/lark.py"

echo ">> done: ${DEPLOY_ROOT}/patches/lark.py"
echo ">> next: docker compose up -d langbot"
