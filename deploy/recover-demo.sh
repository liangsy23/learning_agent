#!/usr/bin/env bash
# Operate only on the learning_agent demo stack and its named volumes.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
project=${LEARNING_DEMO_PROJECT:-learning-domain-stage}
[[ $project =~ ^learning-domain-stage(-[a-z0-9]+)?$ ]] || { echo "Invalid demo project" >&2; exit 2; }
state="$PWD/.local/$project"
mkdir -p "$state"
exec 9>"$state/lock"
flock -n 9 || { echo "Another recovery operation is in progress" >&2; exit 1; }
envfile="$state/compose.env"
export BIND_ADDRESS=127.0.0.1 COOKIE_SECURE=true
unset POSTGRES_PASSWORD COMPOSE_PROFILES
args=(--env-file "$envfile" -p "$project" -f compose.yaml)
if [[ -n ${BUILD_CA_FILE:-} ]]; then args+=(-f deploy/build-ca.compose.yaml); fi
compose() { docker compose "${args[@]}" "$@"; }
fail() { echo "$*" >&2; exit 1; }
docker info >/dev/null
mode=${1:-start}
case "$mode" in
    init|start|tunnel) [[ $# -le 1 ]] || fail "Unexpected arguments" ;;
    backup|restore) [[ $# == 2 ]] || fail "Supply the backup directory" ;;
    *) fail "Usage: $0 [start|init|tunnel|backup DIRECTORY|restore DIRECTORY]" ;;
esac

fresh_state() {
    [[ ! -e "$envfile" ]] || fail "Existing demo configuration. Use start or restore under a new demo project."
    for volume in database files; do
        if docker volume inspect "${project}_$volume" >/dev/null 2>&1; then
            fail "Found an existing $volume volume. Restore its original compose.env or use a new project."
        fi
    done
    {
        printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)"
        printf 'WEB_PORT=%s\nBACKEND_PORT=%s\n' "${WEB_PORT:-18180}" "${BACKEND_PORT:-18110}"
    } > "$state/new.env"
    mv "$state/new.env" "$envfile"
}

if [[ $mode == restore ]]; then
    archive=$(realpath "$2")
    for file in database.dump files.tar.gz tunnel-mode SHA256SUMS; do
        [[ -r "$archive/$file" ]] || fail "Incomplete backup"
    done
    (cd "$archive" && sha256sum database.dump files.tar.gz tunnel-mode | cmp -s - SHA256SUMS) || fail "Backup checksum mismatch"
    fresh_state
    touch "$state/restore-incomplete"
    compose up -d --wait db
    compose exec -T db pg_restore -U learning -d learning --no-owner --no-acl --exit-on-error --single-transaction < "$archive/database.dump"
    compose run --rm -T --no-deps backend tar xzf - -C /files < "$archive/files.tar.gz"
    if grep -qx enabled "$archive/tunnel-mode"; then touch "$state/tunnel-enabled"; fi
    unlink "$state/restore-incomplete"
elif [[ $mode == init ]]; then
    fresh_state
else
    [[ -s "$envfile" ]] || fail "Missing $envfile. Use init only for a new demo, or restore from a backup."
    [[ ! -e "$state/restore-incomplete" ]] || fail "Incomplete restore. Keep these volumes for inspection and retry under a fresh demo project."
    for volume in database files; do
        docker volume inspect "${project}_$volume" >/dev/null 2>&1 || fail "Missing $volume volume. Restore a backup before starting."
    done
fi

if [[ $mode == backup ]]; then
    archive=$(realpath -m "$2")
    [[ ! -e "$archive" ]] || fail "Backup destination already exists"
    mkdir -p "$(dirname "$archive")"
    tmp=$(mktemp -d "${archive}.partial.XXXXXX")
    backend=$(compose ps -q backend)
    [[ -n "$backend" ]] || fail "Start the demo before taking a backup"
    # Quiesce uploads so the PostgreSQL dump and file archive refer to the same state.
    trap 'docker start "$backend" >/dev/null' EXIT
    docker stop "$backend" >/dev/null
    compose exec -T db pg_dump -U learning -d learning -Fc > "$tmp/database.dump"
    docker run --rm --network none -v "${project}_files:/files:ro" postgres:16-alpine tar czf - -C /files . > "$tmp/files.tar.gz"
    if [[ -f "$state/tunnel-enabled" ]] || [[ -n $(docker ps -aq --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=tunnel) ]]; then
        echo enabled > "$tmp/tunnel-mode"
    else
        echo disabled > "$tmp/tunnel-mode"
    fi
    (cd "$tmp" && sha256sum database.dump files.tar.gz tunnel-mode > SHA256SUMS)
    mv -T "$tmp" "$archive"
    echo "Backup complete: $archive"
    exit 0
fi

compose up -d --wait --wait-timeout 150 db backend classroom-worker advice-worker web
compose exec -T backend python -c 'import httpx; c=httpx.Client(trust_env=False); c.get("http://localhost:8010/health/ready").raise_for_status(); c.get("http://web:8080/").raise_for_status(); assert c.get("http://web:8080/api/me").status_code==401'
echo "Database, backend and web ready"
if [[ $mode == tunnel ]]; then touch "$state/tunnel-enabled"; fi
connector=$(docker ps -aq --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=tunnel)
if [[ -f "$state/tunnel-enabled" || -n "$connector" ]]; then
    if [[ -n ${LEARNING_TUNNEL_TOKEN:-} ]]; then
        docker compose "${args[@]}" -f deploy/cloudflare.compose.yaml up -d --no-deps tunnel
    elif [[ -n "$connector" ]]; then
        docker start "$connector" >/dev/null
    else
        fail "Origin ready. Rebind the dedicated LEARNING_TUNNEL_TOKEN to restore the connector."
    fi
    compose exec -T backend python - <<'PY'
import time
import httpx
with httpx.Client(trust_env=False, timeout=2) as client:
    for _ in range(25):
        try:
            if client.get("http://tunnel:20241/ready").status_code == 200:
                print("Connector reports an active edge connection")
                break
        except httpx.RequestError:
            pass
        time.sleep(1)
    else:
        raise SystemExit("Origin ready; connector has no verified edge connection")
PY
fi
