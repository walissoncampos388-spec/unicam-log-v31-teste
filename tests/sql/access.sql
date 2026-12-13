insert into auth.users select ('00000000-0000-0000-0000-00000000000'||i)::uuid from generate_series(1,6) i;
insert into public.profiles select id,'Teste',case right(id::text,1)
 when '3' then 'financeiro' when '5' then 'administrador' when '6' then 'logistica'
 else 'vendedor' end, right(id::text,1)<>'4' from auth.users;
set role authenticated;
set test.uid='00000000-0000-0000-0000-000000000001';
do $$
declare
 k uuid:=gen_random_uuid();
 b jsonb:='{"step":"cotacao","fields":{},"summary":[],"result":{"inputs":[],"message":"Teste","time":1,"expires":2}}';
 h jsonb:='{"Cotação":"Teste","Destino":"Teste","Peças":1,"Volumes":1,"Peso kg":1}';
 i integer;
begin
 assert write_quote_draft('save',k,0,b)->>'revision'='1';
 assert write_quote_draft('save',k,0,b) is null;
 for i in 2..6 loop
   perform set_config('test.uid','00000000-0000-0000-0000-00000000000'||i,false);
   assert not exists(select from quote_drafts where id=k);
   begin
     update quote_drafts set payload=b where id=k;
     raise exception 'alteração direta permitida';
   exception when insufficient_privilege then null; end;
   begin
     delete from quote_drafts where id=k;
     raise exception 'exclusão direta permitida';
   exception when insufficient_privilege then null; end;
   begin
     assert write_quote_draft('save',k,1,b) is null;
     assert write_quote_draft('discard',k,1) is null;
     assert write_quote_draft('finish',k,1,h) is null;
     assert write_quote_draft('save',gen_random_uuid(),0,b)->>'revision'='1';
     assert i not in (3,4);
   exception when insufficient_privilege then assert i in (3,4); end;
 end loop;
 perform set_config('test.uid','00000000-0000-0000-0000-000000000001',false);
 assert write_quote_draft('save',k,1,b)->>'revision'='2';
 assert write_quote_draft('discard',k,1) is null;
 assert write_quote_draft('save',k,1,b) is null;
 begin
   perform write_quote_draft('finish',k,2,h);
   raise exception 'tarifa vencida aceita';
 exception when raise_exception then assert sqlerrm='invalid_quote'; end;
 assert not exists(select from historico);
 b:=jsonb_set(b,'{result,time}',to_jsonb(extract(epoch from now())));
 b:=jsonb_set(b,'{result,expires}',to_jsonb(extract(epoch from now())+60));
 assert write_quote_draft('save',k,2,b)->>'revision'='3';
 begin
   perform write_quote_draft('finish',k,3,h-'Destino');
   raise exception 'histórico incompleto aceito';
 exception when not_null_violation then null; end;
 assert not exists(select from historico);
 assert (select archived_at is null and revision=3 from quote_drafts where id=k);
 assert write_quote_draft('finish',k,3,h)->>'archived'='true';
 assert write_quote_draft('finish',k,3,h) is null;
 assert (select count(*) from historico)=1;
 assert (select archived_at is not null from quote_drafts where id=k);
 for i in 1..10 loop
   perform write_quote_draft('save',gen_random_uuid(),0,b);
 end loop;
 begin
   perform write_quote_draft('save',gen_random_uuid(),0,b);
   raise exception 'limite ignorado';
 exception when no_data_found then assert sqlerrm='draft_limit'; end;
end $$;
reset role;
set role anon;
do $$begin
 begin perform count(*) from quote_drafts; raise exception 'acesso anônimo';
 exception when insufficient_privilege then null; end;
end$$;
