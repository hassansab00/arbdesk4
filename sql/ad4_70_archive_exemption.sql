-- ===========================================================================
-- ad4_70_archive_exemption.sql - THE ARCHIVE COULD NEVER DELETE ANYTHING
--
-- WHAT HAPPENED
-- -------------
-- ad4_69 added prune_research_captures so the archive could move cold
-- captures to a GitHub Release and free the space. It was written, tested
-- against its own guards, and shipped without checking whether anything else
-- already refused the delete. Something did:
--
--   CREATE TRIGGER research_immutable BEFORE DELETE OR UPDATE
--     ON public.research_captures FOR EACH ROW
--     EXECUTE FUNCTION arbdesk_private.immutable_record()
--
-- arbdesk_private.immutable_record() raises unconditionally. So every nightly
-- run since has done the whole job - exported 78,291 rows, gzipped them to
-- 11.6 MB, uploaded to the Release, re-downloaded and verified the count -
-- and then died on the prune with
--
--   prune_research_captures -> HTTP 400: {"message":"Append-only record;
--   write a linked correction instead"}
--
-- a red workflow every night, and a database that kept growing: 643 MB
-- against a 500 MB tier, 143 MB over, with research_captures at 137 MB and
-- 103,836 rows. The archive was not broken in any way it could report; it was
-- forbidden by a rule nobody had reconciled it with.
--
-- WHY AN EXEMPTION RATHER THAN DROPPING THE TRIGGER
-- -------------------------------------------------
-- The guard is right. Fifteen tables carry it - the outcome facts, the venue
-- evidence, the manifests, the paper activity log - and it is the thing that
-- makes them admissible: nobody can quietly edit a number the desk traded on.
-- Dropping it to let one job delete would trade a real safeguard for disk.
--
-- But an archive is not an edit. The rows are uploaded, re-downloaded and
-- counted before anything is deleted, and they remain readable forever in the
-- Release. That is a MOVE, and it is the one operation the guard should
-- permit - narrowly, and only to the code that did the verifying.
--
-- HOW NARROW
-- ----------
--   DELETE only.       An UPDATE is still an edit to evidence and stays
--                      forbidden on all fifteen tables. TRUNCATE takes rows
--                      nobody counted and stays forbidden too.
--   ONE TABLE AT A TIME. The GUC holds the table NAME and must match
--                      tg_table_name, so an exemption obtained for
--                      research_captures does not unlock fact_band_outcome.
--   TRANSACTION-LOCAL. set_config(..., true) is reset at commit or rollback,
--                      so it cannot leak into the next statement, the next
--                      request on a pooled connection, or anything else.
--   SERVICE ROLE ONLY. Only prune_research_captures sets it, it is SECURITY
--                      DEFINER, and execute is granted to service_role alone.
--
-- A SECOND EXEMPTION, 26 DEC (sql/ad4_guarded_payload_strips.sql, which
-- restates this function byte for byte). Hassan, 21 Dec, about the paper desk
-- activity rows: "Yes, move it too". Three tables whose rows cannot go whole
-- (paper_activity, paper_resolution_evidence, s10_day1_inputs) give up their
-- bulky jsonb to the archive and keep the row. That is an UPDATE, so it gets
-- the same four narrowings, and one more:
--   UPDATE ONLY, AND ONLY A REMOVAL. Every column that is not jsonb exactly
--                      as it was; every jsonb column the same type, contained
--                      in the old value, and, as an object, only top-level
--                      keys gone, every kept key holding exactly its old text.
--                      Adding a key or changing a value still raises.
--   ONE TABLE AT A TIME, TRANSACTION-LOCAL, SERVICE ROLE ONLY: the
--                      transaction-local arbdesk.stripping setting must name
--                      tg_table_name, and only the three SECURITY DEFINER
--                      prunes in that file set it, around their own update.
-- DELETE stays the only thing arbdesk.archiving allows, and TRUNCATE stays
-- forbidden.
--
-- RUN ORDER: after ad4_69_prune_research_captures.sql. Re-runnable.
-- ===========================================================================

create or replace function arbdesk_private.immutable_record()
returns trigger
language plpgsql
set search_path to ''
as $fn$
declare
  v_old  jsonb;
  v_new  jsonb;
  v_json text[];
  v_col  text;
begin
  -- THE FIRST EXEMPTION, and it is a move rather than an edit: an archive that
  -- has already exported these rows and counted them back. The header of
  -- sql/ad4_70_archive_exemption.sql says why this is four separate
  -- narrowings rather than a flag.
  if tg_op = 'DELETE'
     and current_setting('arbdesk.archiving', true) = tg_table_name then
    return old;
  end if;

  -- THE SECOND (26 Dec), a move too: a prune that has exported a row's bulky
  -- jsonb with its sha256 takes it out of the row and keeps the row. Only
  -- while arbdesk.stripping names this table, only an UPDATE, and only one
  -- that removes jsonb content: every other column exactly as it was, every
  -- jsonb column of the same type, contained in the old value, and when an
  -- object, only top-level keys removed (sql/ad4_guarded_payload_strips.sql).
  if tg_op = 'UPDATE' and tg_level = 'ROW'
     and current_setting('arbdesk.stripping', true) = tg_table_name then
    select coalesce(array_agg(a.attname::text order by a.attnum), '{}'::text[])
      into v_json
      from pg_catalog.pg_attribute a
     where a.attrelid = tg_relid
       and a.attnum > 0
       and not a.attisdropped
       and a.atttypid = 'pg_catalog.jsonb'::pg_catalog.regtype;
    v_old := pg_catalog.to_jsonb(old);
    v_new := pg_catalog.to_jsonb(new);
    if (v_old - v_json)::text is distinct from (v_new - v_json)::text then
      raise exception 'Append-only record; write a linked correction instead'
        using detail = 'a strip may change only jsonb columns';
    end if;
    foreach v_col in array v_json loop
      if pg_catalog.jsonb_typeof(v_old -> v_col) is distinct from pg_catalog.jsonb_typeof(v_new -> v_col)
         or not ((v_old -> v_col) @> (v_new -> v_col))
         or (case when pg_catalog.jsonb_typeof(v_old -> v_col) = 'object'
                  then exists (select 1 from pg_catalog.jsonb_each(v_new -> v_col) e
                                where ((v_old -> v_col) -> e.key)::text is distinct from e.value::text)
                  else (v_old -> v_col)::text is distinct from (v_new -> v_col)::text end) then
        raise exception 'Append-only record; write a linked correction instead'
          using detail = pg_catalog.format('a strip may only remove top-level keys of %s', v_col);
      end if;
    end loop;
    return new;
  end if;

  raise exception 'Append-only record; write a linked correction instead';
end
$fn$;

comment on function arbdesk_private.immutable_record() is
  'Refuses every UPDATE, DELETE and TRUNCATE on the append-only evidence tables, with two exemptions: a DELETE from an archive that has named this exact table in the transaction-local arbdesk.archiving setting, after the rows are verified in the repository; and an UPDATE that only removes jsonb content (every other column unchanged, every jsonb column the same type, contained in the old value and, when an object, only top-level keys removed) while the transaction-local arbdesk.stripping setting names this exact table, which only the prunes in sql/ad4_guarded_payload_strips.sql set, after the parts are verified in the repository.';


-- --------------------------------------------------------------------------
-- The prune claims that exemption, and gives it straight back.
--
-- Everything else about the function is unchanged: it still refuses a window
-- under two days, still requires p_expected_rows to match what the archive
-- verified, and still refuses to delete a row a stored integrity manifest has
-- hashed. The exemption is claimed AFTER all three, immediately around the
-- delete, so a failed guard never reaches a transaction that could delete.
-- --------------------------------------------------------------------------
create or replace function public.prune_research_captures(
  p_keep_days     integer,
  p_dry_run       boolean     default true,
  p_before        timestamptz default null,
  p_expected_rows bigint      default null
) returns jsonb
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_before   timestamptz := coalesce(p_before, now() - make_interval(days => p_keep_days));
  v_doomed   bigint;
  v_keep     bigint;
  v_manifest bigint;
  v_covered  timestamptz;
begin
  if p_keep_days < 2 then
    return jsonb_build_object(
      'ok', false,
      'error', 'keep_days must be at least 2 - a capture written this morning is still being read'
    );
  end if;

  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object(
      'ok', false,
      'error', 'p_expected_rows is required for a committed prune - it is the count '
               'verified by re-downloading the uploaded archive'
    );
  end if;

  if not p_dry_run then
    lock table public.research_captures in share row exclusive mode;
  end if;

  select count(*) into v_doomed
    from public.research_captures where captured_at < v_before;

  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object(
      'ok', false,
      'error', format('archive row count mismatch: verified %s rows but prune would delete %s',
                      p_expected_rows, v_doomed),
      'expected_rows', p_expected_rows,
      'would_delete', v_doomed
    );
  end if;

  if v_doomed = 0 then
    return jsonb_build_object(
      'ok', true, 'deleted', 0,
      'note', format('nothing older than %s', v_before)
    );
  end if;

  select count(*), max((scope->>'cutoff')::timestamptz)
    into v_manifest, v_covered
    from public.proprietary_data_manifests
   where dataset = 'research'
     and (scope->>'cutoff')::timestamptz > (
       select min(captured_at) from public.research_captures where captured_at < v_before
     );

  if coalesce(v_manifest, 0) > 0 then
    return jsonb_build_object(
      'ok', false,
      'error', format(
        '%s integrity manifest(s) hash this table through %s, which covers rows this prune '
        'would delete. Their sha256 could never be reproduced again. Archive to a cutoff '
        'at or after the newest manifest, or retire those manifests first.',
        v_manifest, v_covered),
      'manifests_covering_range', v_manifest,
      'manifest_cutoff', v_covered,
      'would_delete', v_doomed
    );
  end if;

  select count(*) into v_keep
    from public.research_captures where captured_at >= v_before;

  if p_dry_run then
    return jsonb_build_object(
      'ok', true, 'dry_run', true,
      'would_delete', v_doomed,
      'would_keep', v_keep,
      'older_than', v_before,
      'expected_rows', p_expected_rows,
      'note', 'call again with p_dry_run => false to actually delete'
    );
  end if;

  -- Claimed here, and only here. The third argument is is_local: Postgres
  -- resets it at commit or rollback, so it cannot survive into the next
  -- statement on a pooled connection even if the delete throws.
  perform set_config('arbdesk.archiving', 'research_captures', true);
  delete from public.research_captures where captured_at < v_before;
  perform set_config('arbdesk.archiving', '', true);

  return jsonb_build_object(
    'ok', true,
    'deleted', v_doomed,
    'kept', v_keep,
    'older_than', v_before,
    'expected_rows', p_expected_rows,
    'table_now', pg_size_pretty(pg_total_relation_size('public.research_captures')),
    'note', 'run VACUUM FULL research_captures to return the space to the OS'
  );
end;
$fn$;

comment on function public.prune_research_captures(integer, boolean, timestamptz, bigint) is
  'Delete research captures older than a cutoff, but only after scripts/archive_observations.py has uploaded them to a Release and counted them back, never a row a stored integrity manifest has already hashed, and only by claiming a transaction-local, DELETE-only, single-table exemption from the append-only guard.';

revoke all on function public.prune_research_captures(integer, boolean, timestamptz, bigint) from public;
grant execute on function public.prune_research_captures(integer, boolean, timestamptz, bigint) to service_role;
