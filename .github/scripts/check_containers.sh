#!/bin/bash
set -euo pipefail
scripts="$(cd "$(dirname "$0")" && pwd)"
cd "$scripts/../../deploy"
web_port="$(sed -n 's/^WEB_PORT=//p' .env | tail -1)"
: "${web_port:?WEB_PORT is missing in deploy/.env}"
web_port="${web_port##*:}"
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
for service in postgres backend searxng web; do
  size="$(docker inspect -f '{{index .HostConfig.LogConfig.Config "max-size"}}' "$(docker compose ps -q "$service")")"
  [ "$size" = 10m ] || fail "the logs of $service have no size limit"
done
echo "ok: container log limits"
stored="stored-value-$$"
errors="$(docker compose exec -T -e STORED="$stored" backend python - <<'PY' 2>&1
import os
import traceback
from sqlalchemy import text
from app.models.database import engine
for query in ("SELECT * FROM no_such_table WHERE v = :v", "SELECT CAST(:v AS INTEGER)"):
    try:
        with engine.connect() as connection:
            connection.execute(text(query), {"v": os.environ["STORED"]})
    except Exception:
        traceback.print_exc()
PY
)"
grep -q no_such_table <<< "$errors" && grep -q 22P02 <<< "$errors" || fail "the database errors were not provoked"
grep -q "$stored" <<< "$errors" && fail "database errors in the backend repeat stored values"
docker compose logs --no-color postgres | grep -q no_such_table || fail "postgres does not log errors"
docker compose logs --no-color postgres | grep "no_such_table" | grep -q "$stored" && fail "postgres logs statements with stored values"
echo "ok: stored values stay out of database errors"
docker compose exec -T web nginx -t
marker="query-value-$$"
status() {
  curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:$web_port$1"
}
[ "$(status "/?q=$marker")" = 200 ] || fail "the web page is not served"
[ "$(status "/api/auth/me?token=$marker")" = 401 ] || fail "nginx does not reach the backend"
forwarded=203.0.113.7
curl -sS -o /dev/null -H "X-Forwarded-For: $forwarded" "http://127.0.0.1:$web_port/api/auth/me"
answer_before_body() {
  exec 3<> "/dev/tcp/127.0.0.1/$web_port"
  printf 'POST %s HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 3145728\r\n\r\n' "$1" >&3
  local line=
  IFS= read -r -t 10 line <&3 || true
  exec 3>&-
  echo "$line"
}
[[ "$(answer_before_body /api/chat/send)" == *" 401 "* ]] || fail "a large upload without a token is not refused before its body"
[[ "$(answer_before_body /api/auth/login)" == *" 413 "* ]] || fail "nginx accepts a large body outside the upload routes"
sleep 1
logs="$(docker compose logs --no-color web backend)"
grep -q 'GET /api/auth/me HTTP' <<< "$logs" || fail "nginx does not log requests"
if grep -q "$marker" <<< "$logs"; then
  fail "query values are logged"
fi
front_proxy="$(docker compose exec -T web printenv FRONT_PROXY_IP || true)"
gateway="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}' "$(docker compose ps -q web)")"
web_logs="$(docker compose logs --no-color web)"
if [ "$front_proxy" = "$gateway" ]; then
  grep -q "$forwarded" <<< "$web_logs" || fail "the client address from the front proxy is ignored"
elif grep -q "$forwarded" <<< "$web_logs"; then
  fail "a client can choose its own address"
fi
echo "ok: nginx configuration and logs"
docker compose exec -T backend python - < "$scripts/check_parsing.py"