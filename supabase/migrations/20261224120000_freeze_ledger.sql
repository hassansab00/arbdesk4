-- ===========================================================================
-- FREEZELEDGER (freeze-ledger-v1): daily paper YES/NO picks at each city's d1_eve
--
-- Paper only. Nothing here or in scripts/freeze_ledger places an order, and no
-- signing credential exists for it.
--
--   freeze_ledger_decisions    one row per city and trade date: Qualified,
--                              Fallback, Unpriced or Blocked, with the reason,
--                              the model and why it was chosen, the locked
--                              bucket, the conservative probability (fl-cal-v1,
--                              a candidate: promotion blocked), both sides'
--                              direct quotes and edges.
--   freeze_ledger_entries      the paper entries of the qualified and fallback
--                              ledgers: slot, side, token, shares, cost with
--                              fees, payout and profit if it wins, loss if not.
--   freeze_ledger_settlements  one per entry, from the venue's winning token
--                              (v_venue_band_resolution) only.
--   freeze_ledger_reports      the 23:00 and 08:00 Asia/Beirut reports, one
--                              per kind and Beirut date.
--
-- The rules are enforced here as well as in Python: a Qualified or Fallback
-- decision and its entry are written only inside the city's 75-minute d1_eve
-- window (database receipt time); slot 2 needs a $2.50 slot 1 and $2.50
-- itself; a ledger spends at most $5 a trade date; a ledger's $30 bankroll,
-- counting open entries at cost, never goes below zero; a settlement's P&L is
-- shares x payout - cost. Append-only and service-only, like the forecasts.
-- ===========================================================================

create table if not exists public.freeze_ledger_decisions (
  decision_id           uuid        primary key default gen_random_uuid(),
  policy_version        text        not null,
  calibration_version   text,
  calibration_promoted  boolean     not null default false,
  city_key              text        not null,
  target_date           date        not null,
  station               text,
  freeze_at             timestamptz not null,
  decided_at            timestamptz not null default clock_timestamp(),
  status                text        not null check (status in ('Qualified', 'Fallback', 'Unpriced', 'Blocked')),
  reason                text        not null check (length(reason) > 0),
  model                 text        check (model in ('ad4-d1_eve', 'ptw-fitted')),
  selection             jsonb,
  call                  jsonb,
  market_id             text,
  band_id               text,
  bucket                text,
  side                  text        check (side in ('YES', 'NO')),
  calibration           jsonb,
  quotes                jsonb,
  edge_yes              numeric,
  edge_no               numeric,
  edge                  numeric,
  observation_note      text,
  detail                jsonb       not null default '{}'::jsonb,
  unique (city_key, target_date, policy_version),
  constraint freeze_ledger_decisions_entered_is_priced check (
    status not in ('Qualified', 'Fallback')
    or (side is not null and edge is not null and quotes is not null and band_id is not null
        and calibration_version is not null))
);

create table if not exists public.freeze_ledger_entries (
  entry_id        uuid        primary key default gen_random_uuid(),
  decision_id     uuid        not null references public.freeze_ledger_decisions (decision_id),
  ledger          text        not null check (ledger in ('qualified', 'fallback')),
  policy_version  text        not null,
  city_key        text        not null,
  target_date     date        not null,
  slot            integer     not null check (slot in (1, 2)),
  side            text        not null check (side in ('YES', 'NO')),
  band_id         text        not null,
  token_id        text        not null,
  stake           numeric     not null check (stake in (2.50, 5.00)),
  shares          numeric     not null check (shares > 0),
  cost            numeric     not null check (cost > 0 and cost <= stake),
  fee             numeric     not null check (fee >= 0),
  cost_per_share  numeric     not null,
  payout_if_win   numeric     not null,
  profit_if_win   numeric     not null,
  loss_if_lose    numeric     not null,
  edge            numeric     not null,
  snapshot_id     text        not null,
  entered_at      timestamptz not null default clock_timestamp(),
  unique (ledger, target_date, slot, policy_version),
  unique (ledger, decision_id),
  constraint freeze_ledger_entries_fallback_one_slot check (ledger = 'qualified' or slot = 1),
  constraint freeze_ledger_entries_slot2_is_a_slot check (slot = 1 or stake = 2.50)
);

create table if not exists public.freeze_ledger_settlements (
  entry_id          uuid        primary key references public.freeze_ledger_entries (entry_id),
  winning_token     text        not null,
  payout_per_share  numeric     not null check (payout_per_share in (0, 1)),
  pnl               numeric     not null,
  confirmed_at      timestamptz,
  settled_at        timestamptz not null default clock_timestamp()
);

create table if not exists public.freeze_ledger_reports (
  report_id       uuid        primary key default gen_random_uuid(),
  kind            text        not null check (kind in ('asia_2300', 'recap_0800')),
  report_date     date        not null,
  trade_date      date        not null,
  policy_version  text        not null,
  built_at        timestamptz not null default clock_timestamp(),
  payload         jsonb       not null,
  payload_sha256  text        not null check (payload_sha256 ~ '^[0-9a-f]{64}$'),
  unique (kind, report_date, policy_version)
);

create index if not exists freeze_ledger_decisions_day on public.freeze_ledger_decisions (target_date, city_key);
create index if not exists freeze_ledger_entries_day on public.freeze_ledger_entries (target_date, ledger);

create or replace function arbdesk_private.freeze_ledger_decision_on_time()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  receipt timestamptz := clock_timestamp();
  tz text;
begin
  select c.timezone into tz from public.cities c where c.city_key = new.city_key;
  if tz is null then
    raise exception 'FreezeLedger decision refused: unknown city clock';
  end if;
  if new.freeze_at is distinct from ((new.target_date - 1 + time '18:00') at time zone tz) then
    raise exception 'FreezeLedger decision refused: not the city-local d1_eve freeze';
  end if;
  if new.status in ('Qualified', 'Fallback')
     and (receipt < new.freeze_at or receipt > new.freeze_at + interval '75 minutes') then
    raise exception 'FreezeLedger decision refused: an entry decision outside the city-local d1_eve window';
  end if;
  new.decided_at := receipt;
  return new;
end $$;

create or replace function arbdesk_private.freeze_ledger_entry_rules()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  receipt timestamptz := clock_timestamp();
  d record;
  first_stake numeric;
  spent numeric;
  available numeric;
begin
  perform pg_advisory_xact_lock(hashtext('freeze_ledger:' || new.ledger));
  select * into d from public.freeze_ledger_decisions x where x.decision_id = new.decision_id;
  if d.status is null or d.status not in ('Qualified', 'Fallback')
     or (new.ledger = 'qualified' and d.status <> 'Qualified') then
    raise exception 'FreezeLedger entry refused: its decision does not enter this ledger';
  end if;
  if d.city_key <> new.city_key or d.target_date <> new.target_date or d.band_id <> new.band_id
     or d.policy_version <> new.policy_version then
    raise exception 'FreezeLedger entry refused: it does not match its decision';
  end if;
  if receipt < d.freeze_at or receipt > d.freeze_at + interval '75 minutes' then
    raise exception 'FreezeLedger entry refused: outside the city-local d1_eve window';
  end if;
  if new.slot = 2 then
    select e.stake into first_stake from public.freeze_ledger_entries e
     where e.ledger = new.ledger and e.target_date = new.target_date and e.slot = 1
       and e.policy_version = new.policy_version;
    if first_stake is distinct from 2.50 then
      raise exception 'FreezeLedger entry refused: slot 2 needs a $2.50 slot 1';
    end if;
  end if;
  select coalesce(sum(e.cost), 0) into spent from public.freeze_ledger_entries e
   where e.ledger = new.ledger and e.target_date = new.target_date and e.policy_version = new.policy_version;
  if spent + new.cost > 5.00 then
    raise exception 'FreezeLedger entry refused: the $5 daily cap';
  end if;
  select 30.00 + coalesce(sum(s.pnl), 0) - coalesce(sum(e.cost) filter (where s.entry_id is null), 0)
    into available
    from public.freeze_ledger_entries e
    left join public.freeze_ledger_settlements s on s.entry_id = e.entry_id
   where e.ledger = new.ledger and e.policy_version = new.policy_version;
  if available - new.cost < 0 then
    raise exception 'FreezeLedger entry refused: the $30 bankroll, counting open entries';
  end if;
  new.entered_at := receipt;
  return new;
end $$;

create or replace function arbdesk_private.freeze_ledger_settlement_rules()
returns trigger
language plpgsql
set search_path = ''
as $$
declare e record;
begin
  select * into e from public.freeze_ledger_entries x where x.entry_id = new.entry_id;
  if new.payout_per_share <> (case when new.winning_token = e.token_id then 1 else 0 end) then
    raise exception 'FreezeLedger settlement refused: the payout does not follow the winning token';
  end if;
  if new.pnl <> e.shares * new.payout_per_share - e.cost then
    raise exception 'FreezeLedger settlement refused: P&L must be shares x payout - cost';
  end if;
  new.settled_at := clock_timestamp();
  return new;
end $$;

drop trigger if exists freeze_ledger_decisions_on_time on public.freeze_ledger_decisions;
create trigger freeze_ledger_decisions_on_time before insert on public.freeze_ledger_decisions
  for each row execute function arbdesk_private.freeze_ledger_decision_on_time();
drop trigger if exists freeze_ledger_entries_rules on public.freeze_ledger_entries;
create trigger freeze_ledger_entries_rules before insert on public.freeze_ledger_entries
  for each row execute function arbdesk_private.freeze_ledger_entry_rules();
drop trigger if exists freeze_ledger_settlements_rules on public.freeze_ledger_settlements;
create trigger freeze_ledger_settlements_rules before insert on public.freeze_ledger_settlements
  for each row execute function arbdesk_private.freeze_ledger_settlement_rules();

do $$
declare t text;
begin
  foreach t in array array['freeze_ledger_decisions', 'freeze_ledger_entries', 'freeze_ledger_settlements',
                           'freeze_ledger_reports'] loop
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

create or replace view public.v_freeze_ledger_book
with (security_invoker = true) as
select e.entry_id, e.ledger, e.policy_version, e.city_key, e.target_date, e.slot, e.side, e.band_id, d.bucket,
       d.station, d.model, d.status as decision_status, d.reason, d.calibration_version, d.calibration_promoted,
       (d.calibration ->> (case when e.side = 'YES' then 'p_yes' else 'p_no' end))::numeric as p_conservative,
       e.stake, e.shares, e.cost, e.fee, e.cost_per_share, e.payout_if_win, e.profit_if_win, e.loss_if_lose,
       e.edge, e.snapshot_id, e.entered_at, d.freeze_at,
       s.payout_per_share, s.pnl, s.confirmed_at, s.settled_at,
       case when s.entry_id is null then 'open' when s.payout_per_share = 1 then 'won' else 'lost' end as state
  from public.freeze_ledger_entries e
  join public.freeze_ledger_decisions d using (decision_id)
  left join public.freeze_ledger_settlements s using (entry_id);

create or replace view public.v_freeze_ledger_balance
with (security_invoker = true) as
select l.ledger, l.policy_version,
       30.00::numeric                                                       as bankroll_start,
       coalesce(sum(s.pnl), 0)                                              as realized_pnl,
       coalesce(sum(e.cost) filter (where s.entry_id is null), 0)          as open_cost,
       30.00 + coalesce(sum(s.pnl), 0) - coalesce(sum(e.cost) filter (where s.entry_id is null), 0) as available,
       count(e.entry_id)::integer                                           as entries,
       (count(*) filter (where s.payout_per_share = 1))::integer           as won,
       (count(*) filter (where s.payout_per_share = 0))::integer           as lost,
       (count(e.entry_id) filter (where s.entry_id is null))::integer      as open
  from (select distinct ledger, policy_version from public.freeze_ledger_entries
        union select l, 'freeze-ledger-v1' from unnest(array['qualified', 'fallback']) as l) l
  left join public.freeze_ledger_entries e on e.ledger = l.ledger and e.policy_version = l.policy_version
  left join public.freeze_ledger_settlements s on s.entry_id = e.entry_id
 group by l.ledger, l.policy_version;

revoke all on public.v_freeze_ledger_book, public.v_freeze_ledger_balance from public, anon, authenticated;
grant select on public.v_freeze_ledger_book, public.v_freeze_ledger_balance to service_role;
revoke all on function arbdesk_private.freeze_ledger_decision_on_time(), arbdesk_private.freeze_ledger_entry_rules(),
  arbdesk_private.freeze_ledger_settlement_rules() from public, anon, authenticated;

comment on table public.freeze_ledger_decisions is
  'FreezeLedger (freeze-ledger-v1) paper decisions: one per city and trade date at the city''s d1_eve, Qualified, Fallback, Unpriced or Blocked with the reason, the chosen model, the conservative probability (fl-cal-v1 candidate, promotion blocked) and both sides'' direct quotes. Paper only; append-only.';
