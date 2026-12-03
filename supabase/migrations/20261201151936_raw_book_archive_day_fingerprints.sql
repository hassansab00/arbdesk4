-- Bound hashing to one closed UTC day per request. Preserve the identical
-- canonical source fingerprints without a whole-history request deadline.
create or replace function public.raw_book_archive_days_v1(p_before date)
returns jsonb language plpgsql stable security invoker
set search_path='' set timezone='UTC' set statement_timeout='8s' as $$
declare windows jsonb;unassigned bigint;
begin
 if p_before is null or p_before>(statement_timestamp() at time zone 'UTC')::date then
  raise exception 'invalid_raw_book_cutoff';
 end if;
 select count(*) into unassigned from public.book_snapshots where observed_at is null;
 select coalesce(jsonb_agg(to_jsonb(d) order by d.day),'[]'::jsonb) into windows from (
  select (b.observed_at at time zone 'UTC')::date as day,count(*) as rows,
   min(b.snapshot_id) as first_id,max(b.snapshot_id) as last_id
  from public.book_snapshots b
  where b.observed_at < (p_before::timestamp at time zone 'UTC') group by 1
 ) d;
 return jsonb_build_object('schema',1,'before',p_before,'unassigned_rows',unassigned,'windows',windows);
end $$;

create or replace function public.raw_book_archive_day_v1(p_day date)
returns jsonb language plpgsql stable security invoker
set search_path='' set timezone='UTC' set statement_timeout='8s' set work_mem='8MB' as $$
declare result jsonb;
begin
 if p_day is null or p_day >= (statement_timestamp() at time zone 'UTC')::date then
  raise exception 'invalid_raw_book_day';
 end if;
 select jsonb_build_object('day',p_day,'rows',count(*),'first_id',min(b.snapshot_id),'last_id',max(b.snapshot_id),
  'source_sha256',encode(sha256(convert_to(string_agg(encode(sha256(convert_to(to_jsonb(b)::text,'UTF8')),'hex'),
     E'\n' order by b.snapshot_id),'UTF8')),'hex')) into result
 from public.book_snapshots b
 where b.observed_at >= (p_day::timestamp at time zone 'UTC')
   and b.observed_at < ((p_day+1)::timestamp at time zone 'UTC');
 return result;
end $$;

revoke all on function public.raw_book_archive_days_v1(date) from public,anon,authenticated;
revoke all on function public.raw_book_archive_day_v1(date) from public,anon,authenticated;
grant execute on function public.raw_book_archive_days_v1(date) to service_role;
grant execute on function public.raw_book_archive_day_v1(date) to service_role;
