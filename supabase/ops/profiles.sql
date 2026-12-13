-- Executar uma vez como operador, após criar as seis contas sintéticas pelo Auth.
-- Sem convites externos, sem criação de credenciais e sem alterar perfis existentes.
begin;
do $$
declare
 n integer;
begin
 with roster(email,nome,cargo,ativo) as (values
 ('admin@example.invalid','Admin Teste','administrador',true),
 ('venda.a@example.invalid','Vendas A','vendedor',true),
 ('venda.b@example.invalid','Vendas B','vendedor',true),
 ('logistica@example.invalid','Logística Teste','logistica',true),
 ('financeiro@example.invalid','Financeiro Teste','financeiro',true),
 ('inativo@example.invalid','Inativo Teste','vendedor',false)
 )
 insert into public.profiles(id,nome,cargo,ativo)
 select u.id,r.nome,r.cargo,r.ativo from roster r join auth.users u on lower(u.email)=r.email
 where u.email_confirmed_at is not null and not u.is_anonymous and u.deleted_at is null;
 get diagnostics n=row_count;
 if n<>6 then raise exception 'Esperadas seis contas de laboratório confirmadas. Lote revertido.'; end if;
end $$;
commit;
