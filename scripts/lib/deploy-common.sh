#!/bin/bash
# Shared blue/green helpers for scripts/install.sh and
# scripts/sourcelensctl.sh. Not meant to be run directly — source it after the
# caller has already set DEPLOY_PATH, cd'd into it, and defined log()/die()
# (this file intentionally doesn't define its own, or a lock helper — those are
# needed before this file is guaranteed to exist on a brand-new host, see
# install.sh's own bootstrap-ordering comment, so they stay duplicated inline in
# both scripts instead of being shared here).
#
# Installed/refreshed by install.sh like every other deploy asset (it's in
# install.sh's ASSETS list) — always present once install.sh has run at least
# once, which sourcelensctl.sh assumes.

GRACE_HEALTH_RETRIES="${GRACE_HEALTH_RETRIES:-40}"
GRACE_HEALTH_INTERVAL="${GRACE_HEALTH_INTERVAL:-3}"

# Image LABEL (stamped by the Dockerfiles from the APP_VERSION build arg) used
# by install.sh's version-skip check and by sourcelensctl.sh's rollback to
# recreate a color from the right image version.
VERSION_LABEL="com.oneprolabs.sourcelens.version"

# Optional point-in-time resource gate. A passing sample does not reserve memory.
check_memory_gate() {
    local stage="$1" available pressure
    [ -n "${DEPLOY_MIN_AVAILABLE_MIB:-}" ] || return 0
    [[ "$DEPLOY_MIN_AVAILABLE_MIB" =~ ^[0-9]+$ ]] || die "Invalid DEPLOY_MIN_AVAILABLE_MIB"
    [[ "${DEPLOY_MAX_PSI_FULL_AVG10:-}" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "Invalid DEPLOY_MAX_PSI_FULL_AVG10"
    available="$(awk '$1 == "MemAvailable:" && $2 ~ /^[0-9]+$/ {print $2; found=1} END {if (!found) exit 1}' "${DEPLOY_MEMINFO_PATH:-/proc/meminfo}")" \
        || die "memory gate: cannot read available memory at $stage"
    pressure="$(awk '$1 == "full" {for (i=2;i<=NF;i++) if ($i ~ /^avg10=[0-9]+([.][0-9]+)?$/) {split($i,a,"="); print a[2]; found=1}} END {if (!found) exit 1}' "${DEPLOY_PSI_PATH:-/proc/pressure/memory}")" \
        || die "memory gate: cannot read memory pressure at $stage"
    log "memory gate $stage: available=$((available / 1024)) MiB, full avg10=$pressure"
    if [ "$available" -lt "$((DEPLOY_MIN_AVAILABLE_MIB * 1024))" ] || \
        ! awk -v value="$pressure" -v limit="$DEPLOY_MAX_PSI_FULL_AVG10" 'BEGIN {exit !(value <= limit)}'; then
        die "memory gate failed at $stage; inspect the running services before proceeding"
    fi
}

# Read the release version stamped on a color's running API container, or empty
# if the container/label is absent.
color_image_version() {
    docker inspect \
        --format="{{index .Config.Labels \"${VERSION_LABEL}\"}}" \
        "sourcelens-api-$1" 2>/dev/null || echo ""
}

current_color() {
    cat "$DEPLOY_PATH/.active_color" 2>/dev/null || echo "blue"
}

other_color() {
    [ "$1" = "green" ] && echo "blue" || echo "green"
}

# Polls an API health endpoint. Returns 0 once healthy, 1 on timeout —
# never raises, callers decide what to do on failure.
wait_for_healthy() {
    local container="$1"
    local endpoint="${2:-/health/celery}"
    local i
    for i in $(seq 1 "$GRACE_HEALTH_RETRIES"); do
        if docker exec "$container" \
            curl -fs "http://127.0.0.1:8000${endpoint}" >/dev/null 2>&1; then
            return 0
        fi
        sleep "$GRACE_HEALTH_INTERVAL"
    done
    return 1
}

# Flips nginx's upstream from color $1 to color $2, validates, reloads. Does not
# touch .active_color or start/stop any container — callers own that
# (install.sh's full deploy and sourcelensctl.sh's rollback both call this the
# same way, only what happens before/after it differs).
switch_traffic() {
    local from="$1" to="$2"
    local upstream="$DEPLOY_PATH/docker/nginx/conf.d/upstream.conf"
    local scratch
    scratch="$(mktemp -d "${upstream}.switch.XXXXXX")"
    cp -p "$upstream" "$scratch/previous"
    cp -p "$upstream" "$scratch/next"
    sed \
        -e "s/sourcelens-api-${from}/sourcelens-api-${to}/" \
        -e "s/sourcelens-ui-${from}/sourcelens-ui-${to}/" \
        "$upstream" > "$scratch/next"
    log "Switching nginx upstream: ${from} -> ${to}"
    mv -f "$scratch/next" "$upstream"
    if ! docker exec sourcelens-nginx nginx -t || ! docker exec sourcelens-nginx nginx -s reload; then
        mv -f "$scratch/previous" "$upstream"
        rmdir "$scratch"
        die "nginx did not switch to ${to}; the upstream configuration was restored to ${from}"
    fi
    rm -f "$scratch/previous"
    rmdir "$scratch"
    log "Traffic switched to ${to}"
}
