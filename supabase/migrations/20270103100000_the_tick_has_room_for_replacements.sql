-- ===========================================================================
-- The tick's timeout is 24 minutes from 28 Dec: the replacement picks step
-- (pick-replacement-v1) has a minute of its own. A run is late 10 minutes
-- after its workflow's own timeout, so the watchdog's bound for the tick's
-- rows goes from 33 to 34. Only the bound moves. Re-runnable.
-- ===========================================================================
insert into public.clock_expected_jobs (file, job, within_minutes, note) values
  ('tick.yml', 'tick',                34, 'tick.py'),
  ('tick.yml', 'P0.4_trade_history',  34, 'ingest_trades.py, beside the tick'),
  ('tick.yml', 'P4.7_confirm_recent', 34, 'confirm_recent.py, in the background beside the checkpoints')
on conflict (file, job) do update set within_minutes = excluded.within_minutes, note = excluded.note;
