-- Bounded continuity after private preservation and offline restore proof.
-- No rows are retired and cold-tier readiness is deliberately still false.
create or replace function arbdesk_private.original_side_capacity() returns jsonb
language sql stable set search_path='' as $$
 with measured as (
  select coalesce(sum(pg_total_relation_size(c.oid)),0) bytes
  from pg_class c join pg_namespace n on n.oid=c.relnamespace
  where n.nspname='arbdesk_private' and c.relkind='r' and c.relname like 'original_side_%'
 )
 select jsonb_build_object(
  'bytes',bytes,
  'limit_bytes',67108864,
  'capture_allowed',bytes<67108864,
  'temporary_bridge',true,
  'cold_tier_ready',false)
 from measured
$$;
revoke all on function arbdesk_private.original_side_capacity() from public,anon,authenticated;
grant execute on function arbdesk_private.original_side_capacity() to service_role;
comment on function arbdesk_private.original_side_capacity() is
 'Temporary 64 MiB continuity ceiling after verified private preservation. No retirement, no cold-reader acceptance and no free-tier readiness claim.';
