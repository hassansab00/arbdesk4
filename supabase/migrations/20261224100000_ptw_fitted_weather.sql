-- ===========================================================================
-- POLYTHERM FITTED WEATHER INSIDE ARBDESK4 (policy ad4-ptw-d1eve-v1)
--
-- Three append-only records for the weather-only model ported from PolyTherm
-- (engine polytherm-weather-v1.1-station-weights, source pin 296ee12):
--
--   ptw_inputs     the initialized model cycles a city-day was forecast or
--                  trained from: per-family maxima, the 11 IFS features,
--                  every attempted cycle and the packet hashes;
--   ptw_fits       one fitted state per target date: training keys, the
--                  cutoff, the latest label time, exclusions and parameters;
--   ptw_forecasts  one d1_eve forecast per city-day: the full probability
--                  ladder keyed to band ids, the fitted (modal) pick, the raw
--                  0.8 comparator, mu and sigma, or the reason there is none.
--
-- No price, quote or market favourite is stored or read here. Rows are never
-- edited: a mistake is a new policy version. A forecast is refused unless it
-- is written inside the city's own 75-minute d1_eve window and before the
-- target local day starts, so nothing can be backdated or written late.
-- Service role only: PolyTherm-derived values never reach the public key.
-- ===========================================================================

create table if not exists public.ptw_inputs (
  input_id        uuid        primary key default gen_random_uuid(),
  city_key        text        not null,
  target_date     date        not null,
  policy_version  text        not null,
  purpose         text        not null check (purpose in ('forecast', 'training_backfill')),
  cycle_policy    text        not null,
  complete        boolean     not null,
  families        jsonb       not null,
  attempts        jsonb       not null,
  maxima_c        jsonb       not null,
  features        jsonb,
  peak_at         timestamptz,
  source_hashes   jsonb,
  input_sha256    text        not null,
  captured_at     timestamptz not null,
  recorded_at     timestamptz not null default now(),
  unique (city_key, target_date, policy_version, purpose),
  constraint ptw_inputs_complete_has_features check (
    not complete or (jsonb_typeof(features) = 'array' and jsonb_array_length(features) = 11
                     and jsonb_typeof(source_hashes) = 'array' and jsonb_array_length(source_hashes) = 3))
);

create table if not exists public.ptw_fits (
  fit_id                 uuid        primary key default gen_random_uuid(),
  policy_version         text        not null,
  model_version          text        not null,
  fit_for_target         date        not null,
  fit_cutoff             timestamptz not null,
  status                 text        not null check (status in ('fitted', 'refused')),
  refusal                text,
  roster                 text[]      not null,
  row_count              integer     not null,
  date_count             integer     not null,
  cycle_mix              jsonb       not null default '{}'::jsonb,
  training_keys          jsonb       not null,
  exclusions             jsonb       not null default '[]'::jsonb,
  state                  jsonb,
  state_sha256           text,
  latest_label_at        timestamptz,
  engine_manifest_sha256 text        not null,
  recorded_at            timestamptz not null default now(),
  unique (policy_version, fit_for_target),
  constraint ptw_fits_fitted_has_state check (
    (status = 'fitted' and state is not null and state_sha256 is not null and latest_label_at < fit_cutoff)
    or (status = 'refused' and refusal is not null))
);

create table if not exists public.ptw_forecasts (
  forecast_id            uuid        primary key default gen_random_uuid(),
  city_key               text        not null,
  target_date            date        not null,
  checkpoint             text        not null default 'd1_eve' check (checkpoint = 'd1_eve'),
  policy_version         text        not null,
  model_version          text        not null,
  model                  text        not null check (model in ('fitted-weather', 'available-sources-temperature-only', 'missing')),
  station                text,
  market_id              text,
  local_freeze_time      timestamp   not null,
  scheduled_at           timestamptz not null,
  cutoff_at              timestamptz not null,
  frozen_at              timestamptz not null default now(),
  fit_id                 uuid        references public.ptw_fits (fit_id),
  input_id               uuid        references public.ptw_inputs (input_id),
  probs                  jsonb,
  pick_band_id           text,
  pick_prob              numeric,
  raw08_band_id          text,
  raw08_prob             numeric,
  mu_c                   numeric,
  sigma_c                numeric,
  observed_max_c         numeric,
  observation_note       text,
  ladder                 jsonb,
  engine_manifest_sha256 text        not null,
  block_reason           text,
  detail                 jsonb       not null default '{}'::jsonb,
  unique (city_key, target_date, checkpoint, policy_version),
  constraint ptw_forecasts_missing_says_why check (model <> 'missing' or block_reason is not null),
  constraint ptw_forecasts_made_has_ladder check (
    model = 'missing' or (jsonb_typeof(probs) = 'object' and abs(public.ad4_probs_sum(probs) - 1) <= 1e-6
                          and probs ? pick_band_id and pick_prob is not null and jsonb_typeof(ladder) = 'array'
                          and fit_id is not null and input_id is not null))
);

create index if not exists ptw_forecasts_day on public.ptw_forecasts (target_date, city_key);
create index if not exists ptw_inputs_day on public.ptw_inputs (target_date, city_key);

create or replace function arbdesk_private.ptw_forecast_on_time()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  receipt timestamptz := clock_timestamp();
  tz text;
  plan timestamptz;
begin
  select c.timezone into tz from public.cities c where c.city_key = new.city_key;
  if tz is null then
    raise exception 'PTW forecast refused: unknown city clock';
  end if;
  plan := (new.target_date - 1 + time '18:00') at time zone tz;
  if new.local_freeze_time is distinct from (new.target_date - 1 + time '18:00')
     or new.scheduled_at is distinct from plan then
    raise exception 'PTW forecast refused: not the city-local d1_eve freeze';
  end if;
  if receipt < plan or receipt > plan + interval '75 minutes' then
    raise exception 'PTW forecast refused: outside the city-local d1_eve window';
  end if;
  if receipt >= (new.target_date::timestamp at time zone tz) then
    raise exception 'PTW forecast refused: the target local day has started';
  end if;
  if new.cutoff_at > receipt + interval '5 seconds' or new.cutoff_at < plan then
    raise exception 'PTW forecast refused: backdated or future cutoff';
  end if;
  if new.fit_id is not null and exists (
       select 1 from public.ptw_fits f where f.fit_id = new.fit_id and f.fit_cutoff >= new.cutoff_at) then
    raise exception 'PTW forecast refused: the fit is not older than the forecast';
  end if;
  new.frozen_at := receipt;
  return new;
end $$;

drop trigger if exists ptw_forecasts_on_time on public.ptw_forecasts;
create trigger ptw_forecasts_on_time before insert on public.ptw_forecasts
  for each row execute function arbdesk_private.ptw_forecast_on_time();

do $$
declare t text;
begin
  foreach t in array array['ptw_inputs', 'ptw_fits', 'ptw_forecasts'] loop
    execute format('drop trigger if exists %I on public.%I', t || '_immutable', t);
    execute format('create trigger %I before update or delete on public.%I
                    for each row execute function arbdesk_private.immutable_record()', t || '_immutable', t);
    execute format('drop trigger if exists %I on public.%I', t || '_no_truncate', t);
    execute format('create trigger %I before truncate on public.%I
                    for each statement execute function arbdesk_private.immutable_record()', t || '_no_truncate', t);
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from public, anon, authenticated, service_role', t);
    execute format('grant select, insert on public.%I to service_role', t);
  end loop;
end $$;

revoke all on function arbdesk_private.ptw_forecast_on_time() from public, anon, authenticated;

comment on table public.ptw_forecasts is
  'PolyTherm fitted weather-only d1_eve forecasts made inside ArbDesk4 (ad4-ptw-d1eve-v1). One immutable row per city-day: the full ladder, fitted pick and raw 0.8 comparator, or why there is none. Never a price input.';
