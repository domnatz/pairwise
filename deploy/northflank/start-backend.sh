#!/usr/bin/env bash
set -euo pipefail

: "${PAIRWISE_DATABASE_URL:?Set the private PostgreSQL URL using postgresql+psycopg://}"
: "${PAIRWISE_PUBLIC_ORIGIN:?Set the public HTTPS origin of the web service}"

export PAIRWISE_REDIS_URL=redis://127.0.0.1:6379/0
export PAIRWISE_STORAGE=/data/pairwise/uploads
export PAIRWISE_SECURE_COOKIE=true
umask 077

data_dir=/data/pairwise
if ! mountpoint -q "$data_dir"; then
    echo "Attach the persistent backend volume at $data_dir." >&2
    exit 1
fi
group_id="$(id -g pairwise)"
app_home=/home/pairwise
install -d -m 0700 -o pairwise -g "$group_id" "$app_home" "$PAIRWISE_STORAGE" "$data_dir/redis"
# libpq uses HOME to look for optional PostgreSQL client certificates.
run_as_pairwise=(setpriv --reuid=pairwise --regid="$group_id" --init-groups env "HOME=$app_home")

# Apply migrations before starting the API and worker on the single backend replica.
"${run_as_pairwise[@]}" alembic upgrade head

children=()
cleanup() {
    if (( ${#children[@]} )); then
        kill -TERM "${children[@]}" 2>/dev/null || true
        wait || true
    fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

"${run_as_pairwise[@]}" redis-server \
    --bind 127.0.0.1 --protected-mode yes --dir "$data_dir/redis" \
    --appendonly yes --maxmemory 16mb --maxmemory-policy noeviction &
children+=("$!")

for attempt in {1..10}; do
    if redis-cli -h 127.0.0.1 ping 2>/dev/null | grep -qx PONG; then
        break
    fi
    if (( attempt == 10 )) || ! kill -0 "${children[0]}" 2>/dev/null; then
        echo 'Redis did not become ready.' >&2
        exit 1
    fi
    sleep 1
done

"${run_as_pairwise[@]}" uvicorn pairwise.main:app \
    --host 0.0.0.0 --port 8000 --no-access-log &
children+=("$!")
"${run_as_pairwise[@]}" celery -A pairwise.jobs.tasks worker \
    --pool=solo --beat --schedule "$data_dir/redis/celerybeat-schedule" --loglevel=INFO &
children+=("$!")

status=0
wait -n "${children[@]}" || status=$?
echo "A backend process exited with status $status." >&2
exit "$(( status == 0 ? 1 : status ))"
