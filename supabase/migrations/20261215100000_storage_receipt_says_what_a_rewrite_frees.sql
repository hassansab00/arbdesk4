-- THE STORAGE RECEIPT SAYS WHERE THE SIZE IS (15 Dec). Read only.
--
-- The nightly receipt (scripts/storage_acceptance.py) lists the 40 largest
-- public tables and how much lies outside them (174.6 MiB on 15 Dec 02:36
-- UTC), but not:
--   * how many dead rows each table carries, which is what a rewrite of the
--     table frees (trades_observed was 454.1 MiB for about 78,656 live rows);
--   * what the size outside the public tables is (materialized views, the
--     arbdesk_private schema, pg_cron's and pg_net's tables, the catalogs).
-- v_storage_report gains dead_rows and last_autovacuum at the end (its
-- existing columns and grants are unchanged). v_storage_outside_public lists
-- every table and materialized view that is not a public table, with its
-- total size (indexes and toast included), for the service role only.
-- Nothing is deleted or changed.

create or replace view public.v_storage_report as
select
  c.relname                                            as table_name,
  pg_size_pretty(pg_total_relation_size(c.oid))        as total,
  pg_total_relation_size(c.oid)                        as total_bytes,
  coalesce(s.n_live_tup, 0)                            as approx_rows,
  case when coalesce(s.n_live_tup, 0) > 0
       then round(pg_total_relation_size(c.oid)::numeric / s.n_live_tup)
  end                                                  as bytes_per_row,
  coalesce(s.n_dead_tup, 0)                            as dead_rows,
  greatest(s.last_autovacuum, s.last_vacuum)           as last_vacuum
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
left join pg_stat_user_tables s on s.relid = c.oid
where n.nspname = 'public' and c.relkind = 'r'
order by pg_total_relation_size(c.oid) desc;

create or replace view public.v_storage_outside_public as
select
  n.nspname                                            as schema_name,
  c.relname                                            as relation_name,
  case c.relkind when 'm' then 'materialized view' else 'table' end as kind,
  pg_total_relation_size(c.oid)                        as total_bytes
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where c.relkind in ('r', 'm', 'p')
  and n.nspname not in ('pg_toast', 'information_schema')
  and not (n.nspname = 'public' and c.relkind = 'r')
order by pg_total_relation_size(c.oid) desc;

comment on view public.v_storage_outside_public is
  'Every table and materialized view that is not a public table, with its total size: what the storage receipt''s outside_public_tables_mib is made of. Service role only.';

revoke all on public.v_storage_outside_public from public, anon, authenticated;
grant select on public.v_storage_outside_public to service_role;
notify pgrst, 'reload schema';
