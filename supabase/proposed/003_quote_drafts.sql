-- Proposta para homologação independente. Fora de migrations para impedir aplicação automática.
begin;

create table public.quote_drafts (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
    revision bigint not null default 1 check (revision > 0),
    updated_at timestamptz not null default now(),
    payload jsonb not null check (
        jsonb_typeof(payload) = 'object'
        and payload ? 'fields' and jsonb_typeof(payload->'fields') = 'object'
        and payload ? 'step' and (payload->>'step' in ('pedido','cotacao')) is true
        and octet_length(payload::text) <= 1048576
    )
);
create index quote_drafts_owner_updated on public.quote_drafts(owner_id, updated_at desc);
alter table public.quote_drafts enable row level security;
alter table public.quote_drafts force row level security;
revoke all on public.quote_drafts from public, anon, authenticated;
grant select on public.quote_drafts to authenticated;
grant insert (payload), update (payload, revision) on public.quote_drafts to authenticated;

create policy own_active_drafts on public.quote_drafts for all to authenticated
using (
    owner_id = (select auth.uid()) and exists (
        select 1 from public.profiles p where p.id = (select auth.uid())
        and p.ativo and p.cargo in ('administrador','vendedor','logistica')
    )
)
with check (
    owner_id = (select auth.uid()) and exists (
        select 1 from public.profiles p where p.id = (select auth.uid())
        and p.ativo and p.cargo in ('administrador','vendedor','logistica')
    )
);

-- Ajustar o limite junto com UNICAM_DRAFT_LIMIT na homologação.
create function public.guard_quote_draft() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
    if tg_op = 'INSERT' then
        perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(new.owner_id::text, 0));
        if (select count(*) from public.quote_drafts where owner_id = new.owner_id) >= 5 then
            raise exception 'Limite de rascunhos atingido';
        end if;
    elsif new.revision <> old.revision + 1 then
        raise exception 'Conflito de revisão';
    end if;
    new.updated_at := pg_catalog.clock_timestamp();
    return new;
end;
$$;
revoke all on function public.guard_quote_draft() from public, anon, authenticated;
create trigger quote_draft_version before insert or update on public.quote_drafts
for each row execute function public.guard_quote_draft();

-- Não conceder DELETE direto. Validar identidade, perfil e revisão também na RPC.
create function public.discard_quote_draft(draft_id uuid, expected_revision bigint)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
    delete from public.quote_drafts d
    where d.id = draft_id and d.revision = expected_revision and d.owner_id = auth.uid()
    and exists (select 1 from public.profiles p where p.id = auth.uid()
        and p.ativo and p.cargo in ('administrador','vendedor','logistica'));
    return found;
end;
$$;
revoke all on function public.discard_quote_draft(uuid,bigint) from public, anon, authenticated;
grant execute on function public.discard_quote_draft(uuid,bigint) to authenticated;
commit;
