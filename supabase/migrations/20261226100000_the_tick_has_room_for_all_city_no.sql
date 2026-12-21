-- ===========================================================================
-- The tick has room for All-City NO (20 Dec).
--
-- Hassan approved the All-City NO storage and its step in the hourly tick on
-- 20 Dec ("Yes proceed"). The step (scripts/all_city_no_run.py) has a
-- one-minute timeout, so the tick job's timeout goes from 20 to 21 minutes.
-- Its run time is not measured yet; the timeout is an upper bound.
--
-- clock_expected_jobs: the window must cover the job's own timeout with ten
-- minutes to spare (tests/test_run_arrivals.py), so the tick's three jobs go
-- from 30 to 31. Only the bound moves. Re-runnable.
-- ===========================================================================
insert into public.clock_expected_jobs (file, job, within_minutes, note) values
  ('tick.yml', 'tick',                31, 'tick.py'),
  ('tick.yml', 'P0.4_trade_history',  31, 'ingest_trades.py, beside the tick'),
  ('tick.yml', 'P4.7_confirm_recent', 31, 'confirm_recent.py, in the background beside the checkpoints')
on conflict (file, job) do update set within_minutes = excluded.within_minutes, note = excluded.note;
