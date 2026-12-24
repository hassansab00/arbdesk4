-- ===========================================================================
-- The tick has room for FreezeLedger's night pick (24 Dec).
--
-- Hassan approved the night pick on 24 Dec ("Yes build the night pick"). Its
-- step (freeze_ledger_run.py night) has a one-minute timeout, so the tick job's
-- timeout goes from 21 to 22 minutes. Its run time is not measured yet; the
-- timeout is an upper bound.
--
-- clock_expected_jobs: the window covers the job's own timeout with ten minutes
-- to spare (tests/test_run_arrivals.py), so the tick's three jobs go from 31 to
-- 32. Only the bound moves. Re-runnable.
-- ===========================================================================
insert into public.clock_expected_jobs (file, job, within_minutes, note) values
  ('tick.yml', 'tick',                32, 'tick.py'),
  ('tick.yml', 'P0.4_trade_history',  32, 'ingest_trades.py, beside the tick'),
  ('tick.yml', 'P4.7_confirm_recent', 32, 'confirm_recent.py, in the background beside the checkpoints')
on conflict (file, job) do update set within_minutes = excluded.within_minutes, note = excluded.note;
