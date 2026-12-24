-- ===========================================================================
-- FreezeLedger's night pick (freeze-ledger-night-v1). Hassan, 24 Dec: "Yes
-- build the night pick". One paper YES a night, chosen between 20:00 and 22:00
-- UTC from every city whose d1_eve call is saved by then
-- (scripts/freeze_ledger/night.py). It runs beside freeze-ledger-v2: that
-- version's tables, cash and rules are untouched.
--
--   freeze_ledger_night_picks         at most one per policy version and trade
--                                     date; $5 at most, YES ask 75c at most.
--   freeze_ledger_night_settlements   at most one per pick, from the venue's
--                                     confirmed winning token.
--   v_freeze_ledger_night_book        each pick with its settlement.
--
-- Append-only and service-only. Re-runnable.
-- ===========================================================================

create table if not exists public.freeze_ledger_night_picks (
  pick_id          uuid        primary key default gen_random_uuid(),
  policy_version   text        not null check (policy_version = 'freeze-ledger-night-v1'),
  target_date      date        not null,
  city_key         text        not null,
  station          text,
  market_id        text        not null,
  band_id          text        not null,
  bucket           text,
  side             text        not null default 'YES' check (side = 'YES'),
  token_id         text        not null,
  checkpoint_id    text        not null,
  call_decided_at  timestamptz not null,
  model_prob       numeric,
  market_prob      numeric     not null check (market_prob > 0 and market_prob <= 1),
  market_seen_at   timestamptz not null,
  best_ask         numeric     not null check (best_ask > 0 and best_ask <= 0.75),
  shares           numeric     not null check (shares > 0),
  cost             numeric     not null check (cost > 0 and cost <= 5.00),
  fee              numeric     not null check (fee >= 0),
  snapshot_id      text        not null,
  detail           jsonb       not null default '{}'::jsonb,
  picked_at        timestamptz not null default clock_timestamp(),
  unique (policy_version, target_date)
);

create table if not exists public.freeze_ledger_night_settlements (
  pick_id           uuid        primary key references public.freeze_ledger_night_picks (pick_id),
  winning_token     text        not null,
  payout_per_share  numeric     not null check (payout_per_share in (0, 1)),
  pnl               numeric     not null,
  confirmed_at      timestamptz,
  settled_at        timestamptz not null default clock_timestamp()
);

create or replace function arbdesk_private.freeze_ledger_night_pick_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare
  receipt timestamptz := clock_timestamp();
  opens timestamptz := (new.target_date - 1 + time '20:00') at time zone 'UTC';
begin
  if receipt < opens or receipt >= opens + interval '2 hours' then
    raise exception 'FreezeLedger night pick refused: outside 20:00-22:00 UTC the day before the trade date';
  end if;
  if new.call_decided_at > receipt or new.market_seen_at > receipt
     or new.market_seen_at < receipt - interval '100 minutes' then
    raise exception 'FreezeLedger night pick refused: its call or prices are not from before the pick';
  end if;
  new.picked_at := receipt;
  return new;
end $fn$;

create or replace function arbdesk_private.freeze_ledger_night_settlement_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare p record;
begin
  select * into p from public.freeze_ledger_night_picks x where x.pick_id = new.pick_id;
  if new.payout_per_share <> (case when new.winning_token = p.token_id then 1 else 0 end) then
    raise exception 'FreezeLedger night settlement refused: the payout does not follow the winning token';
  end if;
  if new.pnl <> p.shares * new.payout_per_share - p.cost then
    raise exception 'FreezeLedger night settlement refused: P&L must be shares x payout - cost';
  end if;
  new.settled_at := clock_timestamp();
  return new;
end $fn$;
revoke all on function arbdesk_private.freeze_ledger_night_pick_rules(),
  arbdesk_private.freeze_ledger_night_settlement_rules() from public, anon, authenticated;

drop trigger if exists freeze_ledger_night_picks_rules on public.freeze_ledger_night_picks;
create trigger freeze_ledger_night_picks_rules before insert on public.freeze_ledger_night_picks
  for each row execute function arbdesk_private.freeze_ledger_night_pick_rules();
drop trigger if exists freeze_ledger_night_settlements_rules on public.freeze_ledger_night_settlements;
create trigger freeze_ledger_night_settlements_rules before insert on public.freeze_ledger_night_settlements
  for each row execute function arbdesk_private.freeze_ledger_night_settlement_rules();

do $do$
declare t text;
begin
  foreach t in array array['freeze_ledger_night_picks', 'freeze_ledger_night_settlements'] loop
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

create or replace view public.v_freeze_ledger_night_book
with (security_invoker = true) as
select p.pick_id, p.policy_version, p.target_date, p.city_key, p.station, p.band_id, p.bucket, p.side, p.token_id,
       p.model_prob, p.market_prob, p.best_ask, p.shares, p.cost, p.fee, p.picked_at, p.detail,
       case when s.pick_id is null then 'open' when s.payout_per_share = 1 then 'won' else 'lost' end as state,
       s.pnl, s.settled_at
  from public.freeze_ledger_night_picks p
  left join public.freeze_ledger_night_settlements s using (pick_id);
revoke all on public.v_freeze_ledger_night_book from public, anon, authenticated;
grant select on public.v_freeze_ledger_night_book to service_role;
