-- ===========================================================================
-- All-City NO: the daily card at 08:00 Beirut, kept in the app (21 Dec).
--
-- Hassan, 21 Dec: "turn on all city no writes and proceed to build what's
-- left". The handoff's section 4 asks for the daily card at 08:00 Beirut, for
-- the card's Beirut date as the target date, with idempotent reruns and
-- native publishing disabled ("The existing Dot report remains the official
-- sender"). For FreezeLedger he said "Just report in app" (19 Dec). So the card
-- is a row here, read by the panel, and sent nowhere.
--
--   all_city_no_cards   one card per (strategy_id, report_date), built by
--                       scripts/all_city_no/card.py from the stored decision
--                       for the same date. Append-only.
--
-- What the database refuses, whatever the runner does:
--   * a second card for a date (unique), any update, delete or truncate;
--   * a card for a date before 21 Dec, or whose target date is not its date;
--   * a card written before 08:00 Beirut on its date;
--   * a card that names a decision for another date or another strategy.
--
-- Re-runnable. Changes no other table.
-- ===========================================================================

create table if not exists public.all_city_no_cards (
  card_id         uuid        primary key default gen_random_uuid(),
  strategy_id     text        not null check (strategy_id = 'ALL_CITY_NO_PRICE_FILTER_PAPER'),
  kind            text        not null check (kind = 'card_0800'),
  report_date     date        not null check (report_date >= date '2026-12-21'),
  target_date     date        not null,
  decision_id     uuid        not null references public.all_city_no_decisions,
  payload         jsonb       not null,
  payload_sha256  text        not null check (payload_sha256 ~ '^[0-9a-f]{64}$'),
  written_at      timestamptz not null default clock_timestamp(),
  unique (strategy_id, report_date),
  check (target_date = report_date)
);

create or replace function arbdesk_private.all_city_no_card_rules()
returns trigger language plpgsql set search_path = '' as $fn$
declare d record;
begin
  if new.written_at < ((new.report_date + time '08:00') at time zone 'Asia/Beirut') then
    raise exception 'All-City NO card refused: % is before 08:00 Beirut on %', new.written_at, new.report_date;
  end if;
  select strategy_id, target_date into d from public.all_city_no_decisions where decision_id = new.decision_id;
  if d.target_date is distinct from new.target_date or d.strategy_id is distinct from new.strategy_id then
    raise exception 'All-City NO card refused: its decision is for another date or strategy';
  end if;
  return new;
end $fn$;
revoke all on function arbdesk_private.all_city_no_card_rules() from public, anon, authenticated;

drop trigger if exists all_city_no_cards_rules on public.all_city_no_cards;
create trigger all_city_no_cards_rules before insert on public.all_city_no_cards
  for each row execute function arbdesk_private.all_city_no_card_rules();

drop trigger if exists all_city_no_cards_immutable on public.all_city_no_cards;
create trigger all_city_no_cards_immutable before update or delete on public.all_city_no_cards
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists all_city_no_cards_no_truncate on public.all_city_no_cards;
create trigger all_city_no_cards_no_truncate before truncate on public.all_city_no_cards
  for each statement execute function arbdesk_private.immutable_record();

alter table public.all_city_no_cards enable row level security;
revoke all on public.all_city_no_cards from public, anon, authenticated, service_role;
grant select, insert on public.all_city_no_cards to service_role;

comment on table public.all_city_no_cards is
  'All-City NO (ALL_CITY_NO_PRICE_FILTER_PAPER): one 08:00 Beirut card per date, for that date''s target, built from the stored decision. In the app only; sent nowhere. Paper only; append-only.';
