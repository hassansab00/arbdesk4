-- ===========================================================================
-- PTW: A CITY'S WEATHER CYCLES CAN ALSO BE SAVED BEFORE ITS FREEZE
--
-- 22-26 Dec: 6 to 18 cities a day had no PolyTherm forecast because
-- Open-Meteo left the hour's requests unanswered. `ptw_run.py ahead` now asks
-- for the same cycles in the hourly runs before the freeze and saves them as
-- purpose 'forecast_ahead'; `infer` uses that row only when its own request
-- at the freeze lacks a model family. captured_at says when they were fetched
-- and the forecast's input_id names the row that was used.
--
-- An ahead row that lacked a family may be followed by a fuller one, as the
-- next attempt, under the rules a training backfill already has.
-- ===========================================================================

do $$
declare c record;
begin
  for c in select conname from pg_constraint
           where conrelid = 'public.ptw_inputs'::regclass and contype = 'c'
             and pg_get_constraintdef(oid) like '%training_backfill%' loop
    execute format('alter table public.ptw_inputs drop constraint %I', c.conname);
  end loop;
  alter table public.ptw_inputs add constraint ptw_inputs_purpose_check
    check (purpose in ('forecast', 'forecast_ahead', 'training_backfill'));
end $$;

create or replace function arbdesk_private.ptw_input_retry() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.attempt > 1 then
    if new.purpose not in ('training_backfill', 'forecast_ahead') then
      raise exception 'PTW input refused: a forecast input is not retried';
    end if;
    if not exists (select 1 from public.ptw_inputs p
                   where p.city_key = new.city_key and p.target_date = new.target_date
                     and p.policy_version = new.policy_version and p.purpose = new.purpose
                     and p.attempt = new.attempt - 1 and not p.complete) then
      raise exception 'PTW input refused: a retry follows an incomplete attempt';
    end if;
    if exists (select 1 from public.ptw_inputs p
               where p.city_key = new.city_key and p.target_date = new.target_date
                 and p.policy_version = new.policy_version and p.purpose = new.purpose and p.complete) then
      raise exception 'PTW input refused: the city-day already has a complete input';
    end if;
  end if;
  return new;
end $$;

revoke all on function arbdesk_private.ptw_input_retry() from public, anon, authenticated;
