-- SETTLEMENT HISTORY TO THE ARCHIVE (20 Dec; Hassan, 15 Dec: "Supabase keeps
-- recent data only, full history in the private archive, the platform reads
-- history from the archive"; 18 Dec: move all history out of Supabase before
-- 28 Dec).
--
-- Two parts. Nothing is dropped but one materialized copy that is rebuilt
-- bounded under its own name; every reader below gets the same rows it got.
--
-- 1. resolution_verdicts, the venue's verdict ledger (append-only), keeps 14
--    days by captured_at; older verdicts leave through the verified archive
--    (dataset `verdicts`) and are counted, before they leave, in
--    resolution_verdict_tallies: per verdict triple (condition, YES token, NO
--    token) and winner, one representative band and the capture time of every
--    verdict that left. A tally row is the left verdicts themselves, minus the
--    columns no reader reads (proof_id, source, recorded_at, the three long
--    token strings; the archive and the private mirror keep those).
--
--    Every reader of the ledger, read one by one (docs/PLAN_PROGRESS.md,
--    20 Dec):
--      * v_venue_band_resolution      every band's verdicts, grouped. Now the
--                                     ledger's rows plus each tally expanded
--                                     back into one row per capture time,
--                                     joined to every band of its triple as
--                                     the ledger was: the same rows in, the
--                                     same grouping, the same answer.
--      * v_venue_market_resolution    the same per-band verdicts, through a
--                                     lateral; the same union inside it.
--      * scripts/paper_settlement.py  _proven(): which conditions hold any
--        (and confirm_queue.py)       verdict. Now v_proven_conditions, the
--                                     ledger's conditions and the tallies'.
--      * v_prunable_resolution_evidence (sql/ad4_74): a proof may leave once
--                                     the ledger holds its verdict. A verdict
--                                     whose proof is still in
--                                     paper_resolution_evidence is never
--                                     offered here, so that check never loses
--                                     its row.
--      * data_freshness_spec (sql/ad4_39) reads max(captured_at): the newest
--                                     verdict is never offered.
--      * scripts/restore_verdicts.py  offers every archived verdict back each
--                                     night; a verdict already counted in a
--                                     tally is dropped on insert (trigger
--                                     below), so it is never counted twice.
--      * the private mirror (append by recorded_at) and the legacy recovery
--        packets copy what the ledger holds; neither reads it back.
--    The three views run as their caller (security_invoker); the browser
--    reads the tallies' four columns, as it reads the ledger's verdict
--    columns.
--
-- 2. mv_venue_band_resolution, the hourly stored copy of
--    v_venue_band_resolution, is read by one view, v_prediction_ladder_bands,
--    which reads bands whose market resolves from current_date-45. It now
--    holds bands whose market resolves from current_date-50 (five days of
--    margin for the hourly refresh and any session time zone). The live view
--    keeps every band. The copy is rebuilt under the same name and its unique
--    index, its dependent views re-pointed with their own definitions and
--    options, and the old copy dropped; if any step fails, nothing of this
--    part changes and a warning says so.
--
-- Left out on purpose (docs/PLAN_PROGRESS.md, 20 Dec): bands, markets
-- (rules_text included) and fact_band_outcome stay whole. Each is read by
-- dozens of views, functions and scripts across their whole history, and
-- fact_band_outcome is itself the compact frozen record of every outcome.
--
-- Idempotent and re-runnable. A database without the ledger (a fresh install
-- from sql/ alone) leaves part 1 out and the prune refuses.

-- ---------------------------------------------------------------------------
-- 1a. The tallies
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.resolution_verdicts') is null or to_regclass('public.bands') is null then
    return;
  end if;
  execute $t$create table if not exists public.resolution_verdict_tallies (
  condition_id  text          not null,
  band_id       uuid          not null references public.bands(band_id),
  settled_yes   boolean       not null,
  captured_ats  timestamptz[] not null check (cardinality(captured_ats) > 0),
  tallied_at    timestamptz   not null default clock_timestamp(),
  primary key (condition_id, band_id, settled_yes)
)$t$;
  execute $c$comment on table public.resolution_verdict_tallies is
  'The venue verdicts that left resolution_verdicts through the verified archive (dataset verdicts), counted: per verdict triple (condition, the band''s YES and NO tokens) and winner (settled_yes: the YES token won), the lowest band_id of that triple and the capture time of every verdict that left. v_venue_band_resolution, v_venue_market_resolution and v_proven_conditions read these with the ledger, so the venue''s answer is unchanged. Written only by prune_resolution_verdicts (sql/ad4_settlement_history.sql).'$c$;
  alter table public.resolution_verdict_tallies enable row level security;
  revoke all on public.resolution_verdict_tallies from public, anon, authenticated, service_role;
  grant select on public.resolution_verdict_tallies to service_role;
  grant select (condition_id, band_id, settled_yes, captured_ats)
    on public.resolution_verdict_tallies to anon, authenticated;
  drop policy if exists resolution_verdict_tallies_safe_read on public.resolution_verdict_tallies;
  create policy resolution_verdict_tallies_safe_read on public.resolution_verdict_tallies
    for select to anon, authenticated using (true);
end $migration$;

-- ---------------------------------------------------------------------------
-- 1b. A verdict already counted in a tally is not inserted again.
-- restore_verdicts.py offers every archived verdict back every night with
-- ON CONFLICT DO NOTHING; once its ledger row has left, nothing would conflict
-- and the views would count it twice. The key is the ledger's own: the triple
-- and the capture time.
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.resolution_verdict_tallies') is null then return; end if;
  execute $f$create or replace function arbdesk_private.verdict_already_tallied()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if exists (select 1
               from public.resolution_verdict_tallies t
               join public.bands r on r.band_id = t.band_id
              where t.condition_id = new.condition_id
                and r.token_yes = new.token_yes
                and r.token_no = new.token_no
                and new.captured_at = any (t.captured_ats)) then
    return null;
  end if;
  return new;
end $$
$f$;
  revoke all on function arbdesk_private.verdict_already_tallied() from public;
  drop trigger if exists resolution_verdicts_tallied_once on public.resolution_verdicts;
  create trigger resolution_verdicts_tallied_once before insert on public.resolution_verdicts
    for each row execute function arbdesk_private.verdict_already_tallied();
end $migration$;

-- ---------------------------------------------------------------------------
-- 1c. The two resolution views read the ledger and the tallies. Same columns,
-- same grouping, same security_invoker as 20260924030000 and 20261025195719.
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.resolution_verdict_tallies') is null then return; end if;
  execute $view$create or replace view public.v_venue_band_resolution
with (security_invoker = true)
as
with matched as (
  select b.band_id, b.market_id, b.condition_id, b.token_yes, b.token_no,
         e.proof_id, e.winning_token, e.captured_at
  from public.bands b
  join public.resolution_verdicts e
    on e.condition_id = b.condition_id
   and e.token_yes = b.token_yes
   and e.token_no = b.token_no
  union all
  -- the verdicts that left through the archive, one row per capture time,
  -- matched to every band of their triple as the ledger's rows are
  select b.band_id, b.market_id, b.condition_id, b.token_yes, b.token_no,
         null::text as proof_id,
         case when t.settled_yes then r.token_yes else r.token_no end as winning_token,
         c.captured_at
  from public.resolution_verdict_tallies t
  join public.bands r on r.band_id = t.band_id
  join public.bands b
    on b.condition_id = t.condition_id
   and b.token_yes = r.token_yes
   and b.token_no = r.token_no
  cross join lateral unnest(t.captured_ats) as c(captured_at)
), summarized as (
  select band_id, market_id, condition_id, token_yes, token_no,
         count(*)::integer as evidence_count,
         count(distinct winning_token)::integer as winner_count,
         max(captured_at) as confirmed_at,
         min(winning_token) as winning_token
  from matched
  group by band_id, market_id, condition_id, token_yes, token_no
)
select band_id, market_id, condition_id, token_yes, token_no,
       evidence_count, confirmed_at,
       case when winner_count = 1 then winning_token end as winning_token,
       case when winner_count = 1 then winning_token = token_yes end as settled_yes,
       case when winner_count = 1 then 'confirmed' else 'disputed' end as resolution_state
from summarized$view$;

  execute $view$create or replace view public.v_venue_market_resolution
with (security_invoker = true)
as
select m.market_id,m.city_key,m.resolution_date,
 count(b.band_id)::integer band_count,
 count(*) filter(where r.resolution_state='confirmed')::integer confirmed_bands,
 count(*) filter(where r.resolution_state='disputed')::integer disputed_bands,
 count(*) filter(where r.resolution_state='confirmed' and r.settled_yes)::integer yes_winners,
 max(r.confirmed_at) confirmed_at,
 case when count(b.band_id)=0 then 'missing_bands'
 when count(*) filter(where r.resolution_state='disputed')>0 then 'disputed'
 when count(*) filter(where r.resolution_state='confirmed')=count(b.band_id)
 and count(*) filter(where r.resolution_state='confirmed' and r.settled_yes)=1 then 'confirmed'
 when count(*) filter(where r.resolution_state='confirmed')>0 then 'partial'
 else 'unverified' end resolution_state,
 (array_agg(b.band_id order by b.band_id) filter(where r.resolution_state='confirmed' and r.settled_yes))[1] winning_band_id
from public.markets m
left join public.bands b on b.market_id=m.market_id
left join lateral (
 select max(e.captured_at) confirmed_at,
 case when count(distinct e.winning_token)=1 then min(e.winning_token)=b.token_yes end settled_yes,
 case when count(distinct e.winning_token)=1 then 'confirmed' else 'disputed' end resolution_state
 from (
  select v.winning_token, v.captured_at
  from public.resolution_verdicts v
  where v.condition_id=b.condition_id and v.token_yes=b.token_yes and v.token_no=b.token_no
  union all
  select case when t.settled_yes then tr.token_yes else tr.token_no end, c.captured_at
  from public.resolution_verdict_tallies t
  join public.bands tr on tr.band_id=t.band_id
  cross join lateral unnest(t.captured_ats) as c(captured_at)
  where t.condition_id=b.condition_id and tr.token_yes=b.token_yes and tr.token_no=b.token_no
 ) e
 having count(*)>0
) r on true
group by m.market_id,m.city_key,m.resolution_date$view$;

  -- Which conditions hold any verdict: what the settlement sweep and the
  -- confirmation queue ask before calling the venue (paper_settlement._proven).
  execute $view$create or replace view public.v_proven_conditions
with (security_invoker = true)
as
select v.condition_id from public.resolution_verdicts v
union
select t.condition_id from public.resolution_verdict_tallies t$view$;
  execute $c$comment on view public.v_proven_conditions is
  'Every condition the venue has given a verdict for: the ledger''s and the tallies'' of verdicts that left through the archive. paper_settlement._proven reads it, so a verdict that left is not fetched again. Service role only.'$c$;
  revoke all on public.v_proven_conditions from public, anon, authenticated;
  grant select on public.v_proven_conditions to service_role;
end $migration$;

-- ---------------------------------------------------------------------------
-- 1d. What the archive exports and the prune deletes
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.resolution_verdict_tallies') is null
     or to_regclass('public.paper_resolution_evidence') is null then
    return;
  end if;
  execute $view$create or replace view public.v_prunable_resolution_verdicts
with (security_invoker=true) as
select jsonb_build_array(f.condition_id,f.token_yes,f.token_no,
         to_char(f.captured_at at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US'))::text as verdict_key,
       f.condition_id,f.token_yes,f.token_no,f.winning_token,f.captured_at,f.proof_id,f.source,f.recorded_at
from public.resolution_verdicts f
where exists(select 1 from public.bands b
              where b.condition_id=f.condition_id and b.token_yes=f.token_yes and b.token_no=f.token_no)
  and not exists(select 1 from public.paper_resolution_evidence e
                  where e.condition_id=f.condition_id and e.token_yes=f.token_yes
                    and e.token_no=f.token_no and e.captured_at=f.captured_at)
  and f.captured_at < (select max(n.captured_at) from public.resolution_verdicts n)$view$;
  execute $c$comment on view public.v_prunable_resolution_verdicts is
  'Venue verdicts that may leave the ledger, with the four-column key joined into one to page on: only a verdict some band carries (its tally needs a band), never one whose proof is still in paper_resolution_evidence (the evidence prune checks the ledger for it), never the newest (the freshness check reads it). The caller cuts on captured_at (7 days at least). What the archive exports and prune_resolution_verdicts deletes. Service role only.'$c$;
  revoke all on public.v_prunable_resolution_verdicts from public,anon,authenticated;
  grant select on public.v_prunable_resolution_verdicts to service_role;
end $migration$;

create or replace function public.prune_resolution_verdicts(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before timestamptz default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before timestamptz;
  v_unmirrored timestamptz := (date_trunc('day',now() at time zone 'UTC')-interval '1 day') at time zone 'UTC';
  v_doomed bigint; v_young bigint; v_triples bigint; v_gone bigint;
  v_counted_before bigint; v_counted_after bigint;
begin
  if p_keep_days is null or p_keep_days<7 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 7: the settlement sweep and the confirmation queue revisit a week of verdicts');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('verdicts','resolution_verdicts')) then
    return jsonb_build_object('ok',false,'error','a signed verdict dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_resolution_verdicts') is null
     or to_regclass('public.resolution_verdict_tallies') is null then
    return jsonb_build_object('ok',false,'error','resolution_verdicts is not installed here');
  end if;
  v_before := least(coalesce(p_before,now()-make_interval(days=>p_keep_days)),
                    now()-make_interval(days=>p_keep_days));
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    perform pg_advisory_xact_lock(hashtextextended('arbdesk:prune-resolution-verdicts',0));
    lock table public.resolution_verdicts in share row exclusive mode;
    lock table public.resolution_verdict_tallies in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where recorded_at >= v_unmirrored),
         count(distinct jsonb_build_array(condition_id,token_yes,token_no))
    into v_doomed,v_young,v_triples
    from public.v_prunable_resolution_verdicts where captured_at<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before,
                              'triples',v_triples);
  end if;
  -- Count first: every verdict about to leave goes into its triple's tally.
  select coalesce(sum(cardinality(captured_ats)),0) into v_counted_before
    from public.resolution_verdict_tallies;
  insert into public.resolution_verdict_tallies as t (condition_id,band_id,settled_yes,captured_ats)
  select p.condition_id,
         (select b.band_id from public.bands b
           where b.condition_id=p.condition_id and b.token_yes=p.token_yes and b.token_no=p.token_no
           order by b.band_id limit 1),
         p.winning_token=p.token_yes,
         array_agg(p.captured_at order by p.captured_at)
    from public.v_prunable_resolution_verdicts p
   where p.captured_at<v_before
   group by p.condition_id,p.token_yes,p.token_no,p.winning_token
  on conflict (condition_id,band_id,settled_yes) do update
    set captured_ats=(select array_agg(distinct x order by x) from unnest(t.captured_ats||excluded.captured_ats) x),
        tallied_at=clock_timestamp();
  select coalesce(sum(cardinality(captured_ats)),0) into v_counted_after
    from public.resolution_verdict_tallies;
  perform set_config('arbdesk.archiving','resolution_verdicts',true);
  delete from public.resolution_verdicts v
   using public.v_prunable_resolution_verdicts p
   where p.captured_at<v_before
     and v.condition_id=p.condition_id and v.token_yes=p.token_yes
     and v.token_no=p.token_no and v.captured_at=p.captured_at;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving','',true);
  if v_gone<>v_doomed or v_counted_after-v_counted_before<>v_doomed then
    raise exception 'prune_resolution_verdicts: counted %, tallied %, deleted %; rollback',
      v_doomed,v_counted_after-v_counted_before,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,'triples',v_triples,
                           'note','verified archive retains every removed verdict; resolution_verdict_tallies counts each one');
end $fn$;
revoke all on function public.prune_resolution_verdicts(integer,boolean,timestamptz,bigint) from public,anon,authenticated;
grant execute on function public.prune_resolution_verdicts(integer,boolean,timestamptz,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 2. The stored copy of the band verdicts holds what its one reader reads
-- ---------------------------------------------------------------------------
do $migration$
declare
  v_old regclass := to_regclass('public.mv_venue_band_resolution');
  v_dep record;
  v_opts text;
  v_def text;
begin
  if v_old is null or to_regclass('public.v_venue_band_resolution') is null
     or to_regclass('public.markets') is null then
    return;
  end if;
  -- Already bounded: a re-run changes nothing.
  if pg_get_viewdef(v_old) like '%resolution_date%' then return; end if;
  -- Only plain views can be re-pointed; anything else keeps the copy whole.
  if exists (select 1 from pg_depend d
               join pg_rewrite w on w.oid=d.objid
               join pg_class c on c.oid=w.ev_class
              where d.classid='pg_rewrite'::regclass and d.refobjid=v_old
                and c.oid<>v_old and c.relkind<>'v') then
    raise warning 'mv_venue_band_resolution left whole: a dependent is not a plain view';
    return;
  end if;
  begin
    execute 'alter materialized view public.mv_venue_band_resolution rename to mv_venue_band_resolution_whole';
    execute 'alter index if exists public.mv_vbr_band rename to mv_vbr_band_whole';
    execute $mv$create materialized view public.mv_venue_band_resolution as
select v.*
from public.v_venue_band_resolution v
where v.market_id in (select m.market_id from public.markets m
                       where m.resolution_date >= (current_date - 50))$mv$;
    execute 'create unique index mv_vbr_band on public.mv_venue_band_resolution (band_id)';
    for v_dep in
      select distinct c.oid, n.nspname, c.relname, c.reloptions
        from pg_depend d
        join pg_rewrite w on w.oid=d.objid
        join pg_class c on c.oid=w.ev_class
        join pg_namespace n on n.oid=c.relnamespace
       where d.classid='pg_rewrite'::regclass and d.refobjid=v_old and c.oid<>v_old
    loop
      select coalesce(' with ('||string_agg(o,', ')||')','') into v_opts from unnest(v_dep.reloptions) o;
      v_def := rtrim(btrim(pg_get_viewdef(v_dep.oid)),';');
      execute format('create or replace view %I.%I%s as %s', v_dep.nspname, v_dep.relname, v_opts,
                     replace(v_def,'mv_venue_band_resolution_whole','mv_venue_band_resolution'));
    end loop;
    execute 'drop materialized view public.mv_venue_band_resolution_whole';
    execute $c$comment on materialized view public.mv_venue_band_resolution is
  'v_venue_band_resolution with statistics, for bands whose market resolves from current_date-50 (its one reader, v_prediction_ladder_bands, reads from current_date-45). Refreshed hourly; the live view keeps every band and remains the source for anything that must see a settlement immediately (sql/ad4_settlement_history.sql).'$c$;
    execute 'revoke all on public.mv_venue_band_resolution from public';
    execute 'grant select on public.mv_venue_band_resolution to anon, authenticated, service_role';
    execute 'analyze public.mv_venue_band_resolution';
  exception when others then
    raise warning 'mv_venue_band_resolution left whole: %', sqlerrm;
  end;
end $migration$;

-- ---------------------------------------------------------------------------
-- Routine maintenance, the reclaim receipt and the watchdog's row
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['resolution_verdicts'] loop
    if to_regclass('public.'||t) is not null then
      execute format('alter table public.%I set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500)',t);
    end if;
  end loop;
end $$;

create or replace function public.request_reclaim(p_table text)
returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $$
declare
  v_allowed constant text[] := array[
    'research_captures','paper_resolution_evidence','book_snapshots','edges',
    'weather_observations','weather_forecasts','trades_observed','decisions',
    'paper_book_evidence','weather_forecast_features','signals',
    'weather_forecast_models','band_probabilities','derived_city_correlation',
    'derived_model_forecast','live_capture','derived_forecast_skill_model',
    'ingest_log','variant_shadow_checkpoints','prediction_checkpoints',
    's10_shadow_checkpoints','derived_band_day_volume','weather_resolution_attempts',
    'derived_forecast_latest','derived_forecast_skill','resolution_verdicts'];
begin
  if p_table is null or not(p_table=any(v_allowed)) then
    raise exception 'request_reclaim: % is not a table the archive prunes',p_table using errcode='22023';
  end if;
  perform public.log_ingest('request_reclaim','ok',0,
    jsonb_build_object('table',p_table,'mode','autovacuum','completed',false));
  return jsonb_build_object('ok',true,'table',p_table,'mode','autovacuum','completed',false);
end $$;
comment on function public.request_reclaim(text) is
  'Acknowledges ordinary autovacuum maintenance after archive pruning. Does not schedule a full rewrite or claim completed space reclamation.';
revoke all on function public.request_reclaim(text) from public, anon, authenticated;
grant execute on function public.request_reclaim(text) to service_role;

insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
  ('archive_verdicts', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;
