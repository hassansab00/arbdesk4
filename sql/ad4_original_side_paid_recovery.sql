-- Bounded continuity after private preservation and offline restore proof.
-- No rows are retired and cold-tier readiness is deliberately still false.
-- 96 MiB from 13 Dec 2026: the 64 MiB ceiling (30 Nov) was reached at about
-- 22:36Z on 12 Dec and capture has held since. The private history bundles grew
-- about 4.2 MiB of JSON a day (2-13 Dec); live table growth is not measured, so
-- "32 MiB is about a week" is an estimate. It bridges until settled evidence is
-- retired through the private archive.
create or replace function arbdesk_private.original_side_capacity() returns jsonb
language sql stable set search_path='' as $$
 with measured as (
  select coalesce(sum(pg_total_relation_size(c.oid)),0) bytes
  from pg_class c join pg_namespace n on n.oid=c.relnamespace
  where n.nspname='arbdesk_private' and c.relkind='r' and c.relname like 'original_side_%'
 )
 select jsonb_build_object(
  'bytes',bytes,
  'limit_bytes',100663296,
  'capture_allowed',bytes<100663296,
  'temporary_bridge',true,
  'cold_tier_ready',false)
 from measured
$$;
revoke all on function arbdesk_private.original_side_capacity() from public,anon,authenticated;
grant execute on function arbdesk_private.original_side_capacity() to service_role;
comment on function arbdesk_private.original_side_capacity() is
 'Temporary 96 MiB continuity ceiling after verified private preservation. No retirement, no cold-reader acceptance and no free-tier readiness claim.';
