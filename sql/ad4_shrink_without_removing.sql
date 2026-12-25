-- SMALLER FILES, NOT ONE ROW REMOVED (Hassan, 25 Dec: the migration "needs to
-- be done before dec 28 so keep moving").
--
-- Measured on the live database on 25 Dec, 22:47-23:15 UTC: 619.1 MiB in all.
--
-- 1. resolution_verdict_tallies (14.9 MiB: 8.6 rows, 6.2 key) stored every
--    condition id twice, in the row and in the key, though the row's band_id
--    already names the band that carries it. The column goes; the key is
--    (band_id, settled_yes). The three readers (v_venue_band_resolution,
--    v_venue_market_resolution, v_proven_conditions), the re-insert guard and
--    prune_resolution_verdicts read the condition from the band. This file
--    refuses to run if any tally's condition is not its band's, copies all
--    three views first, and compares them after, both ways: one row of
--    difference rolls everything back.
-- 2. idx_bands_token (6.4 MiB: a btree of 77-digit token ids, used only for
--    equality) becomes a hash index on the same column.
-- 3. Two indexes go: idx_signals_dedupe where it is the plain (not unique)
--    one (0 scans since 30 Nov) and fact_band_prob (75 scans since 30 Nov).
-- 4. derived_city_prediction_validation held 27.0 MiB of toast for 12.8 MiB of
--    reports: each run writes new copies before the old ones are vacuumed. Its
--    autovacuum now starts after a run instead of after a fifth of the table.
-- 5. pg_catalog, the database's own tables, held 35.5 MiB and was in no
--    rewrite round. Its tables of 512 KiB or more are rewritten twice: minutes
--    after this applies, and on 27 Dec after the last round. Only where the
--    role owns the database (which is what lets it). The jobs are named
--    ad4_rewrite_dec_..., so the 27 Dec 23:50 UTC cleanup removes them.
--
-- What each step frees is not measured until it has run. Idempotent.

-- ---------------------------------------------------------------------------
-- 1. The tallies
-- ---------------------------------------------------------------------------
do $migration$
declare
  v_diff bigint;
begin
  if to_regclass('public.resolution_verdict_tallies') is null then return; end if;
  if not exists (select 1 from pg_attribute
                  where attrelid='public.resolution_verdict_tallies'::regclass
                    and attname='condition_id' and not attisdropped) then
    return;
  end if;
  perform set_config('lock_timeout','5s',true);
  lock table public.resolution_verdicts in share row exclusive mode;
  lock table public.resolution_verdict_tallies in access exclusive mode;
  if exists (select 1 from public.resolution_verdict_tallies t
               left join public.bands b on b.band_id=t.band_id
              where b.condition_id is distinct from t.condition_id) then
    raise exception 'shrink_without_removing: a tally''s condition is not its band''s; nothing changed';
  end if;

  create temp table shrink_before_band on commit drop as select * from public.v_venue_band_resolution;
  create temp table shrink_before_market on commit drop as select * from public.v_venue_market_resolution;
  create temp table shrink_before_proven on commit drop as select * from public.v_proven_conditions;

  execute $f$create or replace function arbdesk_private.verdict_already_tallied()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if exists (select 1
               from public.bands r
               join public.resolution_verdict_tallies t on t.band_id = r.band_id
              where r.condition_id = new.condition_id
                and r.token_yes = new.token_yes
                and r.token_no = new.token_no
                and new.captured_at = any (t.captured_ats)) then
    return null;
  end if;
  return new;
end $$
$f$;
  revoke all on function arbdesk_private.verdict_already_tallied() from public;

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
    on b.condition_id = r.condition_id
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
  from public.bands tr
  join public.resolution_verdict_tallies t on t.band_id=tr.band_id
  cross join lateral unnest(t.captured_ats) as c(captured_at)
  where tr.condition_id=b.condition_id and tr.token_yes=b.token_yes and tr.token_no=b.token_no
 ) e
 having count(*)>0
) r on true
group by m.market_id,m.city_key,m.resolution_date$view$;

  execute $view$create or replace view public.v_proven_conditions
with (security_invoker = true)
as
select v.condition_id from public.resolution_verdicts v
union
select b.condition_id from public.resolution_verdict_tallies t
  join public.bands b on b.band_id=t.band_id$view$;

  -- drops the old key with it
  alter table public.resolution_verdict_tallies drop column condition_id;
  alter table public.resolution_verdict_tallies add primary key (band_id, settled_yes);
  analyze public.resolution_verdict_tallies;
  comment on table public.resolution_verdict_tallies is
  'The venue verdicts that left resolution_verdicts through the verified archive (dataset verdicts), counted: per band and winner (settled_yes: the YES token won), the capture time of every verdict that left; the condition and tokens are the band''s. v_venue_band_resolution, v_venue_market_resolution and v_proven_conditions read these with the ledger, so the venue''s answer is unchanged. Written only by prune_resolution_verdicts (sql/ad4_shrink_without_removing.sql).';

  select count(*) into v_diff from (
    (select * from public.v_venue_band_resolution except all select * from shrink_before_band)
    union all
    (select * from shrink_before_band except all select * from public.v_venue_band_resolution)) x;
  if v_diff<>0 then raise exception 'shrink_without_removing: v_venue_band_resolution differs in % rows', v_diff; end if;
  select count(*) into v_diff from (
    (select * from public.v_venue_market_resolution except all select * from shrink_before_market)
    union all
    (select * from shrink_before_market except all select * from public.v_venue_market_resolution)) x;
  if v_diff<>0 then raise exception 'shrink_without_removing: v_venue_market_resolution differs in % rows', v_diff; end if;
  select count(*) into v_diff from (
    (select * from public.v_proven_conditions except all select * from shrink_before_proven)
    union all
    (select * from shrink_before_proven except all select * from public.v_proven_conditions)) x;
  if v_diff<>0 then raise exception 'shrink_without_removing: v_proven_conditions differs in % rows', v_diff; end if;
end $migration$;

-- As sql/ad4_settlement_history.sql wrote it, but for the tally's key.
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
  insert into public.resolution_verdict_tallies as t (band_id,settled_yes,captured_ats)
  select (select b.band_id from public.bands b
           where b.condition_id=p.condition_id and b.token_yes=p.token_yes and b.token_no=p.token_no
           order by b.band_id limit 1),
         p.winning_token=p.token_yes,
         array_agg(p.captured_at order by p.captured_at)
    from public.v_prunable_resolution_verdicts p
   where p.captured_at<v_before
   group by p.condition_id,p.token_yes,p.token_no,p.winning_token
  on conflict (band_id,settled_yes) do update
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
-- 2 and 3. Indexes
-- ---------------------------------------------------------------------------
do $migration$
begin
  perform set_config('lock_timeout','5s',true);
  if exists (select 1 from pg_index i join pg_class c on c.oid=i.indexrelid
               join pg_class t on t.oid=i.indrelid join pg_am a on a.oid=c.relam
              where t.oid=to_regclass('public.bands') and c.relname='idx_bands_token'
                and a.amname='btree' and not i.indisunique
                and pg_get_indexdef(i.indexrelid) like '%USING btree (token_yes)') then
    create index idx_bands_token_hash on public.bands using hash (token_yes);
    drop index public.idx_bands_token;
    alter index public.idx_bands_token_hash rename to idx_bands_token;
  end if;
  if exists (select 1 from pg_index i where i.indexrelid=to_regclass('public.idx_signals_dedupe')
                and not i.indisunique) then
    drop index public.idx_signals_dedupe;
  end if;
  drop index if exists public.fact_band_prob;
end $migration$;

-- ---------------------------------------------------------------------------
-- 4. The validation reports' old copies are vacuumed after each run
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regclass('public.derived_city_prediction_validation') is null then return; end if;
  alter table public.derived_city_prediction_validation set (
    autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0, autovacuum_vacuum_threshold=100);
  if (select reltoastrelid from pg_class where oid='public.derived_city_prediction_validation'::regclass)<>0 then
    alter table public.derived_city_prediction_validation set (
      toast.autovacuum_enabled=true, toast.autovacuum_vacuum_scale_factor=0, toast.autovacuum_vacuum_threshold=500);
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 5. The database's own tables are rewritten twice
-- ---------------------------------------------------------------------------
do $ad4$
declare
  v_starts timestamptz[] := array[date_trunc('minute', now()) + interval '5 minutes',
                                  timestamptz '2026-12-27 11:00:00+00'];
  v_tables text[];
  v_at timestamptz;
  v_i int;
  v_n int;
  t text;
begin
  if to_regclass('cron.job') is null then
    raise notice 'catalog_rewrite: pg_cron is not installed; nothing scheduled';
    return;
  end if;
  if exists (select 1 from cron.job where jobname like 'ad4\_rewrite\_dec\_cat%') then
    raise notice 'catalog_rewrite: already scheduled; nothing changed';
    return;
  end if;
  if (select pg_get_userbyid(datdba) from pg_database where datname=current_database()) <> current_user then
    raise notice 'catalog_rewrite: % does not own the database; nothing scheduled', current_user;
    return;
  end if;
  select array_agg(format('%I.%I', 'pg_catalog', c.relname) order by pg_total_relation_size(c.oid) desc, c.relname)
    into v_tables
    from pg_class c
   where c.relnamespace='pg_catalog'::regnamespace and c.relkind='r' and not c.relisshared
     and pg_total_relation_size(c.oid) >= 512 * 1024;
  if v_tables is null then return; end if;
  for v_i in 1..2 loop
    v_at := v_starts[v_i];
    -- after the 27 Dec 23:50 UTC cleanup a dated job would fire again next year
    continue when now() > v_at - interval '1 minute' or v_at > timestamptz '2026-12-27 20:00:00+00';
    v_n := 0;
    foreach t in array v_tables loop
      -- never in minutes 30-49, when the hourly clock's jobs write
      while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
        v_at := v_at + interval '1 minute';
      end loop;
      v_n := v_n + 1;
      perform cron.schedule(
        format('ad4_rewrite_dec_cat%s_%s', v_i, v_n),
        format('%s %s %s %s *',
               extract(minute from (v_at at time zone 'UTC'))::int,
               extract(hour   from (v_at at time zone 'UTC'))::int,
               extract(day    from (v_at at time zone 'UTC'))::int,
               extract(month  from (v_at at time zone 'UTC'))::int),
        format('VACUUM (FULL, ANALYZE) %s', t));
      v_at := v_at + interval '1 minute';
    end loop;
    v_at := v_at + interval '3 minutes';
    while extract(minute from (v_at at time zone 'UTC'))::int between 30 and 49 loop
      v_at := v_at + interval '1 minute';
    end loop;
    perform cron.schedule(
      format('ad4_rewrite_dec_cat%s_size', v_i),
      format('%s %s %s %s *',
             extract(minute from (v_at at time zone 'UTC'))::int,
             extract(hour   from (v_at at time zone 'UTC'))::int,
             extract(day    from (v_at at time zone 'UTC'))::int,
             extract(month  from (v_at at time zone 'UTC'))::int),
      format($q$select public.log_ingest('rewrite_rounds', 'ok', %s, jsonb_build_object('round', %L) || public.storage_pressure())$q$,
             v_n, 'cat'||v_i));
  end loop;
end
$ad4$;
notify pgrst, 'reload schema';
