-- ===========================================================================
-- PTW: A REFUSED REQUEST OR A REFUSED FIT CAN BE TRIED AGAIN, AS A NEW ROW
--
-- ptw_inputs and ptw_fits were unique per key (city-day-purpose, and target),
-- so the first answer was final. On 20 Dec the hourly catch-up was refused
-- by Open-Meteo ("Daily API request limit exceeded", and read timeouts) and
-- saved those station-days as incomplete: each one then counted as done and
-- was never asked again. A refused fit (too little history at 00:36Z) also
-- held for the whole day, though inputs kept arriving every hour.
--
-- Rows stay immutable. A retry is a new row with the next `attempt`:
--   * an input retry follows an incomplete attempt of the same key, at most
--     4 attempts (the runner retries only refusals it classes as transient:
--     timeouts, connection errors, rate limits; a cycle the API answered but
--     could not serve stays final);
--   * a fit retry follows a refused attempt for the same target, never a
--     fitted one, at most 24 attempts, each with a later cutoff.
-- Readers take the complete input / the fitted state; earlier attempts stay
-- readable as the record of what was refused.
-- ===========================================================================

alter table public.ptw_inputs add column if not exists attempt smallint not null default 1;
alter table public.ptw_fits   add column if not exists attempt smallint not null default 1;

do $$
declare c record;
begin
  -- The original unnamed unique keys, found by their columns, are replaced by
  -- the same keys plus attempt.
  for c in
    select con.conname, rel.relname
    from pg_constraint con join pg_class rel on rel.oid = con.conrelid
    join pg_namespace n on n.oid = rel.relnamespace
    where n.nspname = 'public' and con.contype = 'u'
      and ((rel.relname = 'ptw_inputs' and (select array_agg(a.attname::text order by a.attname)
              from unnest(con.conkey) k join pg_attribute a on a.attrelid = rel.oid and a.attnum = k)
              = array['city_key', 'policy_version', 'purpose', 'target_date'])
        or (rel.relname = 'ptw_fits' and (select array_agg(a.attname::text order by a.attname)
              from unnest(con.conkey) k join pg_attribute a on a.attrelid = rel.oid and a.attnum = k)
              = array['fit_for_target', 'policy_version']))
  loop
    execute format('alter table public.%I drop constraint %I', c.relname, c.conname);
  end loop;
end $$;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'ptw_inputs_key_attempt') then
    alter table public.ptw_inputs add constraint ptw_inputs_key_attempt
      unique (city_key, target_date, policy_version, purpose, attempt);
  end if;
  if not exists (select 1 from pg_constraint where conname = 'ptw_inputs_attempt_bounds') then
    alter table public.ptw_inputs add constraint ptw_inputs_attempt_bounds check (attempt between 1 and 4);
  end if;
  if not exists (select 1 from pg_constraint where conname = 'ptw_fits_target_attempt') then
    alter table public.ptw_fits add constraint ptw_fits_target_attempt
      unique (policy_version, fit_for_target, attempt);
  end if;
  if not exists (select 1 from pg_constraint where conname = 'ptw_fits_attempt_bounds') then
    alter table public.ptw_fits add constraint ptw_fits_attempt_bounds check (attempt between 1 and 24);
  end if;
end $$;

create or replace function arbdesk_private.ptw_input_retry() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.attempt > 1 then
    if new.purpose <> 'training_backfill' then
      raise exception 'PTW input refused: only a training backfill is retried';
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

drop trigger if exists ptw_inputs_retry on public.ptw_inputs;
create trigger ptw_inputs_retry before insert on public.ptw_inputs
  for each row execute function arbdesk_private.ptw_input_retry();

create or replace function arbdesk_private.ptw_fit_retry() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.attempt > 1 then
    if not exists (select 1 from public.ptw_fits f
                   where f.policy_version = new.policy_version and f.fit_for_target = new.fit_for_target
                     and f.attempt = new.attempt - 1 and f.status = 'refused'
                     and f.fit_cutoff < new.fit_cutoff) then
      raise exception 'PTW fit refused: a retry follows an earlier refused attempt';
    end if;
    if exists (select 1 from public.ptw_fits f
               where f.policy_version = new.policy_version and f.fit_for_target = new.fit_for_target
                 and f.status = 'fitted') then
      raise exception 'PTW fit refused: the target already has a fitted state';
    end if;
  end if;
  return new;
end $$;

drop trigger if exists ptw_fits_retry on public.ptw_fits;
create trigger ptw_fits_retry before insert on public.ptw_fits
  for each row execute function arbdesk_private.ptw_fit_retry();

revoke all on function arbdesk_private.ptw_input_retry() from public, anon, authenticated;
revoke all on function arbdesk_private.ptw_fit_retry() from public, anon, authenticated;
