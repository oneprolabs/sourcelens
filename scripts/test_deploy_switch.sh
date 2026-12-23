#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TEST_DIR="$(mktemp -d)"
trap 'rm -rf "$TEST_DIR"' EXIT

export DEPLOY_PATH="$TEST_DIR/deploy"
export TEST_LOG="$TEST_DIR/docker.log"
export TEST_LOCK="$TEST_DIR/install.lock"
export TEST_FAILURE=""
export TEST_FROM=blue
export GRACE_HEALTH_RETRIES=1 GRACE_HEALTH_INTERVAL=0 POST_SWITCH_OBSERVE_SECONDS=0
upstream="$DEPLOY_PATH/docker/nginx/conf.d/upstream.conf"
mkdir -p "$TEST_DIR/bin" "$(dirname "$upstream")" "$DEPLOY_PATH/scripts/lib"
cp "$SCRIPT_DIR/lib/deploy-common.sh" "$DEPLOY_PATH/scripts/lib/"
touch "$DEPLOY_PATH/.env"
for script in install.sh sourcelensctl.sh; do
    sed "s|/tmp/sourcelens-install\.lock|\$TEST_LOCK|g" "$SCRIPT_DIR/$script" > "$DEPLOY_PATH/scripts/$script"
done

cat > "$TEST_DIR/bin/docker" <<'MOCK'
#!/bin/bash
set -eu
printf '%s %s\n' "${APP_VERSION:-none}" "$*" >> "$TEST_LOG"
case "$*" in
    'inspect -f {{.State.Running}} '*)
        if [ "${TEST_FIRST_INSTALL:-false}" = true ]; then echo false; else echo true; fi
        ;;
    'compose --profile blue config --images sourcelens-api-blue sourcelens-ui-blue backend-worker backend-scheduler') echo old-image ;;
    'image inspect old-image') test "$TEST_FAILURE" != missing-image ;;
    'inspect --format='*' sourcelens-api-blue') echo v-old ;;
    'inspect --format='*' sourcelens-api-green') echo v-new ;;
    'exec sourcelens-api-'*' curl -fs '*)
        if [ "${TEST_FIRST_INSTALL:-false}" = true ] && [[ "$*" == */health/celery ]]; then
            grep -q 'compose up -d backend-worker backend-scheduler lensnode' "$TEST_LOG"
            test "$TEST_FAILURE" != first-install-celery
            if [ "$TEST_FAILURE" = slow-beat ]; then
                test "$(grep -c '/health/celery$' "$TEST_LOG")" -gt 60
            fi
        fi
        test "$TEST_FAILURE" != health
        if [ "$TEST_FAILURE" = memory-after-health ]; then
            printf 'MemAvailable: 100000 kB\n' > "$DEPLOY_MEMINFO_PATH"
        fi
        ;;
    'compose up -d backend-worker backend-scheduler lensnode')
        if [ "${TEST_FIRST_INSTALL:-false}" = true ]; then
            grep -q 'exec sourcelens-api-blue curl -fs http://127.0.0.1:8000/health$' "$TEST_LOG"
        fi
        if [ "$TEST_FAILURE" = memory-after-runtime ]; then
            printf 'MemAvailable: 100000 kB\n' > "$DEPLOY_MEMINFO_PATH"
        fi
        ;;
    'compose up -d --force-recreate --no-deps --pull never backend-worker backend-scheduler')
        test "$TEST_FAILURE" != rollback-runtime
        ;;
    'compose --profile green run --rm --no-deps --pull never -T --entrypoint python sourcelens-api-green manage.py shell -c '*)
        test "$TEST_FAILURE" != runtime-upgrade-blocked
        ;;
    'compose --profile blue run --rm --no-deps --pull never -T --entrypoint python sourcelens-api-blue manage.py shell -c '*)
        test "$APP_VERSION" = v-old
        test "$TEST_FAILURE" != runtime-rollback-blocked && test "$TEST_FAILURE" != runtime-check-unavailable
        ;;
    'exec sourcelens-nginx nginx -t')
        test "$(cat "$DEPLOY_PATH/.active_color")" = "$TEST_FROM"
        if [ "$TEST_FROM" = blue ]; then target=green; else target=blue; fi
        grep -q "default sourcelens-api-$target:" "$DEPLOY_PATH/docker/nginx/conf.d/upstream.conf"
        grep -q "default sourcelens-ui-$target:" "$DEPLOY_PATH/docker/nginx/conf.d/upstream.conf"
        test "$TEST_FAILURE" != validate
        ;;
    'exec sourcelens-nginx nginx -s reload') test "$TEST_FAILURE" != reload ;;
esac
MOCK

cat > "$TEST_DIR/bin/sleep" <<'MOCK'
#!/bin/bash
set -eu
if [[ "$1" == 5 && -f "$TEST_LOCK" ]]; then
    test "$(cat "$TEST_LOCK")" = 'other deploy'
    if grep -q 'compose up' "$TEST_LOG"; then exit 1; fi
    if [ "${TEST_PERSIST_LOCK:-0}" != 1 ]; then rm "$TEST_LOCK"; fi
fi
MOCK
chmod +x "$TEST_DIR/bin/docker" "$TEST_DIR/bin/sleep"
export PATH="$TEST_DIR/bin:$PATH"

reset_deploy() {
    : > "$TEST_LOG"
    cp "$SCRIPT_DIR/../docker/nginx/upstream.conf.default" "$upstream"
    printf 'blue\n' > "$DEPLOY_PATH/.active_color"
    printf 'previous\n' > "$DEPLOY_PATH/.rollback_version"
}

for failure in health validate reload; do
    reset_deploy
    export TEST_FAILURE="$failure"
    if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/$failure.log" 2>&1; then
        echo "Deploy unexpectedly succeeded during $failure" >&2
        exit 1
    fi
    cmp "$upstream" "$SCRIPT_DIR/../docker/nginx/upstream.conf.default"
    test "$(cat "$DEPLOY_PATH/.active_color")" = blue
    test "$(cat "$DEPLOY_PATH/.rollback_version")" = previous
    test ! -e "$TEST_LOCK"
    case "$failure" in
        health) if grep -q 'exec sourcelens-nginx' "$TEST_LOG"; then exit 1; fi ;;
        validate) if grep -q 'nginx -s reload' "$TEST_LOG"; then exit 1; fi ;;
        reload) grep -q 'nginx -s reload' "$TEST_LOG" ;;
    esac
done

reset_deploy
export DEPLOY_MIN_AVAILABLE_MIB=1024
export DEPLOY_MAX_PSI_FULL_AVG10=1
export DEPLOY_MEMINFO_PATH="$TEST_DIR/meminfo" DEPLOY_PSI_PATH="$TEST_DIR/pressure"
printf 'MemAvailable: 2000000 kB\n' > "$DEPLOY_MEMINFO_PATH"
printf 'full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n' > "$DEPLOY_PSI_PATH"
export TEST_FAILURE=memory-after-health
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/memory.log" 2>&1; then
    echo 'Deploy unexpectedly proceeded after memory fell below the threshold' >&2
    exit 1
fi
grep -q 'memory gate' "$TEST_DIR/memory.log"
test "$(cat "$DEPLOY_PATH/.active_color")" = blue
if grep -q 'compose up -d backend-worker' "$TEST_LOG"; then exit 1; fi
if grep -q 'nginx -s reload' "$TEST_LOG"; then exit 1; fi
test ! -e "$TEST_LOCK"
reset_deploy
printf 'MemAvailable: 2000000 kB\n' > "$DEPLOY_MEMINFO_PATH"
printf 'full avg10=2.00 avg60=0.00 avg300=0.00 total=0\n' > "$DEPLOY_PSI_PATH"
export TEST_FAILURE=""
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/pressure.log" 2>&1; then
    echo 'Deploy unexpectedly proceeded under memory pressure' >&2
    exit 1
fi
grep -q 'memory gate failed at before-infrastructure' "$TEST_DIR/pressure.log"
if grep -q 'compose up' "$TEST_LOG"; then exit 1; fi
printf 'invalid\n' > "$DEPLOY_PSI_PATH"
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/invalid-pressure.log" 2>&1; then
    echo 'Deploy unexpectedly proceeded without pressure data' >&2
    exit 1
fi
grep -q 'cannot read memory pressure' "$TEST_DIR/invalid-pressure.log"
printf 'full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n' > "$DEPLOY_PSI_PATH"
reset_deploy
printf 'MemAvailable: 2000000 kB\n' > "$DEPLOY_MEMINFO_PATH"
export TEST_FAILURE=memory-after-runtime
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/runtime-memory.log" 2>&1; then
    echo 'Deploy unexpectedly switched traffic after memory fell during runtime roll' >&2
    exit 1
fi
grep -q 'memory gate failed at before-traffic-switch' "$TEST_DIR/runtime-memory.log"
grep -q 'compose up -d backend-worker backend-scheduler lensnode' "$TEST_LOG"
if grep -q 'nginx -s reload' "$TEST_LOG"; then exit 1; fi
test "$(cat "$DEPLOY_PATH/.active_color")" = blue
test ! -e "$TEST_LOCK"
unset DEPLOY_MIN_AVAILABLE_MIB DEPLOY_MAX_PSI_FULL_AVG10 DEPLOY_MEMINFO_PATH DEPLOY_PSI_PATH

reset_deploy
export TEST_FAILURE=runtime-upgrade-blocked
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/runtime-upgrade.log" 2>&1; then
    echo "Upgrade unexpectedly started with an incompatible API still running" >&2
    exit 1
fi
grep -q 'Runtime schema upgrade check failed' "$TEST_DIR/runtime-upgrade.log"
test "$(cat "$DEPLOY_PATH/.active_color")" = blue

reset_deploy
printf 'other deploy\n' > "$TEST_LOCK"
export TEST_PERSIST_LOCK=1 TEST_FAILURE=""
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/lock-timeout.log" 2>&1; then
    echo 'Deploy unexpectedly took over an existing lock' >&2
    exit 1
fi
test "$(cat "$TEST_LOCK")" = 'other deploy'
if grep -q 'compose up' "$TEST_LOG"; then exit 1; fi
if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback-full > "$TEST_DIR/ctl-lock-timeout.log" 2>&1; then
    echo 'Rollback unexpectedly took over an existing lock' >&2
    exit 1
fi
test "$(cat "$TEST_LOCK")" = 'other deploy'
rm "$TEST_LOCK"
unset TEST_PERSIST_LOCK
reset_deploy
printf 'other deploy\n' > "$TEST_LOCK"
export TEST_FAILURE=""
bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/success.log"
grep -q 'Another install is running' "$TEST_DIR/success.log"
grep -q 'default sourcelens-ui-green:' "$upstream"
test "$(cat "$DEPLOY_PATH/.active_color")" = green
test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-old
test ! -e "$TEST_LOCK"

export TEST_FROM=green
for failure in runtime-rollback-blocked runtime-check-unavailable; do
    export TEST_FAILURE="$failure"
    if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback > "$TEST_DIR/$failure.log" 2>&1; then
        echo "Rollback unexpectedly succeeded during $failure" >&2
        exit 1
    fi
    grep -q 'Runtime schema rollback check failed' "$TEST_DIR/$failure.log"
    if grep -q '^v-old compose --profile blue up' "$TEST_LOG"; then exit 1; fi
    grep -q 'default sourcelens-ui-green:' "$upstream"
    test "$(cat "$DEPLOY_PATH/.active_color")" = green
    test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-old
    test ! -e "$TEST_LOCK"
done
export TEST_FAILURE=""
export TEST_FAILURE=missing-image
if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback-full > "$TEST_DIR/rollback-image.log" 2>&1; then
    echo 'Rollback unexpectedly proceeded without a local image' >&2
    exit 1
fi
grep -q 'rollback image is not available locally' "$TEST_DIR/rollback-image.log"
test "$(cat "$DEPLOY_PATH/.active_color")" = green
export TEST_FAILURE=""
export DEPLOY_MIN_AVAILABLE_MIB=1024 DEPLOY_MAX_PSI_FULL_AVG10=1
export DEPLOY_MEMINFO_PATH="$TEST_DIR/meminfo" DEPLOY_PSI_PATH="$TEST_DIR/pressure"
printf 'MemAvailable: 100000 kB\n' > "$DEPLOY_MEMINFO_PATH"
if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback-full > "$TEST_DIR/rollback-memory.log" 2>&1; then
    echo 'Rollback unexpectedly proceeded without memory headroom' >&2
    exit 1
fi
grep -q 'memory gate failed at before-rollback-check' "$TEST_DIR/rollback-memory.log"
test "$(cat "$DEPLOY_PATH/.active_color")" = green
unset DEPLOY_MIN_AVAILABLE_MIB DEPLOY_MAX_PSI_FULL_AVG10 DEPLOY_MEMINFO_PATH DEPLOY_PSI_PATH
export TEST_FAILURE=rollback-runtime
if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback-full > "$TEST_DIR/rollback-runtime.log" 2>&1; then
    echo 'Rollback unexpectedly succeeded after runtime restore failed' >&2
    exit 1
fi
grep -q 'API/UI rolled back, but worker/scheduler restoration failed' "$TEST_DIR/rollback-runtime.log"
test "$(cat "$DEPLOY_PATH/.active_color")" = blue
test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-new
# Reset the fake deployment to exercise a complete retry from a known state.
printf 'green\n' > "$DEPLOY_PATH/.active_color"
printf 'v-old\n' > "$DEPLOY_PATH/.rollback_version"
sed 's/sourcelens-api-blue/sourcelens-api-green/; s/sourcelens-ui-blue/sourcelens-ui-green/' \
    "$SCRIPT_DIR/../docker/nginx/upstream.conf.default" > "$upstream"
export TEST_FAILURE=""
bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback-full > "$TEST_DIR/rollback.log"
grep -q '^v-old compose --profile blue run .*sourcelens-api-blue manage.py shell -c' "$TEST_LOG"
grep -q '^v-old compose --profile blue up -d --pull never sourcelens-api-blue sourcelens-ui-blue$' "$TEST_LOG"
grep -q '^v-old compose up -d --force-recreate --no-deps --pull never backend-worker backend-scheduler$' "$TEST_LOG"
test "$(cat "$DEPLOY_PATH/.active_color")" = blue
test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-new
cmp "$upstream" "$SCRIPT_DIR/../docker/nginx/upstream.conf.default"
test ! -e "$TEST_LOCK"
echo "Deploy lock, health gate, validation, reload failure, and versioned rollback passed"

export TEST_FIRST_INSTALL=true
reset_deploy
rm "$DEPLOY_PATH/.active_color" "$DEPLOY_PATH/.rollback_version"
export TEST_FAILURE=slow-beat
env -u GRACE_HEALTH_RETRIES bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/first-install.log"
grep -q 'exec sourcelens-api-blue curl -fs http://127.0.0.1:8000/health$' "$TEST_LOG"
grep -q 'exec sourcelens-api-blue curl -fs http://127.0.0.1:8000/health/celery$' "$TEST_LOG"
grep -q 'compose up -d nginx$' "$TEST_LOG"
test "$(cat "$DEPLOY_PATH/.active_color")" = blue
test ! -e "$DEPLOY_PATH/.rollback_version"

reset_deploy
rm "$DEPLOY_PATH/.active_color" "$DEPLOY_PATH/.rollback_version"
export TEST_FAILURE=first-install-celery
if bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/first-install-celery.log" 2>&1; then
    echo "First install unexpectedly succeeded without healthy Celery" >&2
    exit 1
fi
grep -q 'Celery never became healthy' "$TEST_DIR/first-install-celery.log"
if grep -q 'compose up -d nginx$' "$TEST_LOG"; then exit 1; fi
test ! -e "$TEST_LOCK"
echo "First install starts Celery after API readiness and gates nginx on Celery health"
