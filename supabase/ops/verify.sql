-- Validação de catálogo somente leitura. Falhar caso as permissões efetivas divirjam.
begin read only;
do $$
declare
 t text;
 r text;
 fn regprocedure := 'public.write_quote_draft(text,uuid,bigint,jsonb)'::regprocedure;
begin
 foreach t in array array['public.profiles','public.historico','public.quote_drafts','public.draft_settings'] loop
   if not (select relrowsecurity from pg_class where oid=t::regclass) then raise exception 'RLS ausente em %', t; end if;
   foreach r in array array['anon','authenticated'] loop
     if has_table_privilege(r,t,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
        or has_any_column_privilege(r,t,'INSERT,UPDATE,REFERENCES')
        or has_any_column_privilege(r,t,'SELECT') <> (r='authenticated' and t<>'public.draft_settings')
        then raise exception 'Permissão inesperada em % para %', t,r; end if;
   end loop;
   if (select count(*) from pg_policy where polrelid=t::regclass) <>
     (case when t='public.draft_settings' then 0 else 1 end)
     then raise exception 'Revisar políticas de %', t; end if;
 end loop;
 if has_function_privilege('anon',fn,'EXECUTE') or not has_function_privilege('authenticated',fn,'EXECUTE')
    or not (select prosecdef from pg_proc where oid=fn)
    then raise exception 'Revisar permissões da RPC'; end if;
end $$;
rollback;
