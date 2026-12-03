-- Preserve the distinction between SQL NULL and JSONB literal null in full data packets.
-- All service operations are read-only. No retirement or source writes.
create or replace function public.legacy_recovery_table_v1(p_table text,p_known jsonb default '{}',p_payload boolean default true)
returns jsonb language plpgsql stable security definer set search_path='' set timezone='UTC' as $$
declare columns jsonb; primary_key jsonb; keys text; rows jsonb; n bigint; fingerprint text; statement text; null_cases text; body jsonb;
begin
 if p_table is null or not p_table=any(array['day_max_prediction_entries','paper_orders','paper_accounts',
  'paper_position_settlements','paper_trades','bands','markets','resolution_verdicts'])
  or jsonb_typeof(p_known) is distinct from 'object' or octet_length(p_known::text)>33554432
  or p_payload is null then raise exception 'bounded_legacy_recovery_table_required';end if;
 select jsonb_agg(jsonb_build_object('name',a.attname,'type',pg_catalog.format_type(a.atttypid,a.atttypmod),'not_null',a.attnotnull) order by a.attnum)
  into columns from pg_attribute a where a.attrelid=('public.'||p_table)::regclass and a.attnum>0 and not a.attisdropped;
 select jsonb_agg(a.attname order by k.ordinality),string_agg(format('t.%I::text',a.attname),',' order by k.ordinality)
  into primary_key,keys from pg_index i cross join lateral unnest(i.indkey) with ordinality k(attnum,ordinality)
  join pg_attribute a on a.attrelid=i.indrelid and a.attnum=k.attnum
  where i.indrelid=('public.'||p_table)::regclass and i.indisprimary;
 if primary_key is null or columns is null then raise exception 'legacy_recovery_key_or_schema_missing';end if;
 execute format('select count(*) from(select 1 from public.%I limit 200001) s',p_table) into n;
 if n>200000 then raise exception 'legacy_recovery_row_bound_exceeded';end if;
 select coalesce(string_agg(format('case when t.%I is null then %L end',a.attname,a.attname),',' order by a.attnum),'')
  into null_cases from pg_attribute a where a.attrelid=('public.'||p_table)::regclass
  and a.attnum>0 and not a.attisdropped and a.atttypid='jsonb'::regtype;
 statement:=format('select encode(sha256(convert_to(jsonb_build_array(%s)::text,''UTF8'')),''hex'') record_id,jsonb_build_object(''row'',to_jsonb(t),''jsonb_sql_nulls'',array_remove(array[%s]::text[],null))::text payload from public.%I t',keys,null_cases,p_table);
 if p_payload then
  execute 'select count(*),encode(sha256(convert_to(coalesce(string_agg(h.sha256,E''\n'' order by h.record_id collate "C"),''''),''UTF8'')),''hex''),'
   ||'coalesce(jsonb_agg(jsonb_build_object(''record_id'',h.record_id,''sha256'',h.sha256,''payload'',case when $1->>h.record_id=h.sha256 then null else h.payload end) order by h.record_id collate "C"),''[]'')'
   ||' from(select s.*,encode(sha256(convert_to(s.payload,''UTF8'')),''hex'') sha256 from('||statement||') s) h'
   using p_known into n,fingerprint,rows;
 else
  execute 'select count(*),encode(sha256(convert_to(coalesce(string_agg(encode(sha256(convert_to(s.payload,''UTF8'')),''hex''),E''\n'' order by s.record_id collate "C"),''''),''UTF8'')),''hex'') from('||statement||') s'
   into n,fingerprint;
 end if;
 body:=jsonb_build_object('table',p_table,'columns',columns,'primary_key',primary_key,'rows',n,'source_sha256',fingerprint,'row_encoding','typed_jsonb_nulls_v1');
 if p_payload then body:=body||jsonb_build_object('records',rows);end if;
 if octet_length(body::text)>67108864 then raise exception 'legacy_recovery_table_byte_bound_exceeded';end if;
 return body;
end $$;

create or replace function public.legacy_recovery_manifest_v1() returns jsonb
language plpgsql stable security definer set search_path='' set timezone='UTC' as $$
declare t text; tables jsonb:='{}';
begin
 foreach t in array array['day_max_prediction_entries','paper_orders','paper_accounts',
  'paper_position_settlements','paper_trades','bands','markets','resolution_verdicts'] loop
  tables:=tables||jsonb_build_object(t,public.legacy_recovery_table_v1(t,'{}',false));
 end loop;
 return jsonb_build_object('schema',2,'snapshot_at',statement_timestamp(),'tables',tables,'live_retirement_allowed',false,
  'coverage','full retained rows and column types; excludes pre-existing retired history and unlisted tables');
end $$;
revoke all on function public.legacy_recovery_table_v1(text,jsonb,boolean),public.legacy_recovery_manifest_v1() from public,anon,authenticated;
grant execute on function public.legacy_recovery_table_v1(text,jsonb,boolean),public.legacy_recovery_manifest_v1() to service_role;
