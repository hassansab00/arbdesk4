-- ===========================================================================
-- The tick has room for the prices-first step (25 Dec).
--
-- The YES and NO prices of the calls just saved are captured straight after
-- the checkpoints (docs/ALL_CITY_NO.md, "Booked before the day"), in a step
-- with a one-minute timeout, so the tick job's timeout goes from 22 to 23
-- minutes. clock_expected_jobs: the window must cover the job's timeout with
-- ten minutes to spare (tests/test_run_arrivals.py), so the tick's three jobs
-- go from 32 to 33. Only the bound moves. Re-runnable.
-- ===========================================================================
insert into public.clock_expected_jobs (file, job, within_minutes, note) values
  ('tick.yml', 'tick',                33, 'tick.py'),
  ('tick.yml', 'P0.4_trade_history',  33, 'ingest_trades.py, beside the tick'),
  ('tick.yml', 'P4.7_confirm_recent', 33, 'confirm_recent.py, in the background beside the checkpoints')
on conflict (file, job) do update set within_minutes = excluded.within_minutes, note = excluded.note;
