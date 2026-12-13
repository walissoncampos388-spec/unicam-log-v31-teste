-- Contenção reversível mediante autorização, sem apagar registros ou histórico.
begin;
revoke execute on function public.write_quote_draft(text,uuid,bigint,jsonb) from authenticated;
revoke select on public.profiles, public.historico, public.quote_drafts from authenticated;
commit;
