-- Service-only, read-only preservation of every retained raw book row.
-- Daily content fingerprints detect late inserts and corrections, so unchanged
-- windows need no repeat payload download. No live row is retired here.
create or replace function public.raw_book_archive_manifest_v1(p_before date)
returns jsonb language plpgsql stable security invoker
set search_path='' set timezone='UTC' set statement_timeout='15s' as $$
declare windows jsonb;unassigned bigint;
begin
 if p_before is null or p_before>(statement_timestamp() at time zone 'UTC')::date then
  raise exception 'invalid_raw_book_cutoff';
 end if;
 select count(*) into unassigned from public.book_snapshots where observed_at is null;
 select coalesce(jsonb_agg(to_jsonb(d) order by d.day),'[]'::jsonb) into windows from (
  select (b.observed_at at time zone 'UTC')::date as day,count(*) as rows,
   min(b.snapshot_id) as first_id,max(b.snapshot_id) as last_id,
   encode(sha256(convert_to(string_agg(encode(sha256(convert_to(to_jsonb(b)::text,'UTF8')),'hex'),
      E'\n' order by b.snapshot_id),'UTF8')),'hex') as source_sha256
  from public.book_snapshots b
  where b.observed_at < (p_before::timestamp at time zone 'UTC')
  group by 1
 ) d;
 return jsonb_build_object('schema',1,'before',p_before,'unassigned_rows',unassigned,'windows',windows);
end $$;

create or replace function public.raw_book_archive_page_v1(
 p_day date,p_last_id bigint,p_after bigint default null,p_limit integer default 250)
returns jsonb language plpgsql stable security invoker
set search_path='' set timezone='UTC' set statement_timeout='8s' as $$
declare result jsonb;
begin
 if p_day is null or p_day >= (statement_timestamp() at time zone 'UTC')::date
    or p_last_id is null or p_limit is null or p_limit<1 or p_limit>250 then
  raise exception 'invalid_raw_book_page';
 end if;
 with page as materialized (
  select b.snapshot_id,to_jsonb(b)::text as payload
  from public.book_snapshots b
  where b.observed_at >= (p_day::timestamp at time zone 'UTC')
    and b.observed_at < ((p_day+1)::timestamp at time zone 'UTC')
    and (p_after is null or b.snapshot_id>p_after) and b.snapshot_id<=p_last_id
  order by b.snapshot_id limit p_limit
 ), bounded as (
  select p.*,sum(2*octet_length(convert_to(p.payload,'UTF8'))+256) over(order by p.snapshot_id) as bytes
  from page p
 )
 select coalesce(jsonb_agg(jsonb_build_object('snapshot_id',snapshot_id,'payload',payload,
  'sha256',encode(sha256(convert_to(payload,'UTF8')),'hex')) order by snapshot_id),'[]'::jsonb)
 into result from bounded where bytes<=2096128;
 return result;
end $$;

revoke all on function public.raw_book_archive_manifest_v1(date) from public,anon,authenticated;
revoke all on function public.raw_book_archive_page_v1(date,bigint,bigint,integer) from public,anon,authenticated;
grant execute on function public.raw_book_archive_manifest_v1(date) to service_role;
grant execute on function public.raw_book_archive_page_v1(date,bigint,bigint,integer) to service_role;
