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
    'inspect -f {{.State.Running}} '*) echo true ;;
    'inspect --format='*' sourcelens-api-blue') echo v-old ;;
    'inspect --format='*' sourcelens-api-green') echo v-new ;;
    'exec sourcelens-api-'*' curl -fs '*) test "$TEST_FAILURE" != health ;;
    'compose --profile blue ps --status running --services sourcelens-api-blue')
        if [ "$TEST_FAILURE" = previous-running ]; then echo sourcelens-api-blue; fi
        ;;
    'compose --profile green run --rm --no-deps --pull never -T --entrypoint python sourcelens-api-green manage.py shell -c '*)
        test "$APP_VERSION" = v-new
        test "$TEST_FAILURE" != acp-blocked && test "$TEST_FAILURE" != acp-check-unavailable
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
    rm "$TEST_LOCK"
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
printf 'other deploy\n' > "$TEST_LOCK"
export TEST_FAILURE=""
bash "$DEPLOY_PATH/scripts/install.sh" --local candidate > "$TEST_DIR/success.log"
grep -q 'Another install is running' "$TEST_DIR/success.log"
grep -q 'default sourcelens-ui-green:' "$upstream"
test "$(cat "$DEPLOY_PATH/.active_color")" = green
test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-old
test ! -e "$TEST_LOCK"

export TEST_FROM=green
export TEST_FAILURE=previous-running
if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" enable-acp > "$TEST_DIR/enable-blocked.log" 2>&1; then
    echo "ACP opt-ins were allowed before the previous API retired" >&2
    exit 1
fi
if grep -q 'exec .* configure_acp enable' "$TEST_LOG"; then exit 1; fi
export TEST_FAILURE=""
bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" enable-acp > "$TEST_DIR/enable.log"
grep -q 'exec sourcelens-api-green python manage.py configure_acp enable' "$TEST_LOG"
test ! -e "$TEST_LOCK"

for failure in acp-blocked acp-check-unavailable; do
    export TEST_FAILURE="$failure"
    if bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback > "$TEST_DIR/$failure.log" 2>&1; then
        echo "Rollback unexpectedly succeeded during $failure" >&2
        exit 1
    fi
    grep -q 'ACP rollback check failed' "$TEST_DIR/$failure.log"
    if grep -q '^v-old compose --profile blue up' "$TEST_LOG"; then exit 1; fi
    grep -q 'default sourcelens-ui-green:' "$upstream"
    test "$(cat "$DEPLOY_PATH/.active_color")" = green
    test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-old
    test ! -e "$TEST_LOCK"
done
export TEST_FAILURE=""
bash "$DEPLOY_PATH/scripts/sourcelensctl.sh" rollback > "$TEST_DIR/rollback.log"
grep -q '^v-new compose --profile green run .*sourcelens-api-green manage.py shell -c' "$TEST_LOG"
grep -q '^v-old compose --profile blue up -d sourcelens-api-blue sourcelens-ui-blue$' "$TEST_LOG"
test "$(cat "$DEPLOY_PATH/.active_color")" = blue
test "$(cat "$DEPLOY_PATH/.rollback_version")" = v-new
cmp "$upstream" "$SCRIPT_DIR/../docker/nginx/upstream.conf.default"
test ! -e "$TEST_LOCK"
echo "Deploy lock, health gate, validation, reload failure, and versioned rollback passed"
