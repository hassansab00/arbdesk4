-- FreezeLedger settlement needs the entry's own token, and the book view did not carry it.
--
-- scripts/freeze_ledger/reports.py `settle` pays 1 a share when the venue's
-- winning token equals the entry's token_id, and reads open entries from
-- v_freeze_ledger_book. The view selected every entry column but token_id, so
-- the first confirmed band (20 Dec, at the 03:36Z tick of 21 Dec) stopped the
-- settle step with KeyError 'token_id', every hour since. Nothing was written:
-- the step failed before its first insert.
--
-- The fix appends e.token_id as the view's last column. `create or replace view`
-- keeps every existing column, name, type and order, so the web route's
-- select('*') and every reader see the same rows with one more column. The
-- settlement trigger already compares the payout against the entries table's
-- token_id, so the settler now uses the same value the database checks.

create or replace view public.v_freeze_ledger_book
with (security_invoker = true) as
select e.entry_id, e.ledger, e.policy_version, e.city_key, e.target_date, e.slot, e.side, e.band_id, d.bucket,
       d.station, d.model, d.status as decision_status, d.reason, d.calibration_version, d.calibration_promoted,
       (d.calibration ->> (case when e.side = 'YES' then 'p_yes' else 'p_no' end))::numeric as p_conservative,
       e.stake, e.shares, e.cost, e.fee, e.cost_per_share, e.payout_if_win, e.profit_if_win, e.loss_if_lose,
       e.edge, e.snapshot_id, e.entered_at, d.freeze_at,
       s.payout_per_share, s.pnl, s.confirmed_at, s.settled_at,
       case when s.entry_id is null then 'open' when s.payout_per_share = 1 then 'won' else 'lost' end as state,
       e.token_id
  from public.freeze_ledger_entries e
  join public.freeze_ledger_decisions d using (decision_id)
  left join public.freeze_ledger_settlements s using (entry_id);

revoke all on public.v_freeze_ledger_book from public, anon, authenticated;
grant select on public.v_freeze_ledger_book to service_role;
