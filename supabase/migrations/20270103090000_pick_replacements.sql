-- ===========================================================================
-- Replacement picks (pick-replacement-v1). Hassan, 28 Dec: "Yes test
-- replacement picks on past days and build it". When an open FreezeLedger,
-- night or All-City NO pick falls under a 20% live chance, the hourly run may
-- add one extra paper pick on the same trade date
-- (scripts/freeze_ledger/replacement.py). The fallen pick's own row, price and
-- result are not touched by anything here.
--
--   pick_replacements              at most one per fallen pick, and one per city
--                                  and trade date; $5 at most, 75% likely at 90c
--                                  a share or less.
--   pick_replacement_settlements   at most one per pick, from the venue's
--                                  confirmed winning token.
--   v_pick_replacement_book        each pick with its settlement.
--
-- Append-only and service-only. Re-runnable.
-- ===========================================================================

create table if not exists public.pick_replacements (
  pick_id          uuid        primary key default gen_random_uuid(),
  policy_version   text        not null check (policy_version = 'pick-replacement-v1'),
  target_date      date        not null,
  for_city         text        not null,
  for_side         text        not null check (for_side in ('YES', 'NO')),
  for_band_id      text        not null,
  for_bucket       text,
  for_strategies   text[]      not null check (cardinality(for_strategies) > 0),
  for_chance       numeric     not null check (for_chance >= 0 and for_chance < 0.20),
  for_seen_at      timestamptz not null,
  city_key         text        not null check (city_key <> for_city),
  station          text,
  market_id        text        not null,
  band_id          text        not null,
  bucket           text,
  side             text        not null check (side in ('YES', 'NO')),
  token_id         text        not null,
  checkpoint_id    text        not null,
  call_decided_at  timestamptz not null,
  bar_version      text        not null,
  win_chance       numeric     not null check (win_chance >= 0.75 and win_chance <= 1),
  yes_ask          numeric     not null check (yes_ask > 0 and yes_ask < 1),
  best_ask         numeric     not null check (best_ask > 0 and best_ask <= 0.90),
  shares           numeric     not null check (shares > 0),
  cost             numeric     not null check (cost > 0 and cost <= 5.00),
  fee              numeric     not null check (fee >= 0),
  snapshot_id      text        not null,
  detail           jsonb       not null default '{}'::jsonb,
  picked_at        timestamptz not null default clock_timestamp(),
  check (cost <= shares * 0.90),
  unique (policy_version, target_date, for_city, for_band_id, for_side),
  unique (policy_version, target_date, city_key)
);

create table if not exists public.pick_replacement_settlements (
  pick_id           uuid        primary key references public.pick_replacements (pick_id),
  winning_token     text        not null,
  payout_per_share  numeric     not null check (payout_per_share in (0, 1)),
  pnl               numeric     not null,
  confirmed_at      timestamptz,
  settled_at        timestamptz not null default clock_timestamp()
);

create or replace function arbdesk_private.pick_replacement_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare receipt timestamptz := clock_timestamp();
begin
  if new.target_date not between (receipt at time zone 'UTC')::date - 1 and (receipt at time zone 'UTC')::date + 1 then
    raise exception 'Replacement pick refused: its trade date is not open now';
  end if;
  if new.call_decided_at > receipt or new.for_seen_at > receipt or new.for_seen_at < receipt - interval '100 minutes' then
    raise exception 'Replacement pick refused: its call or prices are not from before the pick';
  end if;
  new.picked_at := receipt;
  return new;
end $fn$;

create or replace function arbdesk_private.pick_replacement_settlement_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare p record;
begin
  select * into p from public.pick_replacements x where x.pick_id = new.pick_id;
  if new.payout_per_share <> (case when new.winning_token = p.token_id then 1 else 0 end) then
    raise exception 'Replacement settlement refused: the payout does not follow the winning token';
  end if;
  if new.pnl <> p.shares * new.payout_per_share - p.cost then
    raise exception 'Replacement settlement refused: P&L must be shares x payout - cost';
  end if;
  new.settled_at := clock_timestamp();
  return new;
end $fn$;
revoke all on function arbdesk_private.pick_replacement_rules(),
  arbdesk_private.pick_replacement_settlement_rules() from public, anon, authenticated;

drop trigger if exists pick_replacements_rules on public.pick_replacements;
create trigger pick_replacements_rules before insert on public.pick_replacements
  for each row execute function arbdesk_private.pick_replacement_rules();
drop trigger if exists pick_replacement_settlements_rules on public.pick_replacement_settlements;
create trigger pick_replacement_settlements_rules before insert on public.pick_replacement_settlements
  for each row execute function arbdesk_private.pick_replacement_settlement_rules();

do $do$
declare t text;
begin
  foreach t in array array['pick_replacements', 'pick_replacement_settlements'] loop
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

create or replace view public.v_pick_replacement_book
with (security_invoker = true) as
select p.*,
       case when s.pick_id is null then 'open' when s.payout_per_share = 1 then 'won' else 'lost' end as state,
       s.pnl, s.settled_at
  from public.pick_replacements p
  left join public.pick_replacement_settlements s using (pick_id);
revoke all on public.v_pick_replacement_book from public, anon, authenticated;
grant select on public.v_pick_replacement_book to service_role;
