-- THE HIT TOURNAMENT'S FROZEN FORECASTS KEEP 11 DAYS, NOT 41 (29 Dec; Hassan,
-- 25 Dec: "get it under 500 by 31 Dec").
--
-- 5.5 MiB and 23,085 rows on 29 Dec (storage notebook, 08:39 UTC). The 41 was
-- the mirror's: it copied a day 40 days after it, because on 28 Sep the weather
-- tables held a day for 60. They keep 3 (forecasts) and 2 (models) now, and
-- freeze_hit_forecasts rewrites only the days they hold, so a day is final
-- within the mirror's usual 9 days. mirror_to_repo.py copies it at 9 from this
-- change, and the archive takes it at 11.
--
-- The one reader of older days, hit_tournament.py (120 days, off today), reads
-- them from the archive (scripts/forecast_history.py), as it already did for
-- days past 41. Every other guard of prune_hit_forecasts is unchanged: a day a
-- forecast table still holds, a row frozen since yesterday's UTC midnight, a
-- count that differs, or a signed dataset refuses. What this frees is not
-- measured until it has run. Idempotent.

create or replace function public.prune_hit_forecasts(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_gone bigint;
  v_fc_from date; v_models_from date;
begin
  if p_keep_days is null or p_keep_days<11 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 11: the mirror copies a day once it is 9 days old');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('hit_forecasts','derived_hit_forecasts')) then
    return jsonb_build_object('ok',false,'error','a signed hit forecast dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_hit_forecasts') is null then
    return jsonb_build_object('ok',false,'error','derived_hit_forecasts is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.derived_hit_forecasts in share row exclusive mode;
  end if;
  -- freeze_hit_forecasts rewrites every day its source table still holds:
  -- a pruned day either table holds would come back.
  if to_regclass('public.weather_forecasts') is not null then
    execute 'select min(for_date) from public.weather_forecasts' into v_fc_from;
  end if;
  if to_regclass('public.weather_forecast_models') is not null then
    execute 'select min(for_date) from public.weather_forecast_models' into v_models_from;
  end if;
  select count(*),count(*) filter(where frozen_at >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_hit_forecasts where for_date<v_before;
  if (v_fc_from is not null and v_fc_from<v_before) or (v_models_from is not null and v_models_from<v_before) then
    return jsonb_build_object('ok',false,'error','a forecast table still holds days before the cutoff; freeze_hit_forecasts would write them back',
                              'would_delete',v_doomed);
  end if;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  delete from public.derived_hit_forecasts f where f.for_date<v_before;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed then
    raise exception 'prune_hit_forecasts: counted %, deleted %; rollback',v_doomed,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every removed frozen forecast');
end $fn$;
revoke all on function public.prune_hit_forecasts(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_hit_forecasts(integer,boolean,date,bigint) to service_role;

do $migration$
begin
  if to_regclass('public.v_prunable_hit_forecasts') is null then return; end if;
  comment on view public.v_prunable_hit_forecasts is
    'The hit tournament''s frozen forecasts with the five-column key joined into one to page on; the caller cuts on for_date (11 days at least: the mirror copies a day once it is 9 days old; hit_tournament reads older days from the archive). What the archive exports and prune_hit_forecasts deletes. Service role only.';
end $migration$;
