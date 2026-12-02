#!/bin/bash
# Root-owned entry point installed as /usr/local/sbin/sourcelens-preview-deploy.
set -euo pipefail

export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export HOME=/root
export DEPLOY_PATH=/srv/sourcelens-preview
export DEPLOY_REPO=oneprolabs/sourcelens
export DEPLOY_LOCK_FILE="$DEPLOY_PATH/.install.lock"
umask 077

ref="${1:-}"
tag="${2:-}"
if [[ $# != 2 || ! "$ref" =~ ^[0-9a-f]{40}$ || ! "$tag" =~ ^preview-[1-9][0-9]*-${ref}$ ]]; then
    echo "Usage: sourcelens-preview-deploy <commit SHA> <preview-run_number-SHA>" >&2
    exit 2
fi
export DEPLOY_IMAGE_TAG="$tag"

# The runner is reachable from a public repository. Check the source of the
# privileged installer on the host rather than trusting the job's arguments.
exec 9>"$DEPLOY_PATH/.preview.lock"
flock -w 300 9
main="$(GIT_TERMINAL_PROMPT=0 timeout 30 git ls-remote --exit-code "https://github.com/${DEPLOY_REPO}.git" refs/heads/main)"
if [[ "$main" != "$ref"$'\trefs/heads/main' ]]; then
    echo "Skipping preview: $ref is no longer the tip of main."
    exit 0
fi

installer="$(mktemp "$DEPLOY_PATH/.installer.XXXXXX")"
trap 'unlink "$installer"' EXIT
curl -fsSL --max-time 60 "https://raw.githubusercontent.com/${DEPLOY_REPO}/$ref/scripts/install.sh" -o "$installer"
# Non-root container processes need to read the generated bind mounts.
(umask 022; bash "$installer" "$ref" </dev/null)
