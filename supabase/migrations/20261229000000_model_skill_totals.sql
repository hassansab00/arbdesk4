-- ===========================================================================
-- The weather model's skill keeps totals, not every old row (22 Dec; Hassan:
-- "clear and archive 10 day old or 14 data back to archive repose").
--
-- derived_model_forecast_scored holds five columns of each prediction the
-- archive removed, for one reader, v_model_forecast_skill (108,991 rows on
-- 22 Dec). That view is a count and averages per (city, lead), so a day 14 days
-- old whose outcome is in is added to derived_model_skill_totals and its copy
-- rows removed, in one transaction. The whole rows stay in the archive's
-- model_predictions files. A day without an outcome stays as rows.
--
-- What changes: an outcome repaired after its day was folded no longer reaches
-- that day's totals. The totals can be rebuilt from the archive's rows.
--
-- Re-runnable; a database without these tables is left alone.
-- ===========================================================================

create table if not exists public.derived_model_skill_totals (
  city_key     text    not null,
  lead_days    int,
  n            bigint  not null,
  sum_abs      numeric not null,
  sum_err      numeric not null,
  n_nws        bigint  not null,
  sum_abs_nws  numeric,
  n_prev       bigint  not null,
  sum_abs_prev numeric,
  through      date    not null,
  unique nulls not distinct (city_key, lead_days)
);
comment on table public.derived_model_skill_totals is
  'Count and error sums per city and lead of the scored predictions folded out of derived_model_forecast_scored (fold_model_skill_scored). Read only by v_model_forecast_skill. The rows behind them are in the archive''s model_predictions files.';
alter table public.derived_model_skill_totals enable row level security;
revoke all on public.derived_model_skill_totals from public, anon, authenticated;
grant select on public.derived_model_skill_totals to service_role;

create or replace function public.fold_model_skill_scored(p_keep_days integer default 14, p_dry_run boolean default true)
returns jsonb language plpgsql security definer set search_path = public, pg_temp as $fn$
declare
  v_before date;
  v_doomed bigint; v_gone bigint; v_added bigint;
begin
  if p_keep_days is null or p_keep_days < 14 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 14: an outcome is given that long to settle');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if to_regclass('public.derived_model_forecast_scored') is null
     or to_regclass('public.derived_city_day_features') is null then
    return jsonb_build_object('ok', false, 'error', 'the scored copy or the day features are not installed here');
  end if;
  v_before := current_date - p_keep_days;
  if not p_dry_run then
    perform set_config('lock_timeout', '2s', true);
    lock table public.derived_model_forecast_scored in share row exclusive mode;
  end if;
  select count(*) into v_doomed
    from public.derived_model_forecast_scored s
    join public.derived_city_day_features o
      on o.city_key = s.city_key and o.obs_date = s.for_date and o.n_obs >= 12 and o.max_c is not null
   where s.for_date < v_before and s.predicted_max_c is not null;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_fold', v_doomed, 'older_than', v_before);
  end if;
  with gone as (
    delete from public.derived_model_forecast_scored s
     using public.derived_city_day_features o
     where o.city_key = s.city_key and o.obs_date = s.for_date and o.n_obs >= 12 and o.max_c is not null
       and s.for_date < v_before and s.predicted_max_c is not null
    returning s.city_key, s.lead_days, s.for_date, s.predicted_max_c, s.nws_max_c, s.prev_max_c, o.max_c
  ), sums as (
    select city_key, lead_days, count(*) as n,
           sum(abs(predicted_max_c - max_c)) as sum_abs, sum(predicted_max_c - max_c) as sum_err,
           count(nws_max_c) as n_nws, sum(abs(nws_max_c - max_c)) as sum_abs_nws,
           count(prev_max_c) as n_prev, sum(abs(prev_max_c - max_c)) as sum_abs_prev,
           max(for_date) as through
      from gone group by city_key, lead_days
  ), added as (
    insert into public.derived_model_skill_totals as t
      (city_key, lead_days, n, sum_abs, sum_err, n_nws, sum_abs_nws, n_prev, sum_abs_prev, through)
    select city_key, lead_days, n, sum_abs, sum_err, n_nws, sum_abs_nws, n_prev, sum_abs_prev, through from sums
    on conflict (city_key, lead_days) do update set
      n = t.n + excluded.n, sum_abs = t.sum_abs + excluded.sum_abs, sum_err = t.sum_err + excluded.sum_err,
      n_nws = t.n_nws + excluded.n_nws,
      sum_abs_nws = case when t.n_nws + excluded.n_nws = 0 then null
                         else coalesce(t.sum_abs_nws, 0) + coalesce(excluded.sum_abs_nws, 0) end,
      n_prev = t.n_prev + excluded.n_prev,
      sum_abs_prev = case when t.n_prev + excluded.n_prev = 0 then null
                          else coalesce(t.sum_abs_prev, 0) + coalesce(excluded.sum_abs_prev, 0) end,
      through = greatest(t.through, excluded.through)
  )
  select count(*), coalesce((select sum(n) from sums), 0) into v_gone, v_added from gone;
  if v_gone <> v_doomed or v_added <> v_doomed then
    raise exception 'fold_model_skill_scored: counted %, removed %, added %; rollback', v_doomed, v_gone, v_added;
  end if;
  return jsonb_build_object('ok', true, 'folded', v_gone, 'older_than', v_before);
end $fn$;
revoke all on function public.fold_model_skill_scored(integer, boolean) from public, anon, authenticated;
grant execute on function public.fold_model_skill_scored(integer, boolean) to service_role;

-- The skill view: the rows still held, live and copied, plus the totals. The
-- same columns, rounding and outcome rule as before.
do $migration$
declare
  v_target text;
  v_opts   text;
begin
  if to_regclass('public.derived_model_forecast') is null
     or to_regclass('public.derived_model_forecast_scored') is null
     or to_regclass('public.derived_city_day_features') is null then return; end if;
  if to_regclass('public.v_model_forecast_skill_live') is not null then
    v_target := 'v_model_forecast_skill_live';
  elsif to_regclass('public.v_model_forecast_skill') is not null
        and to_regclass('public.mv_model_forecast_skill') is null then
    v_target := 'v_model_forecast_skill';
  else
    return;
  end if;
  select coalesce(' with (' || array_to_string(c.reloptions, ', ') || ')', '') into v_opts
    from pg_class c where c.oid = to_regclass('public.' || v_target);
  -- the view may be read as its caller: whoever reads the scored copy reads the totals
  execute format($v$create or replace view public.%I%s as
    with parts as (
      select m.city_key, m.lead_days, count(*) as n,
             sum(abs(m.predicted_max_c - o.max_c)) as sum_abs, sum(m.predicted_max_c - o.max_c) as sum_err,
             count(abs(m.nws_max_c - o.max_c)) as n_nws, sum(abs(m.nws_max_c - o.max_c)) as sum_abs_nws,
             count(abs(m.prev_max_c - o.max_c)) as n_prev, sum(abs(m.prev_max_c - o.max_c)) as sum_abs_prev,
             count(o.max_c) as n_out
        from (select city_key, lead_days, for_date, predicted_max_c, nws_max_c, prev_max_c
                from public.derived_model_forecast
              union all
              select city_key, lead_days, for_date, predicted_max_c, nws_max_c, prev_max_c
                from public.derived_model_forecast_scored) m
        join public.derived_city_day_features o
          on o.city_key = m.city_key and o.obs_date = m.for_date and o.n_obs >= 12
       where m.predicted_max_c is not null
       group by m.city_key, m.lead_days
      union all
      select city_key, lead_days, n, sum_abs, sum_err, n_nws, sum_abs_nws, n_prev, sum_abs_prev, n
        from public.derived_model_skill_totals
    ), t as (
      select city_key, lead_days, sum(n) as n,
             sum(sum_abs) / nullif(sum(n_out), 0) as mae, sum(sum_err) / nullif(sum(n_out), 0) as bias,
             sum(sum_abs_nws) / nullif(sum(n_nws), 0) as nws, sum(sum_abs_prev) / nullif(sum(n_prev), 0) as prev
        from parts group by city_key, lead_days
    )
    select city_key, lead_days, n::int as n_days,
           round(mae, 2) as model_mae_c, round(bias, 2) as model_bias_c,
           round(nws, 2) as nws_mae_c, round(prev, 2) as persistence_mae_c,
           (mae < nws) as beat_nws, (mae < prev) as beat_persistence
      from t$v$, v_target, v_opts);
  execute $g$grant select on public.derived_model_skill_totals to service_role$g$;
end $migration$;

-- What the nightly archive job calls before it exports model_predictions.
create or replace function public.fold_model_skill()
returns jsonb language sql security definer set search_path = public, pg_temp as
$fn$ select public.fold_model_skill_scored(14, false) $fn$;
revoke all on function public.fold_model_skill() from public, anon, authenticated;
grant execute on function public.fold_model_skill() to service_role;
