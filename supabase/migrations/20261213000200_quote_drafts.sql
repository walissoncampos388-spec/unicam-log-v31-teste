-- Persistência exclusiva de homologação.
create table public.quote_drafts (
 id uuid primary key, owner_id uuid not null references auth.users(id),
 revision bigint not null default 1 check (revision>0),
 updated_at timestamptz not null default clock_timestamp(),
 archived_at timestamptz, operation_id uuid unique references public.historico(operacao_id),
 payload jsonb not null check (
   jsonb_typeof(payload)='object' and payload ? 'fields' and jsonb_typeof(payload->'fields')='object'
   and (payload->>'step' in ('pedido','cotacao')) is true and octet_length(payload::text)<=1048576
 )
);
create index quote_draft_owner on public.quote_drafts(owner_id,updated_at desc);
alter table public.quote_drafts enable row level security;
alter table public.quote_drafts force row level security;
revoke all on public.quote_drafts from public, anon, authenticated;
grant select on public.quote_drafts to authenticated;
create policy own_active on public.quote_drafts for select to authenticated using (
 owner_id=(select auth.uid()) and exists (
 select 1 from public.profiles where id=(select auth.uid()) and ativo
 and cargo in ('administrador','logistica','vendedor'))
);

-- Parâmetros do laboratório controlados pelo operador, nunca pelo cliente RPC.
create table public.draft_settings (
 singleton boolean primary key default true check(singleton),
 max_active int not null default 10 check(max_active between 1 and 10),
 ttl_seconds int not null default 1800 check(ttl_seconds>0),
 auto_archive boolean not null default true
);
alter table public.draft_settings enable row level security;
insert into public.draft_settings default values;
revoke all on public.draft_settings from public, anon, authenticated;

-- Único caminho de escrita. Definer exige validação explícita de identidade e escopo.
create function public.write_quote_draft(
 action_name text, draft_id uuid, expected_revision bigint, body jsonb default null
) returns jsonb language plpgsql security definer set search_path='' as $$
declare
 actor uuid := auth.uid();
 d public.quote_drafts;
 cfg public.draft_settings;
 label text;
 deadline timestamptz;
 op uuid;
begin
 if actor is null or (auth.jwt()->>'is_anonymous')::boolean is true then raise insufficient_privilege; end if;
 select nome into label from public.profiles where id=actor and ativo
   and cargo in ('administrador','logistica','vendedor') for share;
 if not found then raise insufficient_privilege; end if;
 select * into strict cfg from public.draft_settings;
 if action_name='save' and expected_revision=0 then
   perform pg_advisory_xact_lock(hashtextextended(actor::text, 0));
   if (select count(*) from public.quote_drafts where owner_id=actor and archived_at is null)>=cfg.max_active
     then raise exception 'draft_limit' using errcode='P0002'; end if;
   insert into public.quote_drafts(id,owner_id,payload) values(draft_id,actor,body)
     on conflict do nothing returning * into d;
   if not found then return null; end if;
 else
   select * into d from public.quote_drafts where id=draft_id and owner_id=actor
     and revision=expected_revision and archived_at is null for update;
   if not found then return null; end if;
   if action_name='discard' then
     delete from public.quote_drafts where id=d.id and owner_id=actor;
     return 'true'::jsonb;
   elsif action_name='save' then
     update public.quote_drafts set payload=body,operation_id=null,revision=revision+1,updated_at=clock_timestamp()
       where id=d.id and owner_id=actor returning * into d;
   elsif action_name='finish' then
     deadline := least(to_timestamp((d.payload#>>'{result,time}')::double precision)
                      + make_interval(secs=>cfg.ttl_seconds),
                      to_timestamp((d.payload#>>'{result,expires}')::double precision));
     if d.operation_id is not null or d.payload->>'step'<>'cotacao'
        or (d.payload#>'{result,inputs}' = d.payload->'summary') is not true
        or d.payload#>>'{result,expires}' is null
        or (to_timestamp((d.payload#>>'{result,time}')::double precision)<=clock_timestamp()
            and clock_timestamp()<deadline) is not true
        or (body->>'Cotação' = d.payload#>>'{result,message}') is not true
        then raise exception 'invalid_quote'; end if;
     op := gen_random_uuid();
     insert into public.historico(operacao_id,usuario_id,tipo,destino,pecas,volumes,peso_kg,dados)
       values(op,actor,'cotacao',body->>'Destino',(body->>'Peças')::int,(body->>'Volumes')::int,
              (body->>'Peso kg')::numeric,body || jsonb_build_object('Funcionário',label));
     update public.quote_drafts set operation_id=op, revision=revision+1, updated_at=clock_timestamp(),
       archived_at=case when cfg.auto_archive then clock_timestamp() end
       where id=d.id and owner_id=actor returning * into d;
   else raise invalid_parameter_value;
   end if;
 end if;
 return jsonb_build_object('id',d.id,'revision',d.revision,'updated_at',d.updated_at,
                           'operation',d.operation_id,'archived',d.archived_at is not null);
end;
$$;
revoke all on function public.write_quote_draft(text,uuid,bigint,jsonb) from public,anon,authenticated;
grant execute on function public.write_quote_draft(text,uuid,bigint,jsonb) to authenticated;
