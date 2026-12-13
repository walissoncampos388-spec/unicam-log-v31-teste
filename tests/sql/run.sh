#!/bin/sh
# PostgreSQL descartável, sem rede e sem volumes do host.
set -eu
db=$(docker run --rm -d --network none --tmpfs /var/lib/postgresql/data postgres:17-alpine sh -ec '
 umask 077
 head -c 32 /dev/urandom | base64 > /tmp/pass
 export POSTGRES_PASSWORD_FILE=/tmp/pass
 exec docker-entrypoint.sh postgres -c listen_addresses=""')
trap 'docker stop "$db" >/dev/null' EXIT
sql() { docker exec -i "$db" psql -X -q -U postgres -v ON_ERROR_STOP=1 "$@"; }
for i in $(seq 1 45); do
  if docker exec "$db" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres' >/dev/null; then break; fi
  sleep 1
done
sql <<'SQL'
create role authenticated;
create role anon;
create schema auth;
create table auth.users (id uuid primary key);
create function auth.uid() returns uuid language sql stable as
$$select nullif(current_setting('test.uid',true),'')::uuid$$;
grant usage on schema auth to authenticated;
SQL
sql < supabase/proposed/002_lab.sql
sql < supabase/proposed/003_quote_drafts.sql
sql < tests/sql/access.sql
echo "OK: políticas, acesso direto, revisões, histórico e arquivamento"
# Duas conexões independentes com a mesma revisão esperada.
create_lab='{"step":"cotacao","fields":{}}'
race() {
 sql -At <<SQL
set role authenticated;
set test.uid='00000000-0000-0000-0000-000000000002';
select coalesce(write_quote_draft('save','aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',$1,'$create_lab')->>'revision','conflict');
SQL
}
test "$(race 0)" = 1
out=$(mktemp -d)
race 1 > "$out/a" &
pid=$!
race 1 > "$out/b"
wait "$pid"
test "$(sort "$out/a" "$out/b")" = "$(printf '2\nconflict')"
echo "OK: duas conexões, uma gravação e um conflito"
