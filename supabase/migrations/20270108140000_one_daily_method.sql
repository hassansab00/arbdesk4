-- ===========================================================================
-- The one daily method (one-method-v1). Hassan, 31 Dec: "Add it to
-- FreezeLedger", then "add the extras, limit to max 10 ... mark". Called
-- SmartPicks on the page. A paper list of its own, YES or NO, beside the other picks
-- (scripts/freeze_ledger/one_method.py).
--
--   one_method_fits          the correction's weights after each settled date.
--                            Its first row is fitted on the private archive and
--                            seeded when this is applied, not written here: this
--                            file is public. Without one, no pick is made.
--   one_method_picks         one per city and trade date, ten a date at most,
--                            five of them extras; $5 at most, 50c to 90c a share after fees.
--   one_method_settlements   one per pick, from the venue's winning token.
--   v_one_method_book        each pick with its settlement.
--
-- The tick's timeout is 25 minutes with this step, so the watchdog's bound
-- goes from 34 to 35. Append-only and service-only. Re-runnable.
-- ===========================================================================

create table if not exists public.one_method_fits (
  fit_id          uuid        primary key default gen_random_uuid(),
  policy_version  text        not null check (policy_version = 'one-method-v1'),
  through         date        not null,
  learned         integer     not null check (learned >= 0),
  state           jsonb       not null check (jsonb_typeof(state -> 'w') = 'array'),
  fitted_at       timestamptz not null default clock_timestamp(),
  unique (policy_version, through)
);

create table if not exists public.one_method_picks (
  pick_id          uuid        primary key default gen_random_uuid(),
  policy_version   text        not null check (policy_version = 'one-method-v1'),
  target_date      date        not null check (target_date >= date '2027-01-01'),
  city_key         text        not null,
  station          text,
  market_id        text        not null,
  band_id          text        not null,
  bucket           text,
  side             text        not null check (side in ('YES', 'NO')),
  tier             text        not null check (tier in ('strong', 'extra')),
  token_id         text        not null,
  checkpoint_id    text        not null,
  call_decided_at  timestamptz not null,
  fit_id           uuid        not null references public.one_method_fits (fit_id),
  win_chance       numeric     not null check (win_chance > 0.5 and win_chance < 1),
  market_prob      numeric     not null check (market_prob > 0 and market_prob < 1),
  model_prob       numeric     not null check (model_prob > 0 and model_prob < 1),
  best_ask         numeric     not null check (best_ask > 0 and best_ask < 0.90),
  shares           numeric     not null check (shares > 0),
  cost             numeric     not null check (cost > 0 and cost <= 5.00),
  fee              numeric     not null check (fee >= 0),
  snapshot_id      text        not null,
  detail           jsonb       not null default '{}'::jsonb,
  picked_at        timestamptz not null default clock_timestamp(),
  check (cost >= shares * 0.50 and cost <= shares * 0.90 and cost < shares * win_chance),
  unique (policy_version, target_date, city_key)
);

create table if not exists public.one_method_settlements (
  pick_id           uuid        primary key references public.one_method_picks (pick_id),
  winning_token     text        not null,
  payout_per_share  numeric     not null check (payout_per_share in (0, 1)),
  pnl               numeric     not null,
  confirmed_at      timestamptz,
  settled_at        timestamptz not null default clock_timestamp()
);

create or replace function arbdesk_private.one_method_pick_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare receipt timestamptz := clock_timestamp(); held record;
begin
  if new.target_date not between (receipt at time zone 'UTC')::date and (receipt at time zone 'UTC')::date + 2 then
    raise exception 'One-method pick refused: its trade date is not open now';
  end if;
  if new.call_decided_at > receipt or new.call_decided_at < receipt - interval '75 minutes' then
    raise exception 'One-method pick refused: its city did not lock this hour';
  end if;
  if (select f.through from public.one_method_fits f where f.fit_id = new.fit_id) >= new.target_date - 1 then
    raise exception 'One-method pick refused: its fit has seen this date';
  end if;
  perform pg_advisory_xact_lock(hashtext('one-method ' || new.target_date::text));
  select count(*) as picks, count(*) filter (where p.tier = 'extra') as extras into held
    from public.one_method_picks p
   where p.policy_version = new.policy_version and p.target_date = new.target_date;
  if held.picks >= 10 then
    raise exception 'One-method pick refused: the date already has ten';
  end if;
  if new.tier = 'extra' and held.extras >= 5 then
    raise exception 'One-method pick refused: the date already has five extras';
  end if;
  new.picked_at := receipt;
  return new;
end $fn$;

create or replace function arbdesk_private.one_method_settlement_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare p record;
begin
  select * into p from public.one_method_picks x where x.pick_id = new.pick_id;
  if new.payout_per_share <> (case when new.winning_token = p.token_id then 1 else 0 end) then
    raise exception 'One-method settlement refused: the payout does not follow the winning token';
  end if;
  if new.pnl <> p.shares * new.payout_per_share - p.cost then
    raise exception 'One-method settlement refused: P&L must be shares x payout - cost';
  end if;
  new.settled_at := clock_timestamp();
  return new;
end $fn$;
revoke all on function arbdesk_private.one_method_pick_rules(),
  arbdesk_private.one_method_settlement_rules() from public, anon, authenticated;

drop trigger if exists one_method_picks_rules on public.one_method_picks;
create trigger one_method_picks_rules before insert on public.one_method_picks
  for each row execute function arbdesk_private.one_method_pick_rules();
drop trigger if exists one_method_settlements_rules on public.one_method_settlements;
create trigger one_method_settlements_rules before insert on public.one_method_settlements
  for each row execute function arbdesk_private.one_method_settlement_rules();

do $do$
declare t text;
begin
  foreach t in array array['one_method_fits', 'one_method_picks', 'one_method_settlements'] loop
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
end $do$;

create or replace view public.v_one_method_book
with (security_invoker = true) as
select p.*,
       case when s.pick_id is null then 'open' when s.payout_per_share = 1 then 'won' else 'lost' end as state,
       s.pnl, s.settled_at
  from public.one_method_picks p
  left join public.one_method_settlements s using (pick_id);
revoke all on public.v_one_method_book from public, anon, authenticated;
grant select on public.v_one_method_book to service_role;

insert into public.clock_expected_jobs (file, job, within_minutes, note) values
  ('tick.yml', 'tick',                35, 'tick.py'),
  ('tick.yml', 'P0.4_trade_history',  35, 'ingest_trades.py, beside the tick'),
  ('tick.yml', 'P4.7_confirm_recent', 35, 'confirm_recent.py, in the background beside the checkpoints')
on conflict (file, job) do update set within_minutes = excluded.within_minutes, note = excluded.note;
