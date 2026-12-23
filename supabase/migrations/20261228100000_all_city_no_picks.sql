-- ===========================================================================
-- All-City NO: main, secondary and tertiary picks, recorded as cities qualify (22 Dec).
--
-- Hassan, 22 Dec: "2-3 total picks IF they match the requirements ... mark as
-- secondary or tertiary picks while keeping the main marked", shown by 23:00
-- Beirut the evening before. The decision table, its $30 ledger and the 08:00
-- card are unchanged.
--
--   all_city_no_picks              at most three per (strategy_id, target_date),
--                                  ranked 1..3, one per city. Append-only.
--   all_city_no_pick_settlements   at most one per pick, from the venue's
--                                  confirmed winning token.
--   v_all_city_no_picks            each pick with its settlement.
--
-- Picks draw on no cash. Rank 1 is the main pick; its money is the decision's.
-- The database refuses a fourth pick, a skipped rank, any update or delete, a
-- target before 23 Dec, a pick outside the rule's cost and edge bounds, and a
-- settlement whose arithmetic or token is wrong. Re-runnable.
-- ===========================================================================

create table if not exists public.all_city_no_picks (
  pick_id       uuid        primary key default gen_random_uuid(),
  strategy_id   text        not null check (strategy_id = 'ALL_CITY_NO_PRICE_FILTER_PAPER'),
  version       text        not null,
  target_date   date        not null check (target_date >= date '2026-12-23'),
  rank          smallint    not null check (rank between 1 and 3),
  city_key      text        not null,
  call_id       uuid        not null,
  band_id       text        not null,
  bucket        text,
  token_yes     text        not null,
  token_no      text        not null,
  shares        numeric     not null check (shares > 0),
  all_in        numeric     not null check (all_in between 4.97 and 5.00),
  p_no          numeric     not null check (p_no > 0 and p_no < 1),
  edge          numeric     not null check (edge >= 0.06),
  quote_pair_at timestamptz not null,
  detail        jsonb       not null,
  recorded_at   timestamptz not null default clock_timestamp(),
  unique (strategy_id, target_date, rank),
  unique (strategy_id, target_date, city_key)
);

create table if not exists public.all_city_no_pick_settlements (
  settlement_id    uuid        primary key default gen_random_uuid(),
  pick_id          uuid        not null unique references public.all_city_no_picks,
  outcome          text        not null check (outcome in ('won', 'lost')),
  winning_token    text        not null,
  payout_per_share numeric     not null check (payout_per_share in (0, 1)),
  payout           numeric     not null,
  pnl              numeric     not null,
  verified_at      timestamptz not null,
  recorded_at      timestamptz not null default clock_timestamp()
);

create or replace function arbdesk_private.all_city_no_pick_rules()
returns trigger language plpgsql security definer set search_path = '' as $fn$
declare have int;
begin
  perform pg_advisory_xact_lock(hashtext('all_city_no_picks:' || new.strategy_id));
  -- a replay of a stored pick is left to the unique key, which ignores it
  if exists (select 1 from public.all_city_no_picks p where p.strategy_id = new.strategy_id
              and p.target_date = new.target_date and p.city_key = new.city_key) then
    return new;
  end if;
  select count(*) into have from public.all_city_no_picks p
   where p.strategy_id = new.strategy_id and p.target_date = new.target_date;
  if new.rank <> have + 1 then
    raise exception 'all_city_no_pick_rank: % has % picks, rank % refused', new.target_date, have, new.rank;
  end if;
  new.recorded_at := clock_timestamp();
  return new;
end $fn$;

create or replace function arbdesk_private.all_city_no_pick_settlement_rules()
returns trigger language plpgsql security definer set search_path = '' as $fn$
declare p public.all_city_no_picks; won boolean;
begin
  select * into p from public.all_city_no_picks where pick_id = new.pick_id;
  if new.winning_token not in (p.token_yes, p.token_no) then
    raise exception 'all_city_no_settlement_token: % is neither side of the pick', new.winning_token;
  end if;
  won := new.winning_token = p.token_no;
  if new.payout_per_share <> (won::int)
     or new.outcome <> (array['lost', 'won'])[won::int + 1]
     or new.payout <> p.shares * new.payout_per_share
     or new.pnl <> new.payout - p.all_in then
    raise exception 'all_city_no_settlement_arithmetic';
  end if;
  new.recorded_at := clock_timestamp();
  return new;
end $fn$;
revoke all on function arbdesk_private.all_city_no_pick_rules() from public, anon, authenticated;
revoke all on function arbdesk_private.all_city_no_pick_settlement_rules() from public, anon, authenticated;

drop trigger if exists all_city_no_picks_rules on public.all_city_no_picks;
create trigger all_city_no_picks_rules before insert on public.all_city_no_picks
  for each row execute function arbdesk_private.all_city_no_pick_rules();
drop trigger if exists all_city_no_pick_settlements_rules on public.all_city_no_pick_settlements;
create trigger all_city_no_pick_settlements_rules before insert on public.all_city_no_pick_settlements
  for each row execute function arbdesk_private.all_city_no_pick_settlement_rules();

do $do$
declare t text;
begin
  foreach t in array array['all_city_no_picks', 'all_city_no_pick_settlements'] loop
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

create or replace view public.v_all_city_no_picks
with (security_invoker = true) as
select p.pick_id, p.strategy_id, p.target_date, p.rank, p.city_key, p.bucket, p.shares, p.all_in, p.p_no, p.edge,
       p.quote_pair_at, p.recorded_at, p.detail,
       case when s.settlement_id is null then 'open' else s.outcome end as state,
       s.payout, s.pnl, s.verified_at
  from public.all_city_no_picks p
  left join public.all_city_no_pick_settlements s using (pick_id);
revoke all on public.v_all_city_no_picks from public, anon, authenticated;
grant select on public.v_all_city_no_picks to service_role;
