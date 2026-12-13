-- Laboratório vazio. Sem usuários, senhas ou dados comerciais.
grant usage on schema public to authenticated;
create table public.profiles (
 id uuid primary key references auth.users(id), nome text not null,
 cargo text not null check(cargo in ('administrador','logistica','vendedor','financeiro')),
 ativo boolean not null default false
);
create table public.historico (
 operacao_id uuid primary key, usuario_id uuid not null references auth.users(id),
 criado_em timestamptz not null default now(), tipo text not null, destino text not null,
 pecas int not null, volumes int not null, peso_kg numeric not null, dados jsonb not null
);
alter table public.profiles enable row level security;
alter table public.historico enable row level security;
revoke all on public.profiles, public.historico from public, anon, authenticated;
grant select on public.profiles, public.historico to authenticated;
create policy self_profile on public.profiles for select to authenticated using(id = (select auth.uid()) and ativo and coalesce((auth.jwt()->>'is_anonymous')::boolean,false) is false);
create policy own_history on public.historico for select to authenticated using (
 usuario_id = (select auth.uid()) and exists (select 1 from public.profiles where id=auth.uid() and ativo)
);
