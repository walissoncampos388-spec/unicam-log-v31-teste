#!/bin/sh
# PostgreSQL descartável, sem rede e sem volumes do host.
set -eu
db=$(docker run --rm -d --network none --tmpfs /var/lib/postgresql/data postgres:17-bookworm sh -ec '
 umask 077
 head -c 32 /dev/urandom | base64 > /tmp/pass
 export POSTGRES_PASSWORD_FILE=/tmp/pass
 exec docker-entrypoint.sh postgres -c listen_addresses=127.0.0.1')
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
create table auth.users (id uuid primary key, email text, email_confirmed_at timestamptz default now(),
 is_anonymous boolean default false, deleted_at timestamptz);
create function auth.jwt() returns jsonb language sql stable as
$$select jsonb_build_object('is_anonymous',coalesce(current_setting('test.anonymous',true),'false')::boolean)$$;
create function auth.uid() returns uuid language sql stable as
$$select nullif(current_setting('test.uid',true),'')::uuid$$;
grant usage on schema auth to authenticated;
SQL
if [ -n "${SUPABASE_BIN_DIR:-}" ]; then
  docker cp "$SUPABASE_BIN_DIR" "$db:/tmp/cli"
  docker exec "$db" mkdir /tmp/supabase
  docker cp supabase/config.toml "$db:/tmp/supabase/"
  docker cp supabase/migrations "$db:/tmp/supabase/"
  docker exec -w /tmp "$db" sh -ec '
    export PGPASSWORD="$(cat /tmp/pass)"
    url="postgresql://postgres@127.0.0.1:5432/postgres?sslmode=disable"
    /tmp/cli/supabase db push --db-url "$url" --dry-run --skip-vault
    /tmp/cli/supabase db push --db-url "$url" --yes --skip-vault
    /tmp/cli/supabase migration list --db-url "$url"
  '
else
  for file in supabase/migrations/*.sql; do sql -1 < "$file"; done
fi
sql < supabase/ops/verify.sql
sql <<'SQL'
insert into auth.users(id,email)
select ('00000000-0000-0000-0000-00000000000'||i)::uuid, n||'@example.invalid'
from unnest(array['venda.a','venda.b','financeiro','inativo','admin','logistica','semperfil']) with ordinality as a(n,i);
SQL
sql < supabase/ops/profiles.sql
sql < tests/sql/permissions.sql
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
sql < supabase/ops/pause.sql
sql <<'SQL'
do $$begin
 assert not has_table_privilege('authenticated','public.quote_drafts','select');
 assert not has_function_privilege('authenticated','public.write_quote_draft(text,uuid,bigint,jsonb)','execute');
 assert (select count(*) from public.historico)=1;
end$$;
SQL
sql < supabase/ops/resume.sql
sql < supabase/ops/verify.sql
echo "OK: contenção e reabertura, histórico preservado"
