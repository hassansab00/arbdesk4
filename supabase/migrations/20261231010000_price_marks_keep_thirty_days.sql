-- ===========================================================================
-- THE PRICE MARKS KEEP 30 DAYS (Hassan, 24 Dec, "Yes": the calibration
-- history and the reliability chart may keep only 30 days, as Predictive's
-- history does since 23 Dec). The four readers of derived_band_price_marks take
-- market dates from current_date - 31 on; marks of dates older than 32 days
-- leave through the verified private archive; and v_band_price_marks_due stops
-- at 32 days, so a mark that left is not frozen again from the rows that
-- remain. Each reader is otherwise the text of sql/ad4_band_price_marks.sql.
--
-- Same text as supabase/migrations/20261231010000_price_marks_keep_thirty_days.sql.
-- Re-runnable.
-- ===========================================================================
do $migration$
begin
  if to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.v_band_price_marks_due') is null then
    raise notice 'price marks window: the marks are not installed here; nothing to do';
    return;
  end if;

  execute $view$create or replace view public.v_band_price_marks_due
with (security_invoker = true) as
select f.band_id, f.city_key, f.for_date, f.priced_at,
       (f.for_date::timestamp at time zone c.timezone) as day_starts_at,
       (((f.for_date - 1)::timestamp + interval '18 hours') at time zone c.timezone) as eve_at
  from public.fact_band_outcome f
  join public.cities c on c.city_key = f.city_key
 where f.city_key is not null
   -- A city with no timezone yet: v_hit_ladders has no cutoff for it, the
   -- others read UTC. Its bands keep their rows until it has one.
   and c.timezone is not null
   -- a mark that has left through the archive is not frozen again
   and f.for_date >= current_date - 32
   and (f.for_date::timestamp at time zone c.timezone) < now() - interval '6 hours'$view$;

  execute $v$
create or replace view public.v_prunable_band_price_marks as
select d.band_id,
       d.city_key,
       d.for_date,
       d.day_starts_at,
       d.eve_at,
       d.pre_prob_id,
       d.pre_computed_at,
       d.pre_raw_prob,
       d.pre_calibrated_prob,
       d.pre_forecast_max_c,
       d.pre_sigma_c,
       d.pre_confidence,
       d.pre_regime_label,
       d.pre_centre_c,
       d.eve_prob_id,
       d.eve_computed_at,
       d.eve_raw_prob,
       d.eve_calibrated_prob,
       d.priced_at,
       d.priced_rows,
       d.priced_raw_probs,
       d.frozen_at
  from public.derived_band_price_marks d
$v$;
  comment on view public.v_prunable_band_price_marks is
    'Band price marks, for the archive (cut on for_date, 32 days at least). Service role only.';
  revoke all on public.v_prunable_band_price_marks from public, anon, authenticated;
  grant select on public.v_prunable_band_price_marks to service_role;

  execute $f$
create or replace function public.prune_band_price_marks(
  p_keep_days integer,
  p_dry_run boolean default true,
  p_before date default null,
  p_expected_rows bigint default null
) returns jsonb language plpgsql security definer
set search_path = public, pg_temp as $fn$
declare
  v_before date;
  v_doomed bigint; v_gone bigint;
begin
  if p_keep_days is null or p_keep_days < 32 then
    return jsonb_build_object('ok', false, 'error', 'keep_days must be at least 32: the readers take 31 days');
  end if;
  if p_dry_run is null then
    return jsonb_build_object('ok', false, 'error', 'p_dry_run must be explicit');
  end if;
  if not p_dry_run and p_expected_rows is null then
    return jsonb_build_object('ok', false, 'error', 'p_expected_rows is required for a committed prune');
  end if;
  v_before := least(coalesce(p_before, current_date - p_keep_days), current_date - p_keep_days);
  if not p_dry_run then
    perform set_config('lock_timeout', '2s', true);
    lock table public.derived_band_price_marks in share row exclusive mode;
  end if;
  select count(*) into v_doomed from public.derived_band_price_marks where for_date < v_before;
  if p_expected_rows is not null and v_doomed <> p_expected_rows then
    return jsonb_build_object('ok', false, 'error', 'archive row count mismatch', 'would_delete', v_doomed);
  end if;
  if p_dry_run then
    return jsonb_build_object('ok', true, 'dry_run', true, 'would_delete', v_doomed, 'older_than', v_before);
  end if;
  perform set_config('arbdesk.archiving', 'derived_band_price_marks', true);
  delete from public.derived_band_price_marks where for_date < v_before;
  get diagnostics v_gone = row_count;
  perform set_config('arbdesk.archiving', '', true);
  if v_gone <> v_doomed then
    raise exception 'prune_band_price_marks: counted %, deleted %; rollback', v_doomed, v_gone;
  end if;
  return jsonb_build_object('ok', true, 'deleted', v_gone, 'older_than', v_before);
end $fn$
$f$;
  revoke all on function public.prune_band_price_marks(integer, boolean, date, bigint) from public, anon, authenticated;
  grant execute on function public.prune_band_price_marks(integer, boolean, date, bigint) to service_role;

  if to_regclass('public.job_sla') is not null then
    insert into public.job_sla (job, cadence_minutes, cadence, scheduled_by) values
      ('archive_band_price_marks', 1440, 'daily at 02 UTC', 'archive_observations.yml, dispatched by the clock')
    on conflict (job) do update set cadence_minutes = excluded.cadence_minutes,
      cadence = excluded.cadence, scheduled_by = excluded.scheduled_by;
  end if;
end $migration$;

do $mig$
declare opts text[];
begin
  if to_regclass('public.v_calibration_evidence') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_verified_fact_band_outcome') is null
     or to_regclass('public.cities') is null then
    raise notice 'band price marks: v_calibration_evidence is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_calibration_evidence'::regclass;
  execute $v$create or replace view public.v_calibration_evidence as
with l as (
  select f.band_id, f.city_key, f.for_date, f.settled_yes,
         (f.for_date::timestamp at time zone coalesce(c.timezone, 'UTC')) as day_starts_at
    from public.v_verified_fact_band_outcome f
    left join public.cities c on c.city_key = f.city_key
   where f.for_date >= current_date - 31
)
select l.band_id,
       l.city_key,
       l.for_date,
       p.raw_prob        as prob,
       p.computed_at     as priced_at,
       l.day_starts_at,
       l.settled_yes
  from l
  -- The pre-day mark, by band: frozen at the cutoff that held then, whatever
  -- the city's timezone is now (derived_band_price_marks), else the table
  -- itself (sql/ad4_band_price_marks.sql).
  left join public.derived_band_price_marks k
         on k.band_id = l.band_id
  join lateral (
    select k.pre_raw_prob as raw_prob, k.pre_computed_at as computed_at
     where k.band_id is not null and k.pre_prob_id is not null
    union all
    (select bp.raw_prob, bp.computed_at
      from public.band_probabilities bp
     where bp.band_id = l.band_id
       and bp.computed_at < l.day_starts_at
       and k.band_id is null
     order by bp.computed_at desc, bp.prob_id desc
     limit 1)
  ) p on true$v$;
  if opts is not null then
    execute format('alter view public.v_calibration_evidence set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

do $mig$
declare opts text[];
begin
  if to_regclass('public.v_city_hit_history_live') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_fact_band_outcome_clean') is null
     or to_regclass('public.cities') is null
     or to_regclass('public.v_canonical_bands') is null
     or to_regclass('public.derived_edge_marks') is null
     or to_regclass('public.edges') is null then
    raise notice 'band price marks: v_city_hit_history_live is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_city_hit_history_live'::regclass;
  execute $v$create or replace view public.v_city_hit_history_live as
with ladder as (
  select o.city_key, o.for_date, o.band_id,
         o.band_lo, o.band_hi, o.open_low, o.open_high,
         o.settled_yes, o.observed_max_c,
         -- THE VENUE'S OWN LABEL: "22°C", "70-71°F", "18°C or below". Built
         -- from the edges this read "22-23" for the single-degree bucket 22°C
         -- and "70-72" for 70-71°F, because a band is half-open [lo, hi): a
         -- Celsius bucket is ONE temperature, a Fahrenheit one two. The
         -- computed form below is only a fallback, and it is half-open too.
         coalesce(cb.band_label,
           case
             when o.open_low  then '<= ' || trim(to_char(o.band_hi - 1, 'FM999990.#'))
             when o.open_high then '>= ' || trim(to_char(o.band_lo, 'FM999990.#'))
             when o.band_hi - o.band_lo = 1 then trim(to_char(o.band_lo, 'FM999990.#'))
             else trim(to_char(o.band_lo, 'FM999990.#')) || '-' || trim(to_char(o.band_hi - 1, 'FM999990.#'))
           end) as band_label,
         -- The city's own midnight at the start of the day being called.
         (o.for_date::timestamp at time zone coalesce(c.timezone, 'UTC')) as day_starts_at
    from v_fact_band_outcome_clean o
    left join cities c on c.city_key = o.city_key
    left join v_canonical_bands cb on cb.band_id = o.band_id
   where o.observed_max_c is not null
     and o.for_date >= current_date - 31
),
settled as (
  select city_key, for_date
    from ladder
   group by city_key, for_date
  having bool_or(settled_yes)
),
priced as (
  select l.*,
         p.prob          as p_pre,
         p.forecast_max_c, p.sigma_c, p.confidence, p.regime_label, p.centre_c,
         p.computed_at   as priced_at,
         case when k.band_id is not null then k.market_price
              else e.market_price end as market_pre
    from ladder l
    join settled d on d.city_key = l.city_key and d.for_date = l.for_date
    -- The desk's probability as it stood before the day began: the one it
    -- would have traded on (calibrated where calibration existed).
    -- The pre-day mark, by band: frozen at the cutoff that held then,
    -- whatever the city's timezone is now (derived_band_price_marks), else
    -- the table itself (sql/ad4_band_price_marks.sql).
    left join public.derived_band_price_marks bm
           on bm.band_id = l.band_id
    left join lateral (
      select coalesce(bm.pre_calibrated_prob, bm.pre_raw_prob) as prob,
             bm.pre_forecast_max_c as forecast_max_c, bm.pre_sigma_c as sigma_c,
             bm.pre_confidence as confidence, bm.pre_regime_label as regime_label,
             bm.pre_computed_at as computed_at, bm.pre_centre_c as centre_c
       where bm.band_id is not null and bm.pre_prob_id is not null
      union all
      (select coalesce(bp.calibrated_prob, bp.raw_prob) as prob,
             bp.forecast_max_c, bp.sigma_c, bp.confidence, bp.regime_label, bp.computed_at, bp.centre_c
        from band_probabilities bp
       where bp.band_id = l.band_id
         and bp.computed_at < l.day_starts_at
         and bm.band_id is null
       order by bp.computed_at desc, bp.prob_id desc
       limit 1)
    ) p on true
    -- The market's YES price at the same cutoff: the frozen mark, else the
    -- edge itself.
    left join derived_edge_marks k
           on k.band_id = l.band_id and k.mark = 'day' and k.cutoff_at = l.day_starts_at
    left join lateral (
      select x.market_price
        from edges x
       where x.band_id = l.band_id
         and x.side = 'YES'
         and x.computed_at < l.day_starts_at
         and k.band_id is null
       order by x.computed_at desc
       limit 1
    ) e on true
),
model_day as (
  select city_key, for_date,
         count(*)        as ladder_bands,
         count(p_pre)    as model_bands,
         sum(p_pre)      as model_mass
    from priced
   group by city_key, for_date
  having count(p_pre) > 0 and sum(p_pre) > 0
),
model_scored as (
  select p.*, d.ladder_bands, d.model_bands,
         p.p_pre / d.model_mass as p_model
    from priced p
    join model_day d on d.city_key = p.city_key and d.for_date = p.for_date
),
model_picks as (
  select m.city_key, m.for_date,
         max(m.ladder_bands)                                         as ladder_bands,
         max(m.model_bands)                                          as model_bands,
         max(m.observed_max_c)                                       as observed_max_c,
         max(m.forecast_max_c)                                       as forecast_max_c,
         max(m.sigma_c)                                              as sigma_c,
         max(m.confidence)                                           as confidence,
         max(m.regime_label)                                         as regime_label,
         max(m.priced_at)                                            as called_at,
         -- THE CENTRE THE CALL WAS PRICED ON (audit repair 3): from the newest
         -- row before the day, the same run as called_at - never the raw
         -- forecast_max_c the engine started from.
         (array_agg(m.centre_c order by m.priced_at desc nulls last, m.band_id))[1] as centre_c,
         max(m.day_starts_at)                                        as day_starts_at,
         max(m.band_label) filter (where m.settled_yes)              as winner,
         -- The most probable band; a tie goes to the lower one.
         (array_agg(m.band_label order by m.p_model desc nulls last,
                                          m.band_lo asc nulls first))[1] as model_call,
         max(m.p_model)                                              as model_call_prob,
         coalesce(max(m.p_model) filter (where m.settled_yes), 0)    as model_prob_on_winner,
         -- Multiclass Brier over the whole settled ladder; an unpriced band is 0.
         sum(power(coalesce(m.p_model, 0) - (case when m.settled_yes then 1 else 0 end), 2)) as brier_model,
         sum(power(1.0 / m.ladder_bands   - (case when m.settled_yes then 1 else 0 end), 2)) as brier_uniform
    from model_scored m
   group by m.city_key, m.for_date
),
-- Head to head: both sides, over the bands BOTH priced before the day,
-- renormalised over that same set, and only when it holds the winner.
common as (
  select * from priced where p_pre is not null and market_pre is not null
),
common_day as (
  select city_key, for_date,
         sum(p_pre)            as model_mass,
         sum(market_pre)       as market_mass,
         count(*)              as n_common,
         bool_or(settled_yes)  as winner_priced_by_both
    from common
   group by city_key, for_date
),
h2h as (
  select c.city_key, c.for_date, t.n_common,
         (array_agg(c.band_label order by c.market_pre desc nulls last,
                                          c.band_lo asc nulls first))[1]  as market_call,
         max(c.market_pre / t.market_mass)                                 as market_call_price,
         max(c.market_pre / t.market_mass) filter (where c.settled_yes)   as market_prob_on_winner,
         sum(power(c.p_pre / t.model_mass       - (case when c.settled_yes then 1 else 0 end), 2)) as brier_model_common,
         sum(power(c.market_pre / t.market_mass - (case when c.settled_yes then 1 else 0 end), 2)) as brier_market,
         sum(power(1.0 / t.n_common             - (case when c.settled_yes then 1 else 0 end), 2)) as brier_uniform_common
    from common c
    join common_day t on t.city_key = c.city_key and t.for_date = c.for_date
   where t.winner_priced_by_both and t.model_mass > 0 and t.market_mass > 0
   group by c.city_key, c.for_date, t.n_common
)
select
  m.city_key,
  c.display_name,
  c.unit,
  m.for_date,
  m.ladder_bands,
  m.model_bands,
  m.observed_max_c,
  m.forecast_max_c,
  round((m.forecast_max_c - m.observed_max_c)::numeric, 2)                  as error_c,
  m.sigma_c,
  m.confidence,
  m.regime_label,
  m.winner,
  m.model_call,
  round(m.model_call_prob::numeric, 4)                                      as model_call_prob,
  round(m.model_prob_on_winner::numeric, 4)                                 as model_prob_on_winner,
  (m.model_call = m.winner)                                                 as model_hit,
  round(m.brier_model::numeric, 4)                                          as brier_model,
  round(m.brier_uniform::numeric, 4)                                        as brier_uniform,
  m.called_at,
  round((extract(epoch from (m.day_starts_at - m.called_at)) / 3600.0)::numeric, 1) as hours_before_day,
  (h.city_key is not null)                                                  as head_to_head,
  h.n_common                                                                as bands_scored,
  h.market_call,
  round(h.market_call_price::numeric, 4)                                    as market_call_price,
  round(h.market_prob_on_winner::numeric, 4)                                as market_prob_on_winner,
  (h.market_call = m.winner)                                                as market_hit,
  round(h.brier_model_common::numeric, 4)                                   as brier_model_common,
  round(h.brier_market::numeric, 4)                                         as brier_market,
  round(h.brier_uniform_common::numeric, 4)                                 as brier_uniform_common,
  round(m.centre_c::numeric, 2)                                             as centre_c,
  round((m.centre_c - m.observed_max_c)::numeric, 2)                        as centre_error_c
from model_picks m
left join h2h h on h.city_key = m.city_key and h.for_date = m.for_date
left join cities c on c.city_key = m.city_key
where m.winner is not null
order by m.for_date desc, m.city_key$v$;
  if opts is not null then
    execute format('alter view public.v_city_hit_history_live set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

do $mig$
declare opts text[];
begin
  if to_regclass('public.v_hit_ladders') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_fact_band_outcome_clean') is null
     or to_regclass('public.cities') is null
     or to_regclass('public.v_canonical_bands') is null
     or to_regclass('public.v_canonical_markets') is null
     or to_regclass('public.v_verified_weather_outcomes') is null
     or to_regclass('public.derived_edge_marks') is null
     or to_regclass('public.edges') is null then
    raise notice 'band price marks: v_hit_ladders is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_hit_ladders'::regclass;
  execute $v$create or replace view public.v_hit_ladders as
with day as (
  select o.city_key, o.for_date,
         (((o.for_date - 1)::timestamp + interval '18 hours') at time zone c.timezone) as cutoff_at
    from public.v_fact_band_outcome_clean o
    join public.cities c using (city_key)
   where o.for_date >= current_date - 31
   group by o.city_key, o.for_date, c.timezone
  having count(*) filter (where o.settled_yes) = 1
)
select d.city_key, d.for_date, d.cutoff_at, o.band_id,
       cb.band_lo, cb.band_hi, cb.open_low, cb.open_high, cm.unit,
       o.settled_yes, v.observed_max_c,
       -- The eve's price, by band: frozen at the cutoff that held then,
       -- whatever the city's timezone is now (derived_band_price_marks,
       -- sql/ad4_band_price_marks.sql), else the table itself.
       case when bm.band_id is not null then coalesce(bm.eve_calibrated_prob, bm.eve_raw_prob)
            else (select coalesce(bp.calibrated_prob, bp.raw_prob)
                    from public.band_probabilities bp
                   where bp.band_id = o.band_id and bp.computed_at <= d.cutoff_at
                   order by bp.computed_at desc, bp.prob_id desc limit 1) end as live_prob,
       -- The eve's mark, frozen once its cutoff passed (derived_edge_marks,
       -- sql/ad4_80), else the edge itself: the edges prune keeps two days
       -- and never takes a mark it has not copied (plan v2 P1.6 phase 3).
       case when k.band_id is not null then k.market_price
            else (select e.market_price
                    from public.edges e
                   where e.band_id = o.band_id and e.side = 'YES' and e.computed_at <= d.cutoff_at
                   order by e.computed_at desc limit 1) end               as market_price
  from day d
  join public.v_fact_band_outcome_clean o on o.city_key = d.city_key and o.for_date = d.for_date
  join public.v_canonical_bands cb on cb.band_id = o.band_id
  join public.v_canonical_markets cm on cm.market_id = cb.market_id
  left join public.v_verified_weather_outcomes v
         on v.city_key = d.city_key and v.for_date = d.for_date
  left join public.derived_edge_marks k
         on k.band_id = o.band_id and k.mark = 'eve' and k.cutoff_at = d.cutoff_at
  left join public.derived_band_price_marks bm
         on bm.band_id = o.band_id$v$;
  if opts is not null then
    execute format('alter view public.v_hit_ladders set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;

do $mig$
declare opts text[];
begin
  if to_regclass('public.v_probability_reliability') is null
     or to_regclass('public.derived_band_price_marks') is null
     or to_regclass('public.band_probabilities') is null
     or to_regclass('public.v_fact_band_outcome_clean') is null
     or to_regclass('public.cities') is null then
    raise notice 'band price marks: v_probability_reliability is not installed here; nothing to replace';
    return;
  end if;
  select c.reloptions into opts from pg_class c where c.oid = 'public.v_probability_reliability'::regclass;
  execute $v$create or replace view public.v_probability_reliability as
with priced as (
  -- The probability the model produced, beside what actually happened. Joined
  -- on the exact pricing instant: fact_band_outcome.priced_at is copied from
  -- band_probabilities.computed_at when the outcome is frozen, so this pairs a
  -- settlement with the row that priced it rather than with a later reprice.
  select p.raw_prob, o.settled_yes
    from public.v_fact_band_outcome_clean o
    join public.cities c
      on c.city_key = o.city_key and coalesce(c.status, 'active') = 'active'
    -- Every row at priced_at, frozen (derived_band_price_marks: their raw_prob,
    -- one element a row), else the table itself (sql/ad4_band_price_marks.sql).
    left join public.derived_band_price_marks k
      on k.band_id = o.band_id and k.priced_at = o.priced_at
    join lateral (
      select x.raw_prob
        from unnest(k.priced_raw_probs) as x(raw_prob)
       where k.band_id is not null
      union all
      select bp.raw_prob
        from public.band_probabilities bp
       where bp.band_id = o.band_id and bp.computed_at = o.priced_at
         and k.band_id is null
    ) p on true
   where o.settled_yes is not null
     and o.for_date >= current_date - 31
     and p.raw_prob is not null
     and p.raw_prob >= 0 and p.raw_prob <= 1
),
bucketed as (
  select least(9, greatest(0, floor(raw_prob * 10)::int)) as bucket,
         raw_prob, settled_yes
    from priced
),
agg as (
  select bucket,
         count(*)::numeric                                        as n,
         sum(case when settled_yes then 1 else 0 end)::numeric     as wins,
         avg(raw_prob)::numeric                                    as mean_stated
    from bucketed
   group by bucket
),
wilson as (
  -- Wilson score interval, z = 1.96. Chosen over the normal approximation
  -- because the low deciles hold rates near 3% where the normal interval can
  -- run below zero and would hand back an impossible probability.
  select a.*,
         (a.wins / a.n)                                           as realised,
         ((a.wins + 1.9208) / (a.n + 3.8416))                     as centre,
         (1.96 / (a.n + 3.8416))
           * sqrt(a.wins * (a.n - a.wins) / a.n + 0.9604)         as halfwidth
    from agg a
),
bounds as (
  select w.*,
         greatest(0.0, w.centre - w.halfwidth) as wilson_lo,
         least(1.0,    w.centre + w.halfwidth) as wilson_hi
    from wilson w
)
select
  b.bucket,
  (b.bucket / 10.0)::numeric                                      as bucket_lo,
  ((b.bucket + 1) / 10.0)::numeric                                as bucket_hi,
  b.n::bigint                                                     as n,
  round(b.mean_stated, 6)                                         as mean_stated,
  round(b.realised, 6)                                            as realised,
  round(b.realised - b.mean_stated, 6)                            as gap,
  round(b.wilson_lo, 6)                                           as wilson_lo,
  round(b.wilson_hi, 6)                                           as wilson_hi,
  -- The nearest point of the interval to what the model said. Equal to
  -- mean_stated whenever the model's figure is already inside it.
  round(least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)), 6) as adjusted,
  -- What to add to any probability falling in this decile. Zero unless the
  -- measurement both clears the sample floor AND excludes the stated value.
  round(
    case when b.n >= 30
          and least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) <> b.mean_stated
         then least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) - b.mean_stated
         else 0 end, 6)                                           as shift,
  (b.n >= 30
     and least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) <> b.mean_stated)
                                                                  as applies,
  -- 30 band-rows is a floor against a freak decile, not a claim that 30 is
  -- enough: the Wilson rule is what actually decides, and it self-gates,
  -- because a thin bucket has an interval too wide to exclude anything.
  case
    when b.n < 30 then b.n || ' settled bands — too few to say anything'
    when least(b.wilson_hi, greatest(b.wilson_lo, b.mean_stated)) = b.mean_stated
      then 'stated ' || round(100 * b.mean_stated, 1) || '% sits inside the 95% interval ['
           || round(100 * b.wilson_lo, 1) || '%, ' || round(100 * b.wilson_hi, 1)
           || '%] on ' || b.n || ' bands — measured gap '
           || round(100 * (b.realised - b.mean_stated), 1) || 'pp is not yet distinguishable from zero'
    else 'stated ' || round(100 * b.mean_stated, 1) || '% is outside the 95% interval ['
         || round(100 * b.wilson_lo, 1) || '%, ' || round(100 * b.wilson_hi, 1)
         || '%] on ' || b.n || ' bands'
  end                                                             as note
from bounds b
order by b.bucket$v$;
  if opts is not null then
    execute format('alter view public.v_probability_reliability set (%s)', array_to_string(opts, ', '));
  end if;
end $mig$;
