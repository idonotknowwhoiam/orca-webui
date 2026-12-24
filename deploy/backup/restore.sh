#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
[[ $# == 1 ]] || { echo 'Usage: restore.sh SNAPSHOT_DIR' >&2; exit 2; }
snapshot=$(realpath "$1")
: "${ORCA_RESTORE_PROJECT:?Set a new isolated Compose project name}"
: "${ORCA_RESTORE_ENV:?Set path to isolated restore-test.env}"
[[ "$ORCA_RESTORE_PROJECT" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || exit 2
[[ -f "$ORCA_RESTORE_ENV" ]] || exit 2
compose=(docker compose -f compose.yaml -f deploy/restore.compose.yaml -p "$ORCA_RESTORE_PROJECT" --env-file "$ORCA_RESTORE_ENV")
# Refuse any existing project/container/volume. Restore can only create a fresh project.
[[ -z $("${compose[@]}" ps -a -q) ]] && [[ -z $(docker volume ls -q --filter "label=com.docker.compose.project=$ORCA_RESTORE_PROJECT") ]] || {
    echo 'Restore target already exists; choose a fresh isolated project' >&2; exit 1;
}
(cd "$snapshot" && sha256sum -c SHA256SUMS)
"${compose[@]}" up -d --wait db
"${compose[@]}" exec -T db sh -c 'pg_restore --exit-on-error --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$snapshot/db.dump"
"${compose[@]}" run --rm --no-deps -T --entrypoint tar app -C /var/lib/orca-server/files -xf - < "$snapshot/files.tar"
"${compose[@]}" run --rm --no-deps -T --entrypoint tar proxy -C /data -xf - < "$snapshot/tls.tar"
"${compose[@]}" run --rm --no-deps -T --entrypoint alembic app -c /app/alembic.ini upgrade head
"${compose[@]}" run --rm --no-deps -T --entrypoint python app -m orca_server.files.verify
"${compose[@]}" up -d --wait app proxy
echo "Restored and verified isolated project $ORCA_RESTORE_PROJECT"
