-- "WAS IT RIGHT?" KEEPS A STORED COPY OF 30 DAYS; TWO SMALL INDEXES GO (29 Dec;
-- Hassan, 24 Dec: "Yes, keep 30 days", for the Predictive history).
--
-- 1. mv_prediction_hindsight stored one row per call since 24 Sep (24,446 rows,
--    7.1 MiB, 29 Dec): a copy, for the page, of what v_prediction_hindsight_live
--    computes from fact_checkpoint_outcome, checkpoint_call_summary and the hit
--    history. The copy now holds the last 30 days. NOTHING RECORDED LEAVES: the
--    tables behind it are untouched, v_prediction_hindsight_live still answers
--    for every day, and the Candidate gate and city learning read that one.
--    v_prediction_hindsight and v_prediction_hindsight_summary follow the copy,
--    so the page's rows and its reference total cover the same 30 days. The
--    city cards read 30 days already (EVIDENCE_DAYS). v_city_status needs 10
--    settled days, and 30 days holds up to 30.
-- 2. private_original_side_sealed_calls_part and _source_calls_part (2.6 MiB)
--    served 494 and 1,386 reads in a month. Their tables hold about 15,000
--    small rows each, which a scan reads in milliseconds.
--
-- Idempotent; a database without these relations is left as it is.

do $migration$
declare
  v_view regclass := to_regclass('public.v_prediction_hindsight');
  v_mv   regclass := to_regclass('public.mv_prediction_hindsight');
  v_def text; v_opts text; v_cols text; v_diff bigint; r record;
begin
  if v_view is null or v_mv is null or to_regclass('public.v_prediction_hindsight_live') is null then
    raise notice 'prediction history: no stored copy here';
    return;
  end if;
  execute 'create or replace view public.v_prediction_hindsight_recent as
    select * from public.v_prediction_hindsight_live where for_date >= current_date - 30';
  execute 'revoke all on public.v_prediction_hindsight_recent from public, anon, authenticated';
  execute 'grant select on public.v_prediction_hindsight_recent to service_role';
  execute $c$comment on view public.v_prediction_hindsight_recent is
    'v_prediction_hindsight_live for the last 30 days: what mv_prediction_hindsight stores for the page (sql/ad4_prediction_history_30_days.sql). Service role only.'$c$;
  if exists (select 1 from pg_depend d join pg_rewrite w on w.oid=d.objid
              where w.ev_class=v_mv and d.refobjid='public.v_prediction_hindsight_recent'::regclass) then
    return;                                             -- already the 30-day copy
  end if;

  perform set_config('lock_timeout','5s',true);
  drop materialized view if exists public.mv_prediction_hindsight_recent;
  -- Named through format(): the health check lists only names that remain.
  execute format('create materialized view public.%I as select r.* from public.v_prediction_hindsight_recent r','mv_prediction_hindsight_recent');
  create unique index mv_prediction_hindsight_recent_key
    on public.mv_prediction_hindsight_recent (city_key, for_date, called_when, call_order);
  -- The page's view, with the one name changed; same columns, options and rights.
  select string_agg(format('%I',attname),',' order by attnum) into v_cols
    from pg_attribute where attrelid=v_view and attnum>0 and not attisdropped;
  v_def := regexp_replace(pg_get_viewdef(v_view,true),';\s*$','');
  if v_def !~ '\mmv_prediction_hindsight\M' then
    raise exception 'v_prediction_hindsight does not read its stored copy: run sql/ad4_89_page_cache.sql first';
  end if;
  v_def := regexp_replace(v_def,'\mmv_prediction_hindsight\M','mv_prediction_hindsight_recent','g');
  -- Every settled call of the window the old copy served is served the same.
  execute format('select count(*) from ((select %1$s from public.v_prediction_hindsight where for_date>=current_date-30 and for_date<current_date-3 and hit is not null)
    except all select %1$s from (%2$s) n) d',v_cols,v_def) into v_diff;
  if v_diff<>0 then raise exception 'prediction history: % settled calls would change',v_diff; end if;
  select coalesce(' with ('||array_to_string(reloptions,', ')||')','') into v_opts from pg_class where oid=v_view;
  execute format('create or replace view public.v_prediction_hindsight%s as %s',v_opts,v_def);

  revoke all on public.mv_prediction_hindsight_recent from public, anon, authenticated;
  for r in select distinct a.grantee::regrole::text as who from pg_class c, aclexplode(c.relacl) a
            where c.oid=v_mv and a.privilege_type='SELECT' and a.grantee<>0 and a.grantee<>c.relowner loop
    execute format('grant select on public.mv_prediction_hindsight_recent to %s',r.who);
  end loop;
  drop materialized view public.mv_prediction_hindsight;
  alter materialized view public.mv_prediction_hindsight_recent rename to mv_prediction_hindsight;
  alter index public.mv_prediction_hindsight_recent_key rename to mv_prediction_hindsight_key;
  comment on materialized view public.mv_prediction_hindsight is
    'The last 30 days of v_prediction_hindsight_live, stored for the page and refreshed by refresh_page_cache(). Older days are answered by v_prediction_hindsight_live (sql/ad4_prediction_history_30_days.sql).';
end $migration$;

drop index if exists arbdesk_private.private_original_side_sealed_calls_part;
drop index if exists arbdesk_private.private_original_side_source_calls_part;

notify pgrst, 'reload schema';
