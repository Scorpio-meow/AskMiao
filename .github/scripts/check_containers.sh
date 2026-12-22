#!/bin/bash
set -euo pipefail
scripts="$(cd "$(dirname "$0")" && pwd)"
cd "$scripts/../../deploy"
web_port="$(sed -n 's/^WEB_PORT=//p' .env | tail -1)"
: "${web_port:?WEB_PORT is missing in deploy/.env}"
fail() {
  echo "FAILED: $*" >&2
  exit 1
}
status_of() {
  docker compose exec -T "$1" cat /proc/1/status | sed -n "s/^$2:[[:space:]]*//p"
}
for service in postgres backend searxng web; do
  [ "$(status_of "$service" NoNewPrivs)" = 1 ] || fail "$service can gain new privileges"
done
[ "$(docker compose exec -T backend id -u)" = 1000 ] || fail "backend runs as another account"
for set in CapInh CapPrm CapEff CapBnd CapAmb; do
  [ "$(status_of backend $set)" = 0000000000000000 ] || fail "backend still has capabilities in $set"
done
for name in POSTGRES_PASSWORD POSTGRES_APP_USER POSTGRES_APP_PASSWORD SEARXNG_SECRET; do
  [ -z "$(docker compose exec -T backend printenv "$name")" ] || fail "backend receives $name"
done
echo "ok: container privileges and secrets"
docker compose exec -T web nginx -t
marker="query-value-$$"
status() {
  curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:$web_port$1"
}
[ "$(status "/?q=$marker")" = 200 ] || fail "the web page is not served"
[ "$(status "/api/auth/me?token=$marker")" = 401 ] || fail "nginx does not reach the backend"
sleep 1
logs="$(docker compose logs --no-color web backend)"
grep -q 'GET /api/auth/me HTTP' <<< "$logs" || fail "nginx does not log requests"
if grep -q "$marker" <<< "$logs"; then
  fail "query values are logged"
fi
echo "ok: nginx configuration and logs"
docker compose exec -T backend python - < "$scripts/check_parsing.py"