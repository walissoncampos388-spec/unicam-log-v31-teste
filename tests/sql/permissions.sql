set role authenticated;
set test.uid='00000000-0000-0000-0000-000000000007';
do $$
begin
 assert not exists(select from profiles);
 begin
   perform write_quote_draft('save',gen_random_uuid(),0,'{}');
   raise exception 'sem perfil autorizado';
 exception when insufficient_privilege then null; end;
end$$;
set test.uid='00000000-0000-0000-0000-000000000001';
set test.anonymous='true';
do $$
begin
 assert not exists(select from profiles);
 begin
   perform write_quote_draft('save',gen_random_uuid(),0,'{}');
   raise exception 'sessão anônima autorizada';
 exception when insufficient_privilege then null; end;
end$$;
set test.anonymous='false';
do $$
begin
 assert (select count(*) from profiles)=1;
 begin
   update profiles set cargo='administrador';
   raise exception 'autopromoção permitida';
 exception when insufficient_privilege then null; end;
 begin
   update draft_settings set max_active=1;
   raise exception 'edição de parâmetros permitida';
 exception when insufficient_privilege then null; end;
end$$;
