-- STORE EACH CITY VALIDATION REPORT PART ONCE WHERE ITS SCOPES REPEAT IT
-- (24 Dec; Hassan, 18 Dec: the database under 425 MiB before 28 Dec without
-- losing history).
--
-- derived_city_prediction_validation holds no history: one current report per
-- (city_key, checkpoint, scope), rebuilt by scripts/predictive_validation.py
-- and read by the browser. It was 30.1 MiB with about 1,128 rows (19 Dec
-- storage receipt). The receipt's city_validation_report_weight for the noon
-- reports (141 rows, compact JSON before compression) put capture_timing at
-- 4,291.7 KiB, learning 929.9, observed_peak_timing 556.0, recent_dates
-- 546.7, model_selection 250.1 and regression 183.1, of 7,103.3 KiB; the three
-- scopes weighed 2,368.3 (served), 2,360.0 (wxrd3) and 2,375.0 (wxrd3_raw).
-- learning and model_selection are built from the city's fitted state, never
-- from the scope's calls, so every scope stored them again; where every served
-- call of a city is a WXPredict call, the whole wxrd3 report repeats served.
--
-- So a non-served report stores only the top-level parts that differ from the
-- served report of the same city and checkpoint. A part that is a non-empty
-- object or array with exactly the served report's JSON text is left out and
-- named in the report's "_shared_with_served" array (scripts/
-- city_validation_share.py). The served report is always stored whole.
--
-- Readers, read one by one:
--   v_city_prediction_validation     the browser (CityPredictionValidation,
--                                    FrozenLearningStatus, cityManualGuide),
--                                    scripts/storage_acceptance.py before this
--                                    change: every scope. It now puts the
--                                    named parts back from the served row, so
--                                    it returns the same text as before, row
--                                    for row (the install refuses otherwise).
--   the table, served rows only      predictive_validation.py (fingerprints
--                                    and model_selection), predictive_primary
--                                    (model_selection), and
--                                    predictive_regression_audit(): unchanged.
--
-- Rows already in the table are trimmed here, in place: the table is current
-- state, not history, and no value is lost (each removed part is the served
-- row's, which stays). The writer stores trimmed reports from its next run,
-- once city_validation_trim_ready() answers; until then it stores them whole,
-- which this view also reads. Space comes back to the files at the table's
-- next rewrite (20261219110000 rewrites every table of 1 MiB or more on 24
-- and 27 Dec); how much is not measured until then.
--
-- Idempotent and re-runnable: a second run finds nothing left to trim. The
-- table is locked against writers (readers go on) for the trim and its proof,
-- with a five-second lock limit. A database without the table does nothing.
create or replace function public.city_validation_trim_ready()
returns boolean language sql stable security invoker
set search_path = pg_catalog, pg_temp
as $$ select to_regclass('public.derived_city_prediction_validation') is not null $$;
revoke all on function public.city_validation_trim_ready() from public, anon, authenticated;
grant execute on function public.city_validation_trim_ready() to service_role;

do $trim$
declare
  v_options text[];
  v_trimmed bigint;
  v_differences bigint;
  v_bytes_before bigint;
  v_bytes_after bigint;
begin
  if to_regclass('public.derived_city_prediction_validation') is null then
    raise notice 'city_validation_trim: no derived_city_prediction_validation; nothing to do';
    return;
  end if;
  perform set_config('lock_timeout', '5s', true);
  lock table public.derived_city_prediction_validation in share row exclusive mode;
  select reloptions into v_options from pg_class where oid = 'public.v_city_prediction_validation'::regclass;
  if v_options is distinct from array['security_invoker=true'] then
    raise exception 'city_validation_trim: v_city_prediction_validation options are %, expected security_invoker', v_options;
  end if;

  -- What every reader gets now, as text: jsonb equality calls 1.0 and 1 the
  -- same, their text does not.
  drop table if exists pg_temp.city_validation_before;
  create temp table city_validation_before on commit drop as
    select city_key, checkpoint, scope, as_of, report::text as report
      from public.v_city_prediction_validation;
  select coalesce(sum(pg_column_size(report)), 0) into v_bytes_before
    from public.derived_city_prediction_validation;

  execute $view$create or replace view public.v_city_prediction_validation with (security_invoker = true) as
  select d.city_key, d.checkpoint, d.scope, d.as_of,
    case when d.scope <> 'served' and jsonb_typeof(d.report -> '_shared_with_served') = 'array'
      then coalesce((
        select jsonb_object_agg(e.key, e.value)
          from public.derived_city_prediction_validation s
          cross join lateral jsonb_each(s.report) e
          join jsonb_array_elements_text(d.report -> '_shared_with_served') k(key) on k.key = e.key
         where s.city_key = d.city_key and s.checkpoint = d.checkpoint and s.scope = 'served'),
        '{}'::jsonb) || (d.report - '_shared_with_served')
      else d.report end as report
  from public.derived_city_prediction_validation d$view$;
  revoke all on public.v_city_prediction_validation from public, anon, authenticated;
  grant select on public.v_city_prediction_validation to anon, authenticated, service_role;

  -- Trim from what the view returns, so a run over trimmed rows is the same
  -- trim again. The rule is city_validation_share.stored_report's.
  with merged as (
    select v.city_key, v.checkpoint, v.scope, v.report as full_report, s.report as served
      from public.v_city_prediction_validation v
      join public.derived_city_prediction_validation s
        on s.city_key = v.city_key and s.checkpoint = v.checkpoint and s.scope = 'served'
     where v.scope <> 'served'
  ), shared as (
    select m.city_key, m.checkpoint, m.scope, m.full_report,
      (select coalesce(jsonb_agg(e.key order by e.key collate "C"), '[]'::jsonb)
         from jsonb_each(m.full_report) e
         join jsonb_each(m.served) f on f.key = e.key
        where e.key <> '_shared_with_served'
          and jsonb_typeof(e.value) in ('object', 'array')
          and e.value not in ('{}'::jsonb, '[]'::jsonb)
          and f.value::text = e.value::text) as names
      from merged m
  ), trimmed as (
    select city_key, checkpoint, scope,
      case when jsonb_array_length(names) = 0 then full_report
        else (full_report - array(select jsonb_array_elements_text(names)))
             || jsonb_build_object('_shared_with_served', names) end as report
      from shared
  )
  update public.derived_city_prediction_validation d set report = t.report
    from trimmed t
   where d.city_key = t.city_key and d.checkpoint = t.checkpoint and d.scope = t.scope
     and d.report::text is distinct from t.report::text;
  get diagnostics v_trimmed = row_count;

  if exists (select 1 from public.derived_city_prediction_validation
              where scope = 'served' and report ? '_shared_with_served') then
    raise exception 'city_validation_trim: a served report names shared parts';
  end if;
  select count(*) into v_differences from (
    (select city_key, checkpoint, scope, as_of, report from city_validation_before
     except all
     select city_key, checkpoint, scope, as_of, report::text from public.v_city_prediction_validation)
    union all
    (select city_key, checkpoint, scope, as_of, report::text from public.v_city_prediction_validation
     except all
     select city_key, checkpoint, scope, as_of, report from city_validation_before)) differences;
  if v_differences <> 0 then
    raise exception 'city_validation_trim: v_city_prediction_validation differs from before in % rows', v_differences;
  end if;
  if (select reloptions from pg_class where oid = 'public.v_city_prediction_validation'::regclass)
     is distinct from v_options then
    raise exception 'city_validation_trim: view options changed';
  end if;
  select coalesce(sum(pg_column_size(report)), 0) into v_bytes_after
    from public.derived_city_prediction_validation;
  raise notice 'city_validation_trim: % rows trimmed; stored report bytes % before, % after; the view is unchanged',
    v_trimmed, v_bytes_before, v_bytes_after;
end
$trim$;

notify pgrst, 'reload schema';
