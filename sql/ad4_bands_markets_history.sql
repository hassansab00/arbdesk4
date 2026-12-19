-- THE SETTLEMENT IDENTITY TABLES: OLD MARKETS' RULES TEXT LEAVES THROUGH THE
-- VERIFIED ARCHIVE; bands AND fact_band_outcome STAY WHOLE (25 Dec; Hassan,
-- 15 Dec: "Supabase keeps recent data only, full history in the private
-- archive, the platform reads history from the archive"; 18 Dec: all history
-- out of Supabase before 28 Dec, no shorter keep that loses history).
--
-- Three tables were looked at: bands, markets and fact_band_outcome. Rows of
-- none of them can leave (foreign keys and whole-history readers, below), so
-- this moves one column and removes nothing else:
--
-- 1. markets.rules_text of a market whose rules no database reader will read
--    again leaves through the verified archive (dataset market_rules: the
--    market's key, city, date, slug, the text, its two timestamps and its
--    sha256). The market row stays. market_rules_archived keeps, for every
--    market whose text left, the text's sha256 and length, written in the same
--    transaction as the update that clears it. The mirror already copies every
--    market, rules text included, CLOSED_AFTER_DAYS (9) after its date
--    (scripts/mirror_to_repo.py TABLES["markets"]); the keep here is 30.
--
--    Who reads markets.rules_text, read one by one (docs/PLAN_PROGRESS.md,
--    25 Dec), and why each is unchanged:
--
--    scripts/weather_outcomes.py:1066-1109   markets in the window (14 days
--      (_load_targets), 1262-1276 (_run)     daily, 3 intraday, any number by
--                                            hand); a city-day whose newest
--                                            evidence is verified is skipped
--                                            before its rules are read. The
--                                            view offers only such city-days.
--    sql/ad4_temperature_forward.sql:64-72,  scores every unscored call at any
--      316-350 (temperature_score)           age against the sha256 of its
--                                            market's current text. The view
--                                            offers no market with an
--                                            unscored call.
--    supabase/migrations/20261112133331      arbdesk_private.original_side_source
--      _original_side_ladder_encoding.sql:   reads the newest rule receipt
--      80-82                                 received by the call's freeze,
--                                            and markets.rules_text only when
--                                            there is none. It is reached by a
--                                            prediction_checkpoints call or a
--                                            day_max_day_ahead_calls call (never
--                                            pruned) on the market's band. The
--                                            view offers no market with such a
--                                            call and no receipt by its freeze.
--    sql/ad4_original_side_retire_sealed.sql register_original_side_call:
--      :402-409                              markets.rules_text only when the
--                                            packet has no rule receipt, the
--                                            same case.
--    sql/ad4_original_side_source_parts.sql  recomputes original_side_source:
--      :100                                  the same case.
--    supabase/migrations/20261030170827      record_missing_market_rules: a
--      _initial_market_rule_receipts.sql:23  blank text means "never received"
--                                            and it would record a new initial
--                                            receipt. Re-stated below with one
--                                            change: it refuses a market whose
--                                            text is in the archive. Its one
--                                            caller (scripts/market_rules.py:57,
--                                            via tick.py:555-560) asks for due
--                                            city-days only.
--    supabase/migrations/20261023171236      v_city_running_max: today's
--      _awc_contract_observation_receipts.sql markets only.
--      :58-78
--    scripts/contract_inputs.py:48           annotate(): v_priceable_markets,
--      (probability_engine.py:567-571)       open markets only.
--    n8n/P0.5_refresh_rules_text             closed=eq.false only; a market
--                                            whose day has ended stays closed
--                                            (20260923140000:66-84).
--    scripts/original_side_paper.py,         the venue's current rules for an
--      scripts/paper_worker.py               order being placed now.
--    tools/wxpredict/live_reader.py:285-297, research: the mirror's and the
--      pre_day_hourly.py:181-185,            definitions files, not the
--      temperature_live.py                   database.
--    Every other mention of rules_text in sql/ and supabase/migrations is a
--    comment, a column check (ad4_99_verify) or a payload field, not a read of
--    the column.
--
--    The view is stable for a night: a market enters it only on what was in
--    the database before today's UTC midnight (verified evidence, scores,
--    receipts), and can leave it only through a newer evidence row, which
--    makes the prune's count differ and the prune refuse.
--
-- 2. Exact duplicate indexes on the three tables, if any: an index whose
--    definition (method, columns, operator classes, collations, order, INCLUDE,
--    predicate, uniqueness) is identical to another's on the same table serves
--    no query the other does not. None is named in sql/ or
--    supabase/migrations (the tables' indexes were made by hand, except
--    fact_band_city and fact_band_prob in ad4_18), so which exist is read from
--    the catalog when this runs. The first of each identical group is kept (an
--    index behind a constraint first, then the oldest); one behind a
--    constraint, clustered, the replica identity, or not valid is never
--    dropped. What was dropped, with its size, goes to ingest_log
--    (job identity_indexes).
--
-- 3. identity_tables_receipt(): what each of the three tables holds (heap,
--    toast, every index with its size, scans and definition, live and dead
--    rows), what rules_text takes and what the archive may take, read from the
--    database when called. Logged once here (job identity_tables_receipt), so
--    the next step has numbers, not estimates.
--
-- Left out, and why (docs/PLAN_PROGRESS.md, 25 Dec):
--   * bands rows: eleven foreign keys point at them (paper_trades, signals,
--     ledger: ad4_paper_engine_columns.sql:91,113,140; markets.winning_band_id:
--     ad4_settlement.sql:125; resolution_verdict_tallies:
--     ad4_settlement_history.sql:77; paper_orders and paper_positions:
--     20260912083705:119,253; paper_position_settlements: 20260912083740:105;
--     book_capture_attempts: 20260913090000:26; edges, on delete cascade:
--     ad4_phase2.sql:215; strategy_conflicts: ad4_phase2.sql:302).
--   * markets rows: weather_resolution_attempts points at them
--     (20260913230000:10), and every settlement view reads them.
--   * bands' tokens and condition_id: v_venue_band_resolution joins every
--     tallied verdict back to its band by token_yes/token_no
--     (ad4_settlement_history.sql:151-159), verdict_already_tallied reads them
--     for every re-offered verdict (:110-117), and original_side_source and
--     register_original_side_call copy them into every original-side ladder
--     (20261112133331:78-80, ad4_original_side_retire_sealed.sql:410-412) for
--     any day_max call. Settlement, the scoreboards and the original-side
--     record would change.
--   * fact_band_outcome: the compact settled record; scripts/data_integrity.py
--     :28 signs it, calibration, databank and paper settlement read it, and
--     whole-history browser pages read it (v_probability_reliability on the
--     opportunities page, v_city_hit_history on the predictive page).
--
-- Idempotent and re-runnable. A database without weather_resolution_evidence
-- (a fresh install from sql/ alone) leaves the view out and the prune refuses.
-- Nothing is dropped but exact duplicate indexes.

-- ---------------------------------------------------------------------------
-- 1a. What left: the sha256 and length of every rules text the archive took
-- ---------------------------------------------------------------------------
create table if not exists public.market_rules_archived (
  market_id         uuid        primary key,
  rules_sha256      text        not null check (rules_sha256 ~ '^[0-9a-f]{64}$'),
  rules_bytes       integer     not null check (rules_bytes > 0),
  rules_fetched_at  timestamptz,
  archived_at       timestamptz not null default clock_timestamp()
);
comment on table public.market_rules_archived is
  'For every market whose rules_text left markets through the verified archive (dataset market_rules): the text''s sha256 (UTF-8) and length in bytes, and its rules_fetched_at. Written only by prune_market_rules, in the same transaction as the update that clears the text. Append-only; never pruned. Service role reads only (sql/ad4_bands_markets_history.sql).';

drop trigger if exists market_rules_archived_immutable on public.market_rules_archived;
create trigger market_rules_archived_immutable before update or delete on public.market_rules_archived
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists market_rules_archived_no_truncate on public.market_rules_archived;
create trigger market_rules_archived_no_truncate before truncate on public.market_rules_archived
  for each statement execute function arbdesk_private.immutable_record();
alter table public.market_rules_archived enable row level security;
revoke all on public.market_rules_archived from public, anon, authenticated, service_role;
grant select on public.market_rules_archived to service_role;

-- ---------------------------------------------------------------------------
-- 1b. What the archive exports and the prune clears
-- ---------------------------------------------------------------------------
-- A closed market whose text no database reader reads again (section 1 of the
-- header), with its text's sha256. The caller cuts on resolution_date (30 days
-- at least). Each clause is left out when its table is not installed, since
-- then nothing reads through it; without weather_resolution_evidence no view.
do $migration$
declare v text;
begin
  if to_regclass('public.markets') is null or to_regclass('public.weather_resolution_evidence') is null then
    return;
  end if;
  v := $view$create or replace view public.v_prunable_market_rules
with (security_invoker=true) as
select m.market_id,m.city_key,m.resolution_date,m.event_slug,m.rules_text,m.rules_fetched_at,
       m.rules_changed_at,encode(sha256(convert_to(m.rules_text,'UTF8')),'hex') as rules_sha256
  from public.markets m
 where m.rules_text is not null
   and m.closed is true
   and m.resolution_date is not null
   and m.resolution_date < (now() at time zone 'UTC')::date - 9
   and exists(select 1 from (select e.record_status,e.captured_at from public.weather_resolution_evidence e
                              where e.city_key=m.city_key and e.for_date=m.resolution_date
                              order by e.captured_at desc,e.evidence_id desc limit 1) newest
               where newest.record_status='verified'
                 and newest.captured_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC'))$view$;
  if to_regclass('public.temperature_calls') is not null and to_regclass('public.temperature_scores') is not null then
    v := v || $view$
   and not exists(select 1 from public.temperature_calls t
                   where t.market_id=m.market_id
                     and not exists(select 1 from public.temperature_scores s
                                     where s.call_id=t.call_id
                                       and s.scored_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')))$view$;
  end if;
  if to_regclass('public.day_max_day_ahead_calls') is not null and to_regclass('public.bands') is not null then
    v := v || $view$
   and not exists(select 1 from public.day_max_day_ahead_calls d
                    join public.bands b on b.band_id::text=d.record->>'top_band_id'
                   where b.market_id=m.market_id$view$
      || case when to_regclass('public.market_rule_receipts') is null then '' else $view$
                     and not exists(select 1 from public.market_rule_receipts rr
                                     where rr.market_id=m.market_id
                                       and rr.received_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
                                       and rr.received_at <= coalesce((d.record->>'frozen_at')::timestamptz,d.frozen_at))$view$ end
      || ')';
  end if;
  if to_regclass('public.prediction_checkpoints') is not null and to_regclass('public.bands') is not null then
    v := v || $view$
   and not exists(select 1 from public.prediction_checkpoints p
                    join public.bands b on b.band_id::text=p.top_band_id
                   where b.market_id=m.market_id$view$
      || case when to_regclass('public.market_rule_receipts') is null
                or not exists(select 1 from pg_attribute where attrelid='public.prediction_checkpoints'::regclass
                               and attname='frozen_at' and not attisdropped) then '' else $view$
                     and not exists(select 1 from public.market_rule_receipts rr
                                     where rr.market_id=m.market_id
                                       and rr.received_at < (date_trunc('day',now() at time zone 'UTC') at time zone 'UTC')
                                       and p.frozen_at is not null and rr.received_at <= p.frozen_at)$view$ end
      || ')';
  end if;
  execute v;
  execute $c$comment on view public.v_prunable_market_rules is
  'Closed markets whose rules_text no database reader reads again: the city-day''s newest weather evidence is verified (weather_outcomes skips it), every temperature call on the market is scored (temperature_score), and every original-side call that reaches the market has a rule receipt by its freeze (original_side_source reads the text only without one); all as of today''s UTC midnight. The caller cuts on resolution_date (30 days at least). What the archive exports (dataset market_rules) and prune_market_rules clears. Service role only.'$c$;
  revoke all on public.v_prunable_market_rules from public,anon,authenticated;
  grant select on public.v_prunable_market_rules to service_role;
end $migration$;

create or replace function public.prune_market_rules(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  v_before date;
  -- The mirror copies a market CLOSED_AFTER_DAYS (9) after its date.
  v_unmirrored date := current_date - 9;
  v_doomed bigint; v_young bigint; v_kept bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days<30 then
    return jsonb_build_object('ok',false,'error','keep_days must be at least 30: weather_outcomes revisits 14 days and the mirror copies a market 9 days after its date');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok',false,'error','p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok',false,'error','p_expected_rows is required for a committed prune');
  end if;
  if exists(select 1 from public.proprietary_data_manifests
            where dataset in ('market_rules','markets')) then
    return jsonb_build_object('ok',false,'error','a signed markets dataset requires archive-aware verification');
  end if;
  if to_regclass('public.v_prunable_market_rules') is null then
    return jsonb_build_object('ok',false,'error','markets or weather_resolution_evidence is not installed here');
  end if;
  v_before := least(coalesce(p_before,current_date-p_keep_days),current_date-p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout','2s',true);
    lock table public.markets in share row exclusive mode;
  end if;
  select count(*),count(*) filter(where resolution_date >= v_unmirrored)
    into v_doomed,v_young from public.v_prunable_market_rules where resolution_date<v_before;
  if v_young>0 then
    return jsonb_build_object('ok',false,'error','rows have not reached the mirror','would_delete',v_doomed);
  end if;
  if p_expected_rows is not null and v_doomed<>p_expected_rows then
    return jsonb_build_object('ok',false,'error','archive row count mismatch','would_delete',v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok',true,'dry_run',true,'would_delete',v_doomed,'older_than',v_before);
  end if;
  -- The hash and length first, from the same rows the update takes.
  insert into public.market_rules_archived (market_id,rules_sha256,rules_bytes,rules_fetched_at)
  select v.market_id,v.rules_sha256,octet_length(convert_to(v.rules_text,'UTF8')),v.rules_fetched_at
    from public.v_prunable_market_rules v
   where v.resolution_date<v_before;
  get diagnostics v_kept = row_count;
  update public.markets m set rules_text=null
    from public.market_rules_archived a
   where a.market_id=m.market_id
     and m.resolution_date<v_before
     and m.rules_text is not null
     and encode(sha256(convert_to(m.rules_text,'UTF8')),'hex')=a.rules_sha256;
  get diagnostics v_gone = row_count;
  if v_gone<>v_doomed or v_kept<>v_doomed then
    raise exception 'prune_market_rules: counted %, recorded %, cleared %; rollback',v_doomed,v_kept,v_gone;
  end if;
  return jsonb_build_object('ok',true,'deleted',v_gone,'older_than',v_before,
                           'note','verified archive retains every cleared rules text; the market row stays and market_rules_archived keeps its sha256 and length');
end $fn$;
comment on function public.prune_market_rules(integer,boolean,date,bigint) is
  'Clears markets.rules_text for the markets v_prunable_market_rules offers dated before the cutoff, once the archive (dataset market_rules) holds them: 30-day floor, explicit dry run, the archive''s exact count for a commit, no signed markets dataset, no market the mirror may not have copied yet, a two-second lock limit and a lock, the sha256 and length recorded first, and a count check that rolls back. The market row stays (sql/ad4_bands_markets_history.sql).';
revoke all on function public.prune_market_rules(integer,boolean,date,bigint) from public,anon,authenticated;
grant execute on function public.prune_market_rules(integer,boolean,date,bigint) to service_role;

-- ---------------------------------------------------------------------------
-- 1c. record_missing_market_rules as 20261030170827 installed it, with one
--     change: a market whose text is in the archive is not "missing rules".
-- ---------------------------------------------------------------------------
do $migration$
begin
  if to_regprocedure('public.record_missing_market_rules(uuid,text,text)') is null then return; end if;
  execute $f$create or replace function public.record_missing_market_rules(p_market uuid,p_slug text,p_rules text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare m public.markets; stamp timestamptz:=clock_timestamp();
begin
  select * into m from public.markets where market_id=p_market for update;
  if not found or m.event_slug is distinct from p_slug or p_slug is null or p_slug !~ '^[a-z0-9-]+$' then
    raise exception 'Rules event identity mismatch'; end if;
  if exists(select 1 from public.market_rules_archived a where a.market_id=p_market) then
    raise exception 'Rules text is in the archive (market_rules); not missing'; end if;
  if nullif(btrim(m.rules_text),'') is not null then
    return jsonb_build_object('stored',false,'rules_text',m.rules_text,'received_at',m.rules_fetched_at); end if;
  if p_rules is null or length(btrim(p_rules))=0 or octet_length(p_rules)>262144 then
    raise exception 'Rules text absent or too large'; end if;
  insert into public.market_rule_receipts(market_id,event_slug,received_at,rules_text,source_url)
    values(p_market,p_slug,stamp,p_rules,'https://gamma-api.polymarket.com/events?slug='||p_slug);
  update public.markets set rules_text=p_rules,rules_fetched_at=stamp where market_id=p_market;
  return jsonb_build_object('stored',true,'rules_text',p_rules,'received_at',stamp);
end $$$f$;
  revoke all on function public.record_missing_market_rules(uuid,text,text) from public,anon,authenticated;
  grant execute on function public.record_missing_market_rules(uuid,text,text) to service_role;
end $migration$;

-- ---------------------------------------------------------------------------
-- 2. What each identity table holds, read when called
-- ---------------------------------------------------------------------------
create or replace function public.identity_tables_receipt()
returns jsonb language plpgsql security definer
set search_path=public,pg_temp as $fn$
declare
  out jsonb := jsonb_build_object('read_at',clock_timestamp());
  t text; rel regclass; info jsonb;
begin
  foreach t in array array['bands','markets','fact_band_outcome'] loop
    rel := to_regclass('public.'||t);
    if rel is null then continue; end if;
    select jsonb_build_object(
      'total_bytes',pg_total_relation_size(rel),
      'heap_bytes',pg_relation_size(rel),
      'toast_bytes',coalesce((select pg_total_relation_size(c.reltoastrelid) from pg_class c
                               where c.oid=rel and c.reltoastrelid<>0),0),
      'index_bytes',pg_indexes_size(rel),
      'live_rows',(select n_live_tup from pg_stat_user_tables where relid=rel),
      'dead_rows',(select n_dead_tup from pg_stat_user_tables where relid=rel),
      'indexes',coalesce((select jsonb_agg(jsonb_build_object(
          'name',c.relname,'bytes',pg_relation_size(i.indexrelid),
          'scans',(select s.idx_scan from pg_stat_user_indexes s where s.indexrelid=i.indexrelid),
          'constraint',(select k.conname from pg_constraint k where k.conindid=i.indexrelid limit 1),
          'definition',pg_get_indexdef(i.indexrelid)) order by c.relname)
        from pg_index i join pg_class c on c.oid=i.indexrelid where i.indrelid=rel),'[]'::jsonb))
      into info;
    out := out || jsonb_build_object(t,info);
  end loop;
  if to_regclass('public.markets') is not null then
    out := out || jsonb_build_object('markets_rules_text',(select jsonb_build_object(
      'markets',count(*),'with_text',count(rules_text),
      'stored_bytes',coalesce(sum(pg_column_size(rules_text)),0),
      'text_bytes',coalesce(sum(octet_length(rules_text)),0)) from public.markets));
  end if;
  if to_regclass('public.v_prunable_market_rules') is not null then
    out := out || jsonb_build_object('archivable_rules_text_30_days',(select jsonb_build_object(
      'markets',count(*),'stored_bytes',coalesce(sum(pg_column_size(v.rules_text)),0))
      from public.v_prunable_market_rules v where v.resolution_date<current_date-30));
  end if;
  out := out || jsonb_build_object('rules_text_archived',(select count(*) from public.market_rules_archived));
  return out;
end $fn$;
comment on function public.identity_tables_receipt() is
  'Read-only: what bands, markets and fact_band_outcome hold (heap, toast, every index with its size, scans, constraint and definition, live and dead rows), what markets.rules_text takes, what the archive may take at a 30-day keep and how many texts it has taken. Changes nothing (sql/ad4_bands_markets_history.sql).';
revoke all on function public.identity_tables_receipt() from public,anon,authenticated;
grant execute on function public.identity_tables_receipt() to service_role;

-- ---------------------------------------------------------------------------
-- 3. Exact duplicate indexes on the three tables
-- ---------------------------------------------------------------------------
do $migration$
declare r record; v_dropped jsonb := '[]'::jsonb; v_receipt jsonb;
begin
  if to_regclass('public.bands') is null and to_regclass('public.markets') is null
     and to_regclass('public.fact_band_outcome') is null then return; end if;
  perform set_config('lock_timeout','2s',true);
  for r in
    with ix as (
      select i.indexrelid,i.indrelid,c.relname as index_name,t.relname as table_name,
             replace(pg_get_indexdef(i.indexrelid),' INDEX '||quote_ident(c.relname)||' ON ',' INDEX ON ') as shape,
             exists(select 1 from pg_constraint k where k.conindid=i.indexrelid) as backs_constraint,
             i.indisclustered,i.indisreplident,i.indisvalid,i.indisready,
             pg_relation_size(i.indexrelid) as bytes
        from pg_index i
        join pg_class c on c.oid=i.indexrelid
        join pg_class t on t.oid=i.indrelid
        join pg_namespace n on n.oid=t.relnamespace
       where n.nspname='public' and t.relname in ('bands','markets','fact_band_outcome'))
    select d.index_name,d.table_name,d.bytes,
           (select k.index_name from ix k
             where k.indrelid=d.indrelid and k.shape=d.shape and k.indexrelid<>d.indexrelid
               and k.indisvalid and k.indisready
               and (not k.backs_constraint,k.indexrelid)<(not d.backs_constraint,d.indexrelid)
             order by not k.backs_constraint,k.indexrelid limit 1) as kept
      from ix d
     where not d.backs_constraint and not d.indisclustered and not d.indisreplident
     order by d.table_name,d.indexrelid
  loop
    continue when r.kept is null;
    execute format('drop index if exists public.%I',r.index_name);
    v_dropped := v_dropped || jsonb_build_object('table',r.table_name,'dropped',r.index_name,
                                                 'identical_to',r.kept,'bytes',r.bytes);
  end loop;
  v_receipt := public.identity_tables_receipt();
  if to_regprocedure('public.log_ingest(text,text,integer,jsonb)') is not null then
    perform public.log_ingest('identity_indexes','ok',jsonb_array_length(v_dropped),
      jsonb_build_object('dropped',v_dropped,'rule','exact duplicate definition on the same table'));
    perform public.log_ingest('identity_tables_receipt','ok',0,v_receipt);
  end if;
end $migration$;

-- ---------------------------------------------------------------------------
-- 4. Routine autovacuum, a reclaim receipt and an SLA, no rewrite
-- ---------------------------------------------------------------------------
do $$
begin
  if to_regclass('public.markets') is not null then
    alter table public.markets set (autovacuum_enabled=true, autovacuum_vacuum_scale_factor=0.05, autovacuum_vacuum_threshold=1000, autovacuum_analyze_scale_factor=0.05, autovacuum_analyze_threshold=500);
  end if;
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
    'derived_forecast_latest','derived_forecast_skill','resolution_verdicts',
    'derived_hit_forecasts','checkpoint_call_record','archive_daily_city_presence','markets'];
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
  ('archive_market_rules', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
on conflict (job) do update set cadence_minutes=excluded.cadence_minutes,
 cadence=excluded.cadence,scheduled_by=excluded.scheduled_by;

notify pgrst,'reload schema';
