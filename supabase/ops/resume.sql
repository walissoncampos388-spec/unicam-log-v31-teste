-- Reabrir somente após revisão da causa e das políticas do laboratório.
begin;
grant select on public.profiles, public.historico, public.quote_drafts to authenticated;
grant execute on function public.write_quote_draft(text,uuid,bigint,jsonb) to authenticated;
commit;
