-- THE OUTCOME BANKING, THE NIGHTLY LEARNER AND THE OUTCOME TABLE'S KEY MOVE
-- ONTO THE CALL RECORD (13 Dec; Hassan chose the Supabase free plan on 11 Dec).
--
-- prediction_checkpoints (105.5 MiB on 13 Dec) can only lose old rows through
-- the archive once nothing in the database needs them. checkpoint_call_record
-- (20261213160000) holds every call's ladder and market, copied in the same
-- transaction as the call, and is never pruned. This moves three of the
-- remaining whole-history dependants onto it:
--
--   1. fact_checkpoint_outcome.checkpoint_id referenced prediction_checkpoints
--      (NO ACTION), so every delete there was refused. It now references the
--      record, which holds every call that was ever banked.
--   2. bank_checkpoint_outcomes() reads the record. Same function as
--      20260926090000, with only its source table changed: every column it
--      reads (ids, clocks, engine_version, top_band_id, probs, market) is in
--      the record, copied exactly.
--   3. scripts/strategy_learn.py reads the record (in the same change).
--
-- Nothing is pruned here. Re-runnable. A fresh install from sql/ alone has
-- neither table and skips the key.

do $migration$
declare k text;
begin
  if to_regclass('public.fact_checkpoint_outcome') is null
     or to_regclass('public.checkpoint_call_record') is null then return; end if;
  for k in select conname from pg_constraint
            where conrelid='public.fact_checkpoint_outcome'::regclass and contype='f'
              and confrelid=to_regclass('public.prediction_checkpoints') loop
    execute format('alter table public.fact_checkpoint_outcome drop constraint %I', k);
  end loop;
  if not exists (select 1 from pg_constraint
                  where conrelid='public.fact_checkpoint_outcome'::regclass and contype='f'
                    and confrelid='public.checkpoint_call_record'::regclass) then
    alter table public.fact_checkpoint_outcome
      add constraint fact_checkpoint_outcome_call_record_fkey
      foreign key (checkpoint_id) references public.checkpoint_call_record (checkpoint_id);
  end if;
end $migration$;

create or replace function public.bank_checkpoint_outcomes()
returns integer
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare n integer;
begin
  with todo as (
    select p.*
      from public.checkpoint_call_record p
     where not exists (select 1 from public.fact_checkpoint_outcome f where f.checkpoint_id = p.checkpoint_id)
       and p.target_date < current_date + 1
  ),
  settled as (
    -- exactly one confirmed market for the city-day, or nothing is banked
    select t.checkpoint_id, min(mr.winning_band_id::text) as winner, min(mr.confirmed_at) as confirmed_at
      from todo t
      join public.v_venue_market_resolution mr
        on mr.city_key = t.city_key and mr.resolution_date = t.target_date
       and mr.resolution_state = 'confirmed' and mr.winning_band_id is not null
     group by t.checkpoint_id
    having count(*) = 1
  ),
  bands as (
    select t.checkpoint_id, e.key as band_id, e.value::numeric as p,
           (e.key = s.winner) as won,
           public.book_mark((t.market -> e.key ->> 'bid')::numeric,
                            (t.market -> e.key ->> 'ask')::numeric,
                            (t.market -> e.key ->> 'last')::numeric) as px
      from todo t
      join settled s using (checkpoint_id)
      cross join lateral jsonb_each_text(t.probs) e
  ),
  per as (
    select checkpoint_id,
           count(*)                                         as n_bands,
           bool_or(won)                                     as ladder_has_winner,
           coalesce(max(p) filter (where won), 0)           as p_win,
           sum(power(p - case when won then 1 else 0 end, 2)) as brier_model,
           bool_and(px is not null) and coalesce(sum(px), 0) > 0 as market_complete,
           sum(px)                                          as px_total,
           -- the favourite: the dearest priced band; ties to the larger id, as tick.py
           (array_agg(band_id order by px desc, band_id desc) filter (where px is not null))[1] as market_top
      from bands group by checkpoint_id
  ),
  mkt as (
    select b.checkpoint_id,
           max(b.px / nullif(p.px_total, 0)) filter (where b.won)                         as m_win,
           sum(power(b.px / nullif(p.px_total, 0) - case when b.won then 1 else 0 end, 2)) as brier_market
      from bands b join per p using (checkpoint_id)
     where p.market_complete
     group by b.checkpoint_id
  )
  insert into public.fact_checkpoint_outcome (
    checkpoint_id, city_key, target_date, checkpoint, engine_version, local_decision_time, decided_at,
    winner_band_id, n_bands, ladder_has_winner, model_prob_on_winner, hit, brier_model, log_loss_model,
    market_top_band_id, market_hit, market_complete, market_prob_on_winner, brier_market, log_loss_market,
    brier_uniform, log_loss_uniform, settled_at)
  select t.checkpoint_id, t.city_key, t.target_date, t.checkpoint, t.engine_version, t.local_decision_time, t.decided_at,
         s.winner, p.n_bands, p.ladder_has_winner, p.p_win, t.top_band_id = s.winner,
         round(p.brier_model + case when p.ladder_has_winner then 0 else 1 end, 6),
         round(-ln(greatest(p.p_win, 1e-6)), 6),
         p.market_top,
         case when p.market_top is null then null else p.market_top = s.winner end,
         p.market_complete,
         case when p.market_complete then round(coalesce(m.m_win, 0), 6) end,
         case when p.market_complete then round(m.brier_market + case when p.ladder_has_winner then 0 else 1 end, 6) end,
         case when p.market_complete then round(-ln(greatest(coalesce(m.m_win, 0), 1e-6)), 6) end,
         round(case when p.ladder_has_winner then 1 - 1.0 / p.n_bands else 1 + 1.0 / p.n_bands end, 6),
         round(case when p.ladder_has_winner then ln(p.n_bands::numeric) else -ln(1e-6) end, 6),
         s.confirmed_at
    from todo t
    join settled s using (checkpoint_id)
    join per p using (checkpoint_id)
    left join mkt m using (checkpoint_id)
  on conflict (checkpoint_id) do nothing;
  get diagnostics n = row_count;
  return n;
end $$;

revoke all on function public.bank_checkpoint_outcomes() from public, anon, authenticated;
grant execute on function public.bank_checkpoint_outcomes() to service_role;
