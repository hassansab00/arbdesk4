-- A settlement attempt that moved to the late table can prove it is the same row
-- (29 Dec).
--
-- 20270102090000 moves the settlement attempts recorded about a sealed call
-- after its registration, whole, to private_original_side_late_events when the
-- part retires. The nightly export (scripts/private_original_sides.py) had
-- already archived 557 of them as live rows, found them gone from the live
-- table on 29 Dec, and refused the snapshot: "previously preserved source
-- membership disappeared". Nothing was lost; the archive and the late table
-- both hold them.
--
-- This gives the export the sha256 of each asked-for late event, computed as
-- continuity v1 computes a live row's (sha256 of to_jsonb(row)::text). The
-- export lets an archived row leave the live membership only when the sha256 is
-- that of the bytes it archived. Read only; service role only. Idempotent.
create or replace function public.original_side_late_event_hashes(p_ids text[]) returns jsonb
language sql stable security definer set search_path='' as $$
 select coalesce(jsonb_object_agg(e.event_id,encode(sha256(convert_to(e.event::text,'UTF8')),'hex')),'{}')
  from arbdesk_private.private_original_side_late_events e where e.event_id=any(p_ids)
$$;
revoke all on function public.original_side_late_event_hashes(text[]) from public,anon,authenticated;
grant execute on function public.original_side_late_event_hashes(text[]) to service_role;
comment on function public.original_side_late_event_hashes(text[]) is
 'sha256 of each named late settlement attempt, as the continuity archive hashes a live row. Service role only.';
