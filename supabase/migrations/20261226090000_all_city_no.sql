-- ===========================================================================
-- All-City NO price filter (ALL_CITY_NO_PRICE_FILTER_PAPER), paper only (20 Dec).
--
-- Hassan, 20 Dec, with the build handoff: "Can u implement the all city no
-- strategy inside the freezeledger section too?"; on the storage, "Yes
-- proceed". The rule is scripts/all_city_no (docs/ALL_CITY_NO.md). This file
-- adds what the rule writes and reads, and changes nothing else:
--
--   all_city_no_inputs(target)   read-only: the d1_eve original-side calls of
--                                one target date, their quote receipts and
--                                the books those receipts captured. Service
--                                role only. Writes nothing.
--   all_city_no_decisions        one immutable decision per (strategy_id,
--                                target_date): an entry or a zero-entry reason.
--   all_city_no_settlements      at most one per entry, from the venue's
--                                confirmed winning token. Idempotent.
--   v_all_city_no_book           each decision with its settlement.
--
-- What the database refuses, whatever the runner does:
--   * a second decision for a target date (unique), any update or delete;
--   * a target date before 19 Dec (activation 2026-12-18T15:35:21Z, and the
--     first call it admits is for 19 Dec);
--   * a decision for an earlier target date than one already decided: no
--     backfill around a later decision;
--   * an entry outside $4.97-$5.00 all-in, under 6c of edge, or with no call;
--   * an entry whose recorded cash_before differs from the ledger's own count
--     at its entry time ($30, less every earlier entry at cost, plus only the
--     payouts verified before it), or that cash cannot cover;
--   * a settlement whose payout is not shares x (1 if the NO token won, else
--     0), or that names a token other than the entry's YES or NO token.
--
-- No order, signing key or exchange route exists here or anywhere the rule
-- reaches. Re-runnable.
-- ===========================================================================

create or replace function public.all_city_no_inputs(p_target date)
returns jsonb language sql stable security definer set search_path = '' as $fn$
  with c as (
    select * from arbdesk_private.original_side_calls
     where target_date = p_target and checkpoint = 'd1_eve'
     limit 500),
  q as (
    select q.* from arbdesk_private.original_side_quotes q join c using (call_id)),
  b as (
    select b.snapshot_id, b.payload from arbdesk_private.original_side_books b
     where b.snapshot_id in (select snapshot_id from q where snapshot_id is not null))
  select jsonb_build_object(
    'target_date', p_target,
    'read_at', clock_timestamp(),
    'calls',  (select coalesce(jsonb_agg(to_jsonb(c) order by c.frozen_at, c.call_id), '[]'::jsonb) from c),
    'quotes', (select coalesce(jsonb_agg(to_jsonb(q) order by q.received_at, q.attempt_id), '[]'::jsonb) from q),
    'books',  (select coalesce(jsonb_object_agg(b.snapshot_id, b.payload), '{}'::jsonb) from b));
$fn$;
revoke all on function public.all_city_no_inputs(date) from public, anon, authenticated;
grant execute on function public.all_city_no_inputs(date) to service_role;
comment on function public.all_city_no_inputs(date) is
  'All-City NO: the d1_eve original-side calls of one target date with their quote receipts and captured books. Read-only, service role only.';

create table if not exists public.all_city_no_decisions (
  decision_id       uuid        primary key default gen_random_uuid(),
  strategy_id       text        not null check (strategy_id = 'ALL_CITY_NO_PRICE_FILTER_PAPER'),
  record_type       text        not null check (record_type = 'all_city_no_price_filter_daily'),
  version           text        not null,
  target_date       date        not null check (target_date >= date '2026-12-19'),
  status            text        not null check (status in ('entered', 'no_entry')),
  reason            text        not null,
  evidence_complete boolean     not null,
  city_key          text,
  call_id           uuid,
  band_id           text,
  bucket            text,
  token_yes         text,
  token_no          text,
  shares            numeric,
  all_in            numeric,
  p_no              numeric,
  edge              numeric,
  entered_at        timestamptz,
  cash_before       numeric     not null,
  detail            jsonb       not null,
  decided_at        timestamptz not null default clock_timestamp(),
  unique (strategy_id, target_date),
  check ((status = 'entered') = (call_id is not null)),
  check (status <> 'entered' or (city_key is not null and band_id is not null and token_yes is not null
         and token_no is not null and shares > 0 and all_in between 4.97 and 5.00 and edge >= 0.06
         and p_no > 0 and p_no < 1 and entered_at is not null)),
  check (status = 'entered' or (shares is null and all_in is null and entered_at is null))
);

create table if not exists public.all_city_no_settlements (
  settlement_id    uuid        primary key default gen_random_uuid(),
  decision_id      uuid        not null unique references public.all_city_no_decisions,
  outcome          text        not null check (outcome in ('won', 'lost')),
  winning_token    text        not null,
  payout_per_share numeric     not null check (payout_per_share in (0, 1)),
  payout           numeric     not null,
  pnl              numeric     not null,
  verified_at      timestamptz not null,
  recorded_at      timestamptz not null default clock_timestamp()
);

create or replace function arbdesk_private.all_city_no_decision_rules()
returns trigger language plpgsql security definer set search_path = '' as $fn$
declare cash numeric;
begin
  -- one writer at a time per strategy, so two runs cannot both see the same cash
  perform pg_advisory_xact_lock(hashtext('all_city_no:' || new.strategy_id));
  if exists (select 1 from public.all_city_no_decisions d
              where d.strategy_id = new.strategy_id and d.target_date >= new.target_date) then
    raise exception 'all_city_no_out_of_order: a decision for % or later exists', new.target_date;
  end if;
  new.decided_at := clock_timestamp();
  if new.status = 'entered' then
    select 30
         - coalesce((select sum(d.all_in) from public.all_city_no_decisions d
                      where d.strategy_id = new.strategy_id and d.status = 'entered'
                        and d.entered_at < new.entered_at), 0)
         + coalesce((select sum(s.payout) from public.all_city_no_settlements s
                       join public.all_city_no_decisions d using (decision_id)
                      where d.strategy_id = new.strategy_id and d.entered_at < new.entered_at
                        and s.verified_at < new.entered_at), 0)
      into cash;
    if new.cash_before <> cash then
      raise exception 'all_city_no_cash_mismatch: recorded %, ledger %', new.cash_before, cash;
    end if;
    if new.all_in > cash then
      raise exception 'all_city_no_cash_ceiling: % needed, % available', new.all_in, cash;
    end if;
  end if;
  return new;
end $fn$;

create or replace function arbdesk_private.all_city_no_settlement_rules()
returns trigger language plpgsql security definer set search_path = '' as $fn$
declare d public.all_city_no_decisions; won boolean;
begin
  select * into d from public.all_city_no_decisions where decision_id = new.decision_id;
  if d.status is distinct from 'entered' then
    raise exception 'all_city_no_settlement_needs_an_entry';
  end if;
  if new.winning_token not in (d.token_yes, d.token_no) then
    raise exception 'all_city_no_settlement_token: % is neither side of the entry', new.winning_token;
  end if;
  -- the expectation first: a CASE inside an IF condition would end the condition at its first THEN
  won := new.winning_token = d.token_no;
  if new.payout_per_share <> (won::int)
     or new.outcome <> (array['lost', 'won'])[won::int + 1]
     or new.payout <> d.shares * new.payout_per_share
     or new.pnl <> new.payout - d.all_in then
    raise exception 'all_city_no_settlement_arithmetic';
  end if;
  new.recorded_at := clock_timestamp();
  return new;
end $fn$;

drop trigger if exists all_city_no_decisions_rules on public.all_city_no_decisions;
create trigger all_city_no_decisions_rules before insert on public.all_city_no_decisions
  for each row execute function arbdesk_private.all_city_no_decision_rules();
drop trigger if exists all_city_no_settlements_rules on public.all_city_no_settlements;
create trigger all_city_no_settlements_rules before insert on public.all_city_no_settlements
  for each row execute function arbdesk_private.all_city_no_settlement_rules();

do $do$
declare t text;
begin
  foreach t in array array['all_city_no_decisions', 'all_city_no_settlements'] loop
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

create or replace view public.v_all_city_no_book
with (security_invoker = true) as
select d.decision_id, d.strategy_id, d.version, d.target_date, d.status, d.reason, d.evidence_complete,
       d.city_key, d.bucket, d.band_id, d.shares, d.all_in, d.p_no, d.edge, d.entered_at, d.cash_before,
       d.decided_at, d.detail,
       case when d.status <> 'entered' then null
            when s.settlement_id is null then 'open' else s.outcome end as state,
       s.payout, s.pnl, s.verified_at
  from public.all_city_no_decisions d
  left join public.all_city_no_settlements s using (decision_id);
revoke all on public.v_all_city_no_book from public, anon, authenticated;
grant select on public.v_all_city_no_book to service_role;
