-- Sort only fixed-width source hashes, not complete order-book payloads.
-- Output fingerprints and preservation bounds are unchanged.
create or replace function public.raw_book_archive_manifest_v1(p_before date)
returns jsonb language plpgsql stable security invoker
set search_path='' set timezone='UTC' set statement_timeout='15s' set work_mem='16MB' as $$
declare windows jsonb;unassigned bigint;
begin
 if p_before is null or p_before>(statement_timestamp() at time zone 'UTC')::date then
  raise exception 'invalid_raw_book_cutoff';
 end if;
 select count(*) into unassigned from public.book_snapshots where observed_at is null;
 with source as materialized (
  select (b.observed_at at time zone 'UTC')::date as day,b.snapshot_id,
   encode(sha256(convert_to(to_jsonb(b)::text,'UTF8')),'hex') as row_sha256
  from public.book_snapshots b
  where b.observed_at < (p_before::timestamp at time zone 'UTC')
 )
 select coalesce(jsonb_agg(to_jsonb(d) order by d.day),'[]'::jsonb) into windows from (
  select s.day,count(*) as rows,min(s.snapshot_id) as first_id,max(s.snapshot_id) as last_id,
   encode(sha256(convert_to(string_agg(s.row_sha256,E'\n' order by s.snapshot_id),'UTF8')),'hex') as source_sha256
  from source s group by s.day
 ) d;
 return jsonb_build_object('schema',1,'before',p_before,'unassigned_rows',unassigned,'windows',windows);
end $$;
