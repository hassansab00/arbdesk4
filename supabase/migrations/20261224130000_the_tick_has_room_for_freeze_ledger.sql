-- ===========================================================================
-- The tick has room for FreezeLedger and PolyTherm fitted weather (19 Dec).
--
-- Hassan approved the migrations and the tick wiring on 19 Dec. Six steps
-- join the hourly tick after the checkpoints: PolyTherm fitted weather's fit,
-- infer and score, and FreezeLedger's decide, settle and report. Their step
-- timeouts add 10 minutes, so the tick job's timeout goes from 10 to 20
-- minutes. Their run time is not measured yet; the timeouts are upper bounds.
--
-- clock_expected_jobs: the window must cover the job's own timeout with ten
-- minutes to spare (tests/test_run_arrivals.py), so the tick's three jobs go
-- from 20 to 30. The rows those jobs write arrive as before (tick.py and the
-- two beside it finish inside the 220 s deadline); only the bound moves.
--
-- The new steps' own log rows (ptw_*, freeze_ledger_*) join the watchdog
-- after their first day of runs, as the others did. Re-runnable.
-- ===========================================================================
insert into public.clock_expected_jobs (file, job, within_minutes, note) values
  ('tick.yml', 'tick',                30, 'tick.py'),
  ('tick.yml', 'P0.4_trade_history',  30, 'ingest_trades.py, beside the tick'),
  ('tick.yml', 'P4.7_confirm_recent', 30, 'confirm_recent.py, in the background beside the checkpoints')
on conflict (file, job) do update set within_minutes = excluded.within_minutes, note = excluded.note;
