-- ===========================================================================
-- POLYTHERM FITTED WEATHER: PREDICTIONS AGAINST SETTLEMENT (ad4-ptw-d1eve-v1)
--
-- ptw_scores        one row per made d1_eve forecast once the venue confirmed
--                   its market: the winner, the fitted pick's hit, its
--                   distance in buckets, the probability on the winner, Brier
--                   and log loss, the raw 0.8 comparator's hit, and, copied
--                   from fact_checkpoint_outcome, ArbDesk4's own d1_eve call
--                   and the market favourite saved with it for the same
--                   city-day. Scored the way fact_checkpoint_outcome scores
--                   ArbDesk4: Brier over the ladder plus 1 when the winner is
--                   off it, log loss floored at 1e-6, a uniform baseline.
-- ptw_score()       writes the rows. A forecast waits up to three days after
--                   settlement for ArbDesk4's d1_eve score of the same
--                   city-day, so the comparison is not lost to job order;
--                   after that it is scored without it.
-- v_ptw_accuracy    the accuracy, defined: exact-bucket hit rate with its 95%
--                   Wilson interval, within one bucket, mean bucket distance,
--                   mean log loss and Brier, by window (7 days, 30 days, all)
--                   and split (all, city, unit, model), with the raw 0.8 pick,
--                   ArbDesk4 d1_eve and the market favourite on matched days.
-- v_ptw_reliability every bucket of every scored ladder by forecast
--                   probability decile: mean forecast against observed rate.
-- v_ptw_coverage    per window: city-days with a market, forecasts made,
--                   blocked (with reasons), never written, scored, waiting.
--
-- Only confirmed venue winners count (v_venue_market_resolution). Nothing is
-- recalibrated, and nothing here reads a price for the PolyTherm side. Service
-- role only, like the forecasts.
-- ===========================================================================

create table if not exists public.ptw_scores (
  forecast_id          uuid        primary key references public.ptw_forecasts (forecast_id),
  city_key             text        not null,
  target_date          date        not null,
  unit                 text,
  model                text        not null,
  model_version        text        not null,
  policy_version       text        not null,
  market_id            text        not null,
  winner_band_id       text        not null,
  n_bands              integer     not null check (n_bands > 0),
  ladder_has_winner    boolean     not null,
  pick_band_id         text        not null,
  pick_prob            numeric     not null,
  hit                  boolean     not null,
  bucket_distance      integer,
  within_one           boolean,
  p_winner             numeric     not null,
  brier                numeric     not null,
  log_loss             numeric     not null,
  raw08_band_id        text,
  raw08_hit            boolean,
  ad4_checkpoint_id    uuid,
  ad4_hit              boolean,
  ad4_p_winner         numeric,
  ad4_brier            numeric,
  ad4_log_loss         numeric,
  market_top_band_id   text,
  market_hit           boolean,
  market_complete      boolean,
  market_p_winner      numeric,
  market_brier         numeric,
  market_log_loss      numeric,
  brier_uniform        numeric     not null,
  log_loss_uniform     numeric     not null,
  settled_at           timestamptz not null,
  scored_at            timestamptz not null default clock_timestamp(),
  constraint ptw_scores_distance_when_on_ladder check (ladder_has_winner = (bucket_distance is not null)),
  constraint ptw_scores_within_one check (within_one is not distinct from (bucket_distance <= 1))
);

create index if not exists ptw_scores_day on public.ptw_scores (target_date, city_key);

create or replace function public.ptw_score()
returns integer
language plpgsql
set search_path = ''
as $$
declare n integer;
begin
  with todo as (
    select f.*
      from public.ptw_forecasts f
     where f.model <> 'missing'
       and not exists (select 1 from public.ptw_scores s where s.forecast_id = f.forecast_id)
  ),
  settled as (
    select t.forecast_id, mr.winning_band_id::text as winner, mr.confirmed_at
      from todo t
      join public.v_venue_market_resolution mr on mr.market_id::text = t.market_id
     where mr.resolution_state = 'confirmed' and mr.winning_band_id is not null
  ),
  places as (
    select t.forecast_id, e.value ->> 'band_id' as band_id, e.ord::integer as place
      from todo t cross join lateral jsonb_array_elements(t.ladder) with ordinality as e(value, ord)
  ),
  per as (
    select t.forecast_id,
           count(*)                                                   as n_bands,
           bool_or(b.key = s.winner)                                  as has_winner,
           coalesce(max(b.value::numeric) filter (where b.key = s.winner), 0) as p_win,
           sum(power(b.value::numeric - case when b.key = s.winner then 1 else 0 end, 2)) as brier
      from todo t
      join settled s using (forecast_id)
      cross join lateral jsonb_each_text(t.probs) b
     group by t.forecast_id
  ),
  cmp as (
    select distinct on (o.city_key, o.target_date) o.*
      from public.fact_checkpoint_outcome o
      join todo t on t.city_key = o.city_key and t.target_date = o.target_date
     where o.checkpoint = 'd1_eve'
     order by o.city_key, o.target_date, o.decided_at, o.checkpoint_id
  )
  insert into public.ptw_scores (
    forecast_id, city_key, target_date, unit, model, model_version, policy_version, market_id,
    winner_band_id, n_bands, ladder_has_winner, pick_band_id, pick_prob, hit, bucket_distance, within_one,
    p_winner, brier, log_loss, raw08_band_id, raw08_hit,
    ad4_checkpoint_id, ad4_hit, ad4_p_winner, ad4_brier, ad4_log_loss,
    market_top_band_id, market_hit, market_complete, market_p_winner, market_brier, market_log_loss,
    brier_uniform, log_loss_uniform, settled_at)
  select t.forecast_id, t.city_key, t.target_date,
         (select cm.unit from public.v_canonical_markets cm where cm.market_id::text = t.market_id limit 1),
         t.model, t.model_version, t.policy_version, t.market_id,
         s.winner, p.n_bands, p.has_winner, t.pick_band_id, t.pick_prob, t.pick_band_id = s.winner,
         abs(w.place - k.place),
         case when w.place is null then null else abs(w.place - k.place) <= 1 end,
         round(p.p_win, 9),
         round(p.brier + case when p.has_winner then 0 else 1 end, 6),
         round(-ln(greatest(p.p_win, 1e-6)), 6),
         t.raw08_band_id,
         case when t.raw08_band_id is null then null else t.raw08_band_id = s.winner end,
         c.checkpoint_id, c.hit, c.model_prob_on_winner, c.brier_model, c.log_loss_model,
         c.market_top_band_id, c.market_hit, c.market_complete, c.market_prob_on_winner,
         c.brier_market, c.log_loss_market,
         round(case when p.has_winner then 1 - 1.0 / p.n_bands else 1 + 1.0 / p.n_bands end, 6),
         round(case when p.has_winner then ln(p.n_bands::numeric) else -ln(1e-6) end, 6),
         s.confirmed_at
    from todo t
    join settled s using (forecast_id)
    join per p using (forecast_id)
    left join places k on k.forecast_id = t.forecast_id and k.band_id = t.pick_band_id
    left join places w on w.forecast_id = t.forecast_id and w.band_id = s.winner
    left join cmp c on c.city_key = t.city_key and c.target_date = t.target_date
   where c.checkpoint_id is not null or s.confirmed_at < clock_timestamp() - interval '3 days'
  on conflict (forecast_id) do nothing;
  get diagnostics n = row_count;
  return n;
end $$;

create or replace view public.v_ptw_accuracy
with (security_invoker = true) as
with windows(win, days) as (values ('7d', 7), ('30d', 30), ('all', null::integer)),
scored as (
  select w.win, sp.split, s.*
    from public.ptw_scores s
    cross join windows w
    cross join lateral (values ('all'), ('city:' || s.city_key), ('unit:' || coalesce(s.unit, 'unknown')),
                               ('model:' || s.model)) as sp(split)
   where w.days is null or s.target_date >= current_date - w.days
),
agg as (
  select win, split,
         count(*)::integer                                            as n,
         (count(*) filter (where hit))::integer                       as hits,
         avg(case when bucket_distance is null then null when within_one then 1.0 else 0.0 end) as within_one_rate,
         avg(bucket_distance)                                         as mean_bucket_distance,
         avg(log_loss)                                                as mean_log_loss,
         avg(brier)                                                   as mean_brier,
         avg(log_loss_uniform)                                        as uniform_log_loss,
         avg(brier_uniform)                                           as uniform_brier,
         (count(*) filter (where raw08_hit is not null))::integer     as raw08_n,
         (count(*) filter (where raw08_hit))::integer                 as raw08_hits,
         (count(*) filter (where ad4_hit is not null))::integer       as ad4_matched,
         (count(*) filter (where ad4_hit is not null and hit))::integer as ptw_hits_on_ad4_days,
         (count(*) filter (where ad4_hit))::integer                   as ad4_hits,
         avg(log_loss) filter (where ad4_log_loss is not null)        as ptw_log_loss_on_ad4_days,
         avg(ad4_log_loss)                                            as ad4_log_loss,
         avg(brier) filter (where ad4_brier is not null)              as ptw_brier_on_ad4_days,
         avg(ad4_brier)                                               as ad4_brier,
         (count(*) filter (where market_complete))::integer           as market_matched,
         (count(*) filter (where market_complete and hit))::integer   as ptw_hits_on_market_days,
         (count(*) filter (where market_complete and market_hit))::integer as market_hits,
         avg(log_loss) filter (where market_complete)                 as ptw_log_loss_on_market_days,
         avg(market_log_loss) filter (where market_complete)          as market_log_loss,
         min(target_date)                                             as first_date,
         max(target_date)                                             as last_date
    from scored
   group by win, split
)
select a.*,
       round(a.hits::numeric / a.n, 6) as hit_rate,
       round(((a.hits::numeric / a.n) + 3.8416 / (2 * a.n)
              - 1.96 * sqrt((a.hits::numeric / a.n) * (1 - a.hits::numeric / a.n) / a.n + 3.8416 / (4 * a.n::numeric * a.n)))
             / (1 + 3.8416 / a.n), 6) as hit_rate_wilson_low,
       round(((a.hits::numeric / a.n) + 3.8416 / (2 * a.n)
              + 1.96 * sqrt((a.hits::numeric / a.n) * (1 - a.hits::numeric / a.n) / a.n + 3.8416 / (4 * a.n::numeric * a.n)))
             / (1 + 3.8416 / a.n), 6) as hit_rate_wilson_high
  from agg a;

create or replace view public.v_ptw_reliability
with (security_invoker = true) as
select s.model,
       least(floor(b.value::numeric * 10), 9)::integer          as decile,
       count(*)::integer                                         as n,
       avg(b.value::numeric)                                     as mean_forecast,
       avg(case when b.key = s.winner_band_id then 1.0 else 0.0 end) as observed_rate
  from public.ptw_scores s
  join public.ptw_forecasts f using (forecast_id)
  cross join lateral jsonb_each_text(f.probs) b
 group by s.model, 2;

create or replace view public.v_ptw_coverage
with (security_invoker = true) as
with windows(win, days) as (values ('7d', 7), ('30d', 30), ('all', null::integer)),
start as (select min(target_date) as first_date from public.ptw_forecasts),
due as (
  select distinct cm.city_key, cm.resolution_date as target_date
    from public.v_canonical_markets cm
    join public.cities c on c.city_key = cm.city_key and c.status = 'active'
    cross join start
   where cm.resolution_date >= start.first_date and cm.resolution_date <= current_date + 1
),
keyed as (
  select d.city_key, d.target_date, f.forecast_id, f.model, f.block_reason, s.forecast_id as scored_id
    from due d
    left join public.ptw_forecasts f on f.city_key = d.city_key and f.target_date = d.target_date
    left join public.ptw_scores s on s.forecast_id = f.forecast_id
  union all
  select f.city_key, f.target_date, f.forecast_id, f.model, f.block_reason, s.forecast_id
    from public.ptw_forecasts f
    left join public.ptw_scores s on s.forecast_id = f.forecast_id
   where not exists (select 1 from due d where d.city_key = f.city_key and d.target_date = f.target_date)
)
select w.win,
       count(*)::integer                                                        as city_days,
       (count(*) filter (where k.model is not null and k.model <> 'missing'))::integer as made,
       (count(*) filter (where k.model = 'missing'))::integer                   as blocked,
       (count(*) filter (where k.forecast_id is null))::integer                 as never_written,
       (count(*) filter (where k.scored_id is not null))::integer               as scored,
       (count(*) filter (where k.model is not null and k.model <> 'missing' and k.scored_id is null))::integer
                                                                                as awaiting_settlement,
       coalesce((select jsonb_object_agg(r.reason, r.n) from (
                  select split_part(k2.block_reason, ':', 1) as reason, count(*) as n
                    from keyed k2
                   where k2.model = 'missing' and (w.days is null or k2.target_date >= current_date - w.days)
                   group by 1) r), '{}'::jsonb)                                 as blocked_reasons
  from windows w
  join keyed k on w.days is null or k.target_date >= current_date - w.days
 group by w.win, w.days;

drop trigger if exists ptw_scores_immutable on public.ptw_scores;
create trigger ptw_scores_immutable before update or delete on public.ptw_scores
  for each row execute function arbdesk_private.immutable_record();
drop trigger if exists ptw_scores_no_truncate on public.ptw_scores;
create trigger ptw_scores_no_truncate before truncate on public.ptw_scores
  for each statement execute function arbdesk_private.immutable_record();
alter table public.ptw_scores enable row level security;
revoke all on public.ptw_scores from public, anon, authenticated, service_role;
grant select, insert on public.ptw_scores to service_role;

revoke all on public.v_ptw_accuracy, public.v_ptw_reliability, public.v_ptw_coverage
  from public, anon, authenticated;
grant select on public.v_ptw_accuracy, public.v_ptw_reliability, public.v_ptw_coverage to service_role;

revoke all on function public.ptw_score() from public, anon, authenticated;
grant execute on function public.ptw_score() to service_role;

comment on table public.ptw_scores is
  'PolyTherm fitted weather d1_eve forecasts scored against the confirmed venue winner, beside ArbDesk4''s own d1_eve call and its saved market favourite for the same city-day (fact_checkpoint_outcome). Append-only; written by ptw_score().';
comment on view public.v_ptw_accuracy is
  'PolyTherm fitted weather accuracy: exact-bucket hit rate with its 95% Wilson interval, within one bucket, mean bucket distance, log loss and Brier, by window and split, with the raw 0.8, ArbDesk4 d1_eve and market favourite on matched days.';
