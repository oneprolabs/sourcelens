#!/bin/bash
# Root-owned entry point installed as /usr/local/sbin/sourcelens-preview-deploy.
set -euo pipefail

export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export HOME=/root
export DEPLOY_PATH=/srv/sourcelens-preview
export DEPLOY_REPO=oneprolabs/sourcelens
export DEPLOY_LOCK_FILE="$DEPLOY_PATH/.install.lock"
umask 077

release_tag="${1:-}"
ref="${2:-}"
tag="${3:-}"
if [[ $# != 3 || ! "$release_tag" =~ ^v[0-9][0-9A-Za-z._-]{0,126}$ ||
      ! "$ref" =~ ^[0-9a-f]{40}$ || ! "$tag" =~ ^preview-[1-9][0-9]*-${ref}$ ]]; then
    echo "Usage: sourcelens-preview-deploy <release tag> <commit SHA> <preview-run_number-SHA>" >&2
    exit 2
fi
export DEPLOY_IMAGE_TAG="$tag"

# The public repository runner cannot choose which source receives root access.
exec 9>"$DEPLOY_PATH/.preview.lock"
flock -w 300 9
api="https://api.github.com/repos/${DEPLOY_REPO}"
if ! curl -fsSL --max-time 30 "$api/releases/tags/$release_tag" |
    jq -e --arg tag "$release_tag" '.tag_name == $tag and .draft == false and .prerelease == true' >/dev/null; then
    echo "Refusing deploy: $release_tag is not a published pre-release." >&2
    exit 1
fi

tag_ref="refs/tags/$release_tag"
tag_commit="$(
    GIT_TERMINAL_PROMPT=0 timeout 30 git ls-remote --exit-code \
        "https://github.com/${DEPLOY_REPO}.git" "$tag_ref" "${tag_ref}^{}" |
        awk -v tag="$tag_ref" '$2 == tag { direct = $1 } $2 == tag "^{}" { peeled = $1 }
            END { print peeled ? peeled : direct }'
)"
if [[ "$tag_commit" != "$ref" ]]; then
    echo "Refusing deploy: $release_tag does not point to $ref." >&2
    exit 1
fi
if ! curl -fsSL --max-time 30 "$api/compare/$ref...main?per_page=1" |
    jq -e '.status == "ahead" or .status == "identical"' >/dev/null; then
    echo "Refusing deploy: $ref is not on main." >&2
    exit 1
fi

installer="$(mktemp "$DEPLOY_PATH/.installer.XXXXXX")"
trap 'unlink "$installer"' EXIT
curl -fsSL --max-time 60 "https://raw.githubusercontent.com/${DEPLOY_REPO}/$ref/scripts/install.sh" -o "$installer"
# Non-root container processes need to read the generated bind mounts.
(umask 022; bash "$installer" "$ref" </dev/null)
