-- SLIM THE DESK (Hassan, 23 Dec: keep the FreezeLedger and Predictive sections
-- live, pause the rest and keep it on demand).
--
-- 1. The public trade tape is switched off on the Workflows page's own switch
--    (the tick, the backfill and n8n P0.4 all obey it). No page kept live
--    reads it. Rows already held leave through the archive as usual. Turn it
--    back to 'auto' there to resume.
update public.settings
   set value = jsonb_set(value, '{P0.4_trade_history,mode}', '"off"'), updated_at = now()
 where key = 'workflow_schedules'
   and value ? 'P0.4_trade_history'
   and value -> 'P0.4_trade_history' ->> 'mode' is distinct from 'off';

-- 2. The strategy and paper-proposal steps are gated off in the workflows
--    (repository variable AD4_STRATEGY_JOBS), so they owe no log row.
delete from public.clock_expected_jobs
 where file = 'pipeline_daily.yml'
   and job in ('P3.9_width_score', 'engine_replay', 'strategy_lifecycle', 'meta_allocator',
               'P5.8_strategy_learn');

delete from public.clock_expected_jobs
 where file = 'pipeline_intraday.yml'
   and job in ('paper_exits', 'paper_plans');
