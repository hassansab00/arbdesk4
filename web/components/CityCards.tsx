"use client";

import { useEffect, useMemo, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useQuery } from "@/lib/useQuery";
import { readAllRows } from "@/lib/readAll";
import { DataState } from "@/components/DataState";
import RefreshButton from "@/components/RefreshButton";
import { fmtPct, fmtPp, fmtPrice, pnlColor, regimeColor } from "@/lib/format";
import { fmtTemp, fmtTempDelta } from "@/lib/units";
import {
  buildCards, FORECASTS_DISAGREE_C, statusLabel, statusFor,
  type CityCard, type CityRow, type CurrentRow, type ForecastRow, type LadderRow,
  type LiveRow, type OwnModelRow, type StatusRow,
} from "@/lib/cityCards";
import { cityEvidence, momentLabel, type CityEvidence, type HindsightRow } from "@/lib/focus";
import { fmtDateTime, fmtDaysAhead, fmtResolutionDate } from "@/lib/time";
import CityPopup, { type HitSummaryRow, type ScoreRow } from "@/components/CityPopup";
import FrozenCallPanel from "@/components/FrozenCallPanel";
import { readFrozenCalls, selectedFrozenCall, type FrozenCall } from "@/lib/frozenCalls";
import CityTimingBadge from "@/components/CityTimingBadge";
import { checkpointReference, readCardTimingReports, type TimingReportRow } from "@/lib/cityManualGuide";
import Explain from './Explain';

/**
 * ONE CARD PER CITY: the call, at a glance, for the market you can still trade.
 *
 * Stored ladder rows, public forecasts, the desk model and station readings
 * build the live display. Existing public views supply original calls
 * separately; selecting a frozen moment never relabels a live price.
 */

const LADDER_MAX = 8000;
const FORECAST_MAX = 8000;
const MODEL_LABEL: Record<string, string> = {
  open_meteo_forecast: "Open-Meteo", open_meteo_best_match: "Open-Meteo best match", nws: "NWS",
};

function isoDay(offsetDays: number): string {
  return new Date(Date.now() + offsetDays * 86400000).toISOString().slice(0, 10);
}

/** The record a card shows: settled calls on target dates from this many days back. */
export const EVIDENCE_DAYS = 30;
/** The moments each card lists side by side; post-peak is labelled apart. */
const STRIP = ["day_ahead", "noon", "prepeak_1h"] as const;

/**
 * Props from the page's one selection (wave F): `cities` are the cards shown,
 * `moment` the frozen moment their original call, record and status are read at, `hindsight`
 * every frozen call (the page reads it once), `status` v_city_status. Without
 * them every active city is shown and no record or status is drawn.
 * `scorecard` (v_prediction_scorecard_all) and `summary` (v_city_hit_summary)
 * are the page's own reads, handed to a city's popup.
 */
export default function CityCards({ onPick, onRefreshStatus, cities, moment = "day_ahead", hindsight = [], status = [], statusError = null,
                                    scorecard = [], summary = [], dayAheadRecord = "unverified" }: {
  onPick?: (city: string) => void; onRefreshStatus?: () => void; cities?: string[]; moment?: string;
  dayAheadRecord?: "unverified" | "trailing" | "measured";
  hindsight?: HindsightRow[]; status?: StatusRow[]; statusError?: string | null;
  scorecard?: ScoreRow[]; summary?: HitSummaryRow[];
}) {
  const [pick, setPick] = useState("soonest");
  // THE CITY'S POPUP (Hassan, 10 Oct): which card is open, by city and day.
  const [open, setOpen] = useState<string | null>(null);
  const since = isoDay(-1);   // a city west of UTC is still trading yesterday's UTC date

  const citiesQ = useQuery<CityRow[]>(
    () => supabase.from("cities").select("city_key,display_name,unit,latitude,longitude,timezone").eq("status", "active").order("city_key"), []
  );
  const ladderQ = useQuery<LadderRow[]>(
    () => readAllRows<LadderRow>((from, to) =>
      supabase.from("v_prediction_ladder")
        .select("city_key,for_date,band_id,band_index,band_label,side,model_prob,forecast_max_c,sigma_c,confidence,regime_label,market_price,edge_net_pp,depth_5c,tradeable,block_reason,edge_at,band_lo,band_hi,open_low,open_high,centre_c,forecast_sigma_c,observed_floor_c,prob_at,priced_from")
        .gte("for_date", since).eq("closed", false)
        .order("for_date").order("city_key").order("band_id").order("side")
        .range(from, to), LADDER_MAX),
    [since], undefined, LADDER_MAX
  );
  const forecastQ = useQuery<ForecastRow[]>(
    () => readAllRows<ForecastRow>((from, to) =>
      supabase.from("v_forecast_convergence_all")
        .select("city_key,for_date,model,lead_days,forecast_max_c,run_at")
        .gte("for_date", since).eq("is_past", false)
        .order("city_key").order("for_date").order("model").order("lead_days")
        .range(from, to), FORECAST_MAX),
    [since], undefined, FORECAST_MAX
  );
  const ownQ = useQuery<OwnModelRow[]>(
    () => supabase.from("v_model_disagreement")
      .select("city_key,for_date,lead_days,predicted_max_c,nws_max_c,promotion_state")
      .gte("for_date", since).limit(1000),
    [since], undefined, 1000
  );
  const liveQ = useQuery<LiveRow[]>(
    () => supabase.from("live_weather")
      .select("city_key,local_date,temp_c,running_max_c,peak_window_state,day_decided,observed_at,source_kind"),
    []
  );
  // The ladders the hourly tick priced since the pricing run (plan v2.3 P4.9):
  // live, not the stored page rows, so a pick priced again at :36 shows now.
  const currentQ = useQuery<CurrentRow[]>(
    () => supabase.from("v_current_prediction")
      .select("city_key,target_date,band_id,prob,priced_at,source,checkpoint,centre_c,sigma_c,observed_floor_c,priced_from,pricing_at")
      .neq("source", "pricing").limit(3000),
    [], undefined, 3000
  );

  const reload = () => {
    citiesQ.refresh(); ladderQ.refresh(); forecastQ.refresh(); ownQ.refresh(); liveQ.refresh(); currentQ.refresh(); frozenQ.refresh(); timingQ.refresh();
    onRefreshStatus?.();
  };
  const dates = useMemo(
    () => Array.from(new Set((ladderQ.data ?? []).map((r) => r.for_date))).sort(), [ladderQ.data]);
  const cards = useMemo(() => {
    const all = buildCards(citiesQ.data ?? [], ladderQ.data ?? [], forecastQ.data ?? [],
                           ownQ.data ?? [], liveQ.data ?? [], pick, currentQ.data ?? []);
    if (!cities) return all;
    const want = new Set(cities);
    return all.filter((c) => want.has(c.city_key));
  }, [citiesQ.data, ladderQ.data, forecastQ.data, ownQ.data, liveQ.data, pick, currentQ.data, cities]);
  const recordFrom = useMemo(() => isoDay(-EVIDENCE_DAYS), []);
  const callDates = [...new Set(cards.map(c => c.for_date))].sort().join(',');
  const timingCities=[...new Set(cards.map(c=>c.city_key))].sort().join(',');
  const timingQ=useQuery<TimingReportRow[]>(()=>readCardTimingReports(supabase,timingCities?timingCities.split(','):[]),[timingCities]);
  const [timingNow,setTimingNow]=useState(()=>Date.now());
  // Only local report-expiry checks tick; the compact read has no polling loop.
  useEffect(()=>{const timer=setInterval(()=>setTimingNow(Date.now()),60000);return()=>clearInterval(timer);},[]);
  const timingReferences=useMemo(()=>new Map(cards.map(c=>[c.city_key,
    checkpointReference(timingQ.data ?? [],c.city_key,c.for_date,timingNow,hindsight)])),[cards,timingQ.data,timingNow,hindsight]);
  const frozenQ = useQuery<FrozenCall[]>(async () => {
    if (!callDates) return {data:[],error:null};
    return readFrozenCalls(supabase,moment,callDates.split(','));
  }, [callDates,moment]);
  const openCard = open ? cards.find((c) => `${c.city_key}|${c.for_date}` === open) ?? null : null;
  // The side panels are extras: a card still shows its ladder if one fails,
  // and says which one did, rather than the whole section going red.
  const sideErrors = [["forecasts", forecastQ.error], ["own model", ownQ.error], ["live weather", liveQ.error],
    ["prices since the pricing run", currentQ.error], ["city status", statusError]]
    .filter(([, e]) => e) as Array<[string, string]>;

  return (
    <section className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Every city at a glance</h2>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="text-muted">
            Trade date{" "}
            <select value={pick} onChange={(e) => setPick(e.target.value)}
              className="rounded border border-border bg-panel2 px-1.5 py-0.5 text-text">
              <option value="soonest">soonest open, per city</option>
              {dates.map((d) => <option key={d} value={d}>{fmtResolutionDate(d)}</option>)}
            </select>
          </label>
          <button onClick={reload}
            title="Re-reads the stored rows. They are refreshed at :12 and :42 past each hour and after every pipeline run."
            className="rounded border border-border px-2.5 py-1 text-xs text-text hover:bg-panel2">
            {ladderQ.loading ? "loading…" : "Reload"}
          </button>
          <RefreshButton job="P2.1_relearn" label="Reprice now" body={{ only: "prediction" }} onDone={reload} />
        </div>
      </div>
      <Explain><p className="max-w-3xl text-xs leading-relaxed text-muted">
        For each city, the market it can still trade. The <b className="text-text">frozen pick</b> follows
        the selected moment and trade date; later forecasts do not replace it. Below it, the
        <b className="text-text"> live forecast pick</b> can change as forecasts and observations arrive.
        Its probability, the market&rsquo;s pick, tradeable edges and forecast inputs describe the live
        pricing. Trades that side with the market come first; a trade against the market&rsquo;s favourite
        is marked and sorted after them.{" "}
        <b className="text-text">Reload</b> re-reads the stored rows (refreshed at :12 and :42 and after
        each pipeline run). <b className="text-text">Reprice now</b> runs the Intraday pipeline on
        GitHub Actions; press Reload once it has finished.
      </p></Explain>
      {sideErrors.length > 0 && (
        <p className="text-[11px] text-bad">
          Could not read {sideErrors.map(([n, e]) => `${n} (${e})`).join("; ")}. The cards show the rest.
        </p>
      )}
      {moment === "day_ahead" && dayAheadRecord !== "measured" && (
        <p className="rounded border border-warn/50 bg-warn/10 px-2 py-1 text-[11px] text-warn">
          {dayAheadRecord === "trailing"
            ? "Recent frozen day-ahead picks trail the saved market favourite. Quoted edges below are unvalidated model advantage."
            : "Recent frozen day-ahead evidence is unavailable or too thin to validate an advantage. Quoted edges below need verification."}
        </p>
      )}
      <DataState
        relation="v_prediction_ladder"
        truncated={ladderQ.truncated}
        loading={ladderQ.loading || citiesQ.loading}
        error={ladderQ.error ?? citiesQ.error}
        isEmpty={cards.length === 0}
        emptyTitle="No open market for any city"
        emptyBody={<>Nothing is priced for an open market yet. Market discovery (n8n P0.2) and the Intraday pipeline fill this.</>}
        onRetry={reload}
      >
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {cards.map((c) => <Card key={`${c.city_key}|${c.for_date}`} c={c} moment={moment}
            dayAheadRecord={dayAheadRecord}
            frozen={selectedFrozenCall(frozenQ.data ?? [],c.city_key,c.for_date,moment)}
            frozenLoading={frozenQ.loading} frozenError={frozenQ.error}
            onPick={(city) => { onPick?.(city); setOpen(`${c.city_key}|${c.for_date}`); }}
            st={statusFor(status, c.city_key, c.for_date, moment)}
            ev={cityEvidence(hindsight, c.city_key, moment, recordFrom)}
            strip={STRIP.map((m) => [m, cityEvidence(hindsight, c.city_key, m, recordFrom)] as const)}
            after={cityEvidence(hindsight, c.city_key, "postpeak_1h", recordFrom)}
            timing={timingReferences.get(c.city_key)!} timingLoading={timingQ.loading} timingError={timingQ.error}
            showRecord={hindsight.length > 0} />)}
        </div>
      </DataState>
      {openCard && (
        <CityPopup c={openCard} moment={moment} onClose={() => setOpen(null)}
          frozen={selectedFrozenCall(frozenQ.data ?? [],openCard.city_key,openCard.for_date,moment)}
          frozenLoading={frozenQ.loading} frozenError={frozenQ.error}
          city={(citiesQ.data ?? []).find((x) => x.city_key === openCard.city_key) ?? { city_key: openCard.city_key }}
          ladder={(ladderQ.data ?? []).filter((r) => r.city_key === openCard.city_key && r.for_date === openCard.for_date)}
          current={(currentQ.data ?? []).filter((r) => r.city_key === openCard.city_key
            && r.target_date === openCard.for_date && r.source !== "pricing")}
          status={statusFor(status, openCard.city_key, openCard.for_date, moment)}
          hindsight={hindsight} scorecard={scorecard}
          summary={summary.find((r) => r.city_key === openCard.city_key) ?? null} />
      )}
    </section>
  );
}

const STATUS_TONE: Record<StatusRow["status"], string> = {
  candidate: "border-good/60 text-good", watch: "border-warn/60 text-warn",
  insufficient: "border-border text-muted", unavailable: "border-bad/60 text-bad",
};

const rateText = (e: CityEvidence) =>
  e.n ? `${e.hits}/${e.n} (${Math.round((e.hits / e.n) * 100)}%)` : "none settled";

function Card({ c, onPick, moment, dayAheadRecord, st, ev, strip, after, showRecord, frozen, frozenLoading, frozenError, timing, timingLoading, timingError }: {
  c: CityCard; onPick?: (city: string) => void; moment: string; st: StatusRow | null;
  dayAheadRecord: "unverified" | "trailing" | "measured";
  ev: CityEvidence; strip: ReadonlyArray<readonly [string, CityEvidence]>; after: CityEvidence; showRecord: boolean;
  frozen: FrozenCall | null; frozenLoading: boolean; frozenError: string | null;
  timing:ReturnType<typeof checkpointReference>;timingLoading:boolean;timingError:string|null;
}) {
  const u = c.unit;
  const trusted = (moment !== "day_ahead" || dayAheadRecord === "measured")
    && st?.status === "candidate" && c.best && !c.best.against_market
    && !c.disagrees && !c.stale && c.market_band !== null;
  return (
    <div className={`cursor-pointer rounded border bg-panel p-3 text-xs hover:border-accent ${trusted ? "border-accent/60" : "border-border"}`}
      onClick={() => onPick?.(c.city_key)}>
      <div className="flex items-baseline justify-between gap-2">
        <button className="truncate text-sm font-semibold text-accent hover:underline"
          onClick={(e) => { e.stopPropagation(); onPick?.(c.city_key); }}
          title="Open this city's day in detail, and show it in the panels below">
          {c.name}
        </button>
        <span className="shrink-0 text-muted">
          {fmtResolutionDate(c.for_date)} · {fmtDaysAhead(c.for_date, c.timezone ?? undefined)}
        </span>
      </div>

      {/* THE DAY'S STATUS (v_city_status). The worst state that applies, its
          reason, and every other reason in the tooltip. A status never moves a
          probability: it says how far the numbers below can be relied on. */}
      {st && (
        <div className={`mt-1 rounded border px-2 py-0.5 text-[11px] ${STATUS_TONE[st.status]}`}
          title={`${(st.reasons ?? []).join("; ") || st.reason} · rules ${st.rules_version ?? "?"} · at ${momentLabel(moment)}`}>
          <b>{statusLabel(st)}</b> · {st.reason}
        </div>
      )}

      <FrozenCallPanel call={frozen} moment={moment} timezone={c.timezone} loading={frozenLoading} error={frozenError} />
      <CityTimingBadge reference={timing} loading={timingLoading} error={timingError} />
      {/* The operational ladder continues updating independently of the original call above. */}
      <div className="mt-2 rounded border border-border bg-panel2 px-2 py-1.5">
        <div className="text-[10px] uppercase tracking-wide text-muted">Live forecast pick · updates as new data arrives</div>
        {c.top_band ? (
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-2xl font-semibold tabular-nums">{c.top_band}</span>
            <span className="tabular-nums"><b>{fmtPct(c.top_prob, 0)}</b> likely</span>
            <span className="text-muted tabular-nums">· market charges {fmtPrice(c.top_yes_price)}</span>
          </div>
        ) : <div className="text-muted">not priced yet</div>}
        {c.favourite_dead && <div className="text-[11px] text-bad">the market treats this bucket as dead</div>}
        <div className="mt-0.5 tabular-nums">
          <span className="text-muted">Market&rsquo;s pick: </span>
          {c.market_band
            ? c.disagrees
              ? <><b className="text-warn">{c.market_band}</b> at <b>{fmtPrice(c.market_price)}</b></>
              : <span className="text-good">the same bucket, at {fmtPrice(c.market_price)}</span>
            : <span className="text-muted">no price</span>}
        </div>
        {c.disagrees && <div className="mt-1 text-[11px] text-warn">
          Watch: model and market favour different buckets. Check the frozen record and recent matched accuracy before relying on this pick.
        </div>}
      </div>
      {/* PRICED AGAIN (plan v2.3 P4.9). The pick above is a ladder the hourly
          tick priced after the pricing run, and says so: when, why, and that the
          edges and the market's prices beside it are still the pricing run's. */}
      {c.repriced && (
        <div className="mt-1 text-[11px] text-accent">
          Re-priced {fmtDateTime(c.repriced.at)}{" "}
          {c.repriced.reason === "station_max"
            ? "because the station passed the earlier pick"
            : `at the ${c.repriced.checkpoint ?? "hourly"} checkpoint`}
          {c.repriced.pricing_at ? <> (pricing run {fmtDateTime(c.repriced.pricing_at)})</> : null}; edges are
          from the pricing run.
        </div>
      )}
      {/* OUT OF DATE (plan v2.3 P4.8). The pick is a price made at priced_at;
          when the station has since passed its bucket, say so rather than show
          it as current. The bucket is not swapped for another: a new pick
          needs a new price, and the next pricing run makes one. */}
      {c.stale && (
        <div className="mt-1 rounded border border-bad/60 px-2 py-1 text-[11px] text-bad">
          <b>Out of date.</b> Priced {c.priced_at ? fmtDateTime(c.priced_at) : "earlier"}, when the day&rsquo;s
          maximum was {c.stale.floor_c_then !== null ? fmtTemp(c.stale.floor_c_then, u) : "not yet recorded"};
          the station has since reached {fmtTemp(c.stale.max_c_now, u)}.{" "}
          {c.stale.standing === "impossible"
            ? "This bucket can no longer win."
            : "This bucket can now win only if the venue reads the day a bucket lower than the station."}{" "}
          The next pricing run replaces this pick.
        </div>
      )}
      {!c.stale && c.live?.running_max_c != null && c.live.source_kind !== "model" && c.centre_c !== null
        && c.live.running_max_c > c.centre_c && (
        <div className="mt-0.5 text-[11px] text-accent">
          already {fmtTemp(c.live.running_max_c, u)} today, above the centre the ladder used
          {c.priced_floor_c !== null && c.live.running_max_c <= c.priced_floor_c
            ? "; the price counted that floor" : "; the price has not seen that reading yet"}
        </div>
      )}
      {c.centre_outside_forecasts && (c.priced_from?.includes("station_correction:")
        ? (
          <div className="mt-0.5 text-[11px] text-muted">
            the centre is outside every public forecast: the station correction moved it{" "}
            {c.centre_c !== null && c.raw_forecast_c !== null
              ? fmtTempDelta(c.centre_c - c.raw_forecast_c, u) : ""}{" "}
            from the raw forecast, by each model&rsquo;s measured error at this station
          </div>
        ) : (
          <div className="mt-0.5 text-[11px] text-bad">
            the centre the pick is built on is outside every public forecast for this day - treat it with suspicion
          </div>
        ))}
      {c.forecast_spread_c !== null && c.forecast_spread_c >= FORECASTS_DISAGREE_C && (
        <div className="mt-0.5 text-[11px] text-bad">
          the public forecasts disagree by {fmtTempDelta(c.forecast_spread_c, u).replace("+", "")} - an uncertain day
        </div>
      )}

      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
        {c.live && (
          <>
            <dt className="text-muted">Today so far</dt>
            <dd className="tabular-nums">
              max {fmtTemp(c.live.running_max_c, u)} · now {fmtTemp(c.live.temp_c, u)}
              {c.live.day_decided ? <b className="ml-1 text-accent">cooling trend</b>
                : c.live.peak_window_state ? <span className="ml-1 text-muted">{c.live.peak_window_state}</span> : null}
            </dd>
          </>
        )}
        <dt className="text-muted">Largest quoted tradeable edge</dt>
        <dd className="tabular-nums">
          {c.best
            ? <><b className={c.best.against_market ? "text-muted" : pnlColor(c.best.edge)}>{fmtPp(c.best.edge)}</b>{" "}
                {c.best.side} {c.best.band} @ {fmtPrice(c.best.price)}
                {c.best.depth !== null && <span className="text-muted"> · depth ${Math.round(c.best.depth)}</span>}
                {c.best.against_market && <span className="block text-bad">against the market&rsquo;s favourite - not a trade the record supports</span>}</>
            : <span className="text-muted">no positive tradeable edge{c.blocked ? ` (mostly ${c.blocked})` : ""}</span>}
        </dd>
      </dl>

      {/* THE RECORD BEHIND THE PICK (wave F, F.4): this city's frozen calls at
          the chosen moment over the last 30 target dates, from
          v_prediction_hindsight. Day ahead, noon and pre-peak are listed apart;
          after the peak is labelled apart, because by then the day has mostly
          answered itself. */}
      {showRecord && (
        <div className="mt-2 border-t border-border pt-1.5 text-[11px]">
          <div className="text-[10px] uppercase tracking-wide text-muted">
            Its record at {momentLabel(moment)}, last {EVIDENCE_DAYS} days
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
            <dt className="text-muted">Top pick right</dt>
            <dd className="tabular-nums">
              {rateText(ev)}
              {ev.interval && <span className="text-muted"> · 95% {Math.round(ev.interval[0] * 100)}–{Math.round(ev.interval[1] * 100)}%</span>}
            </dd>
            <dt className="text-muted" title="Realised hit rate minus the average stated probability of the top pick. Negative: more confident than it turned out to deserve.">
              Calibration gap
            </dt>
            <dd className="tabular-nums">
              {ev.gap === null ? <span className="text-muted">—</span>
                : <>{ev.gap > 0 ? "+" : ""}{(ev.gap * 100).toFixed(0)} pp <span className="text-muted">(claimed {Math.round((ev.claimed ?? 0) * 100)}%)</span></>}
            </dd>
            <dt className="text-muted" title="Observed maximum minus the priced centre, on the settled days that recorded a centre.">
              Temperature error
            </dt>
            <dd className="tabular-nums">
              {ev.mae === null ? <span className="text-muted">—</span>
                : <>{fmtTempDelta(ev.mae, u).replace("+", "")} mean miss · bias {fmtTempDelta(ev.bias ?? 0, u)} <span className="text-muted">({ev.errN} days)</span></>}
            </dd>
            <dt className="text-muted" title="On the days the market had a favourite at the same moment: how often its favourite won, against how often this engine's pick did on those same days.">
              Market vs model
            </dt>
            <dd className="tabular-nums">
              {ev.marketN
                ? <>market {ev.marketHits}/{ev.marketN} · model {ev.modelHitsOnMarketDays}/{ev.marketN} <span className="text-muted">same days</span></>
                : <span className="text-muted">no day both called</span>}
            </dd>
          </dl>
          <div className="mt-0.5 text-[10px] text-muted">
            {strip.map(([m, e]) => <span key={m} className="mr-2">{momentLabel(m)} {rateText(e)}</span>)}
            <span className="border-l border-border pl-2">after the peak {rateText(after)}</span>
          </div>
        </div>
      )}

      {/* INPUTS, NOT ANSWERS. Each is a forecast of the day's maximum; the
          pick above is the bucket the engine's probabilities favour after
          spreading its centre by the measured error. */}
      <div className="mt-2 border-t border-border pt-1.5 text-[11px]">
        <div className="text-[10px] uppercase tracking-wide text-muted">What the pick is built from</div>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
          <dt className="text-muted" title="The temperature this ladder was integrated on (band_probabilities.centre_c): the forecast after every correction the engine applied - the station correction, the station-model blend, the day's trajectory. The raw public input it started from is shown under it. A forecast, not the pick - the pick is the bucket with the most probability once the width is spread around this centre and the day's maximum so far is counted.">
            {(c.priced_from?.startsWith("wxrd3:") || c.priced_from?.startsWith("predictive-product:")) ? "Prediction model" : "Forecast centre"}
          </dt>
          <dd className="tabular-nums">
            {(c.priced_from?.startsWith("wxrd3:") || c.priced_from?.startsWith("predictive-product:"))
              ? <span>{c.priced_from?.startsWith("predictive-product:") ? c.priced_from_words : "WXPredict v3 · direct bucket distribution"}
                  <span className="block text-[10px] text-muted">{c.priced_from?.startsWith("predictive-product:") ? "This release passed original forward calls against the incumbent and saved market. Its version is recorded with this price." : "Five seeded fits use station reports, weather-model forecasts and past station errors. The pick is the most probable bucket, not an average temperature or the market favourite."}</span>
                </span>
              : c.centre_c !== null ? fmtTemp(c.centre_c, u) : <span className="text-muted">not recorded for this price</span>}
            {c.sigma_c !== null && <span className="text-muted"> ± {fmtTempDelta(c.sigma_c, u).replace("+", "")}</span>}
            {c.confidence !== null && <span className="text-muted"> · confidence {fmtPct(c.confidence, 0)}</span>}
            {c.regime && <span className={`ml-1 ${regimeColor(c.regime)}`}>{c.regime}</span>}
            {(c.raw_forecast_c !== null || c.priced_from_words) && (
              <span className="block text-[10px] text-muted" title={c.priced_from ?? undefined}>
                {c.raw_forecast_c !== null && <>raw input {fmtTemp(c.raw_forecast_c, u)}</>}
                {c.raw_forecast_c !== null && c.priced_from_words && " · "}
                {c.priced_from_words && <>priced from {c.priced_from_words}</>}
              </span>
            )}
          </dd>
          <dt className="text-muted">Public forecasts</dt>
          <dd className="tabular-nums">
            {c.forecasts.length === 0 ? <span className="text-muted">none for this day</span>
              : c.forecasts.map((f) => (
                <span key={f.model} className="mr-2" title={f.run_at ? `run ${fmtDateTime(f.run_at)}` : undefined}>
                  {MODEL_LABEL[f.model] ?? f.model} {fmtTemp(f.max_c, u)}
                </span>))}
          </dd>
          <dt className="text-muted" title="The desk's own weather model. Until it is promoted it is measured beside the forecasts and does not move the pick.">
            Desk model · station comparison
          </dt>
          <dd className="tabular-nums">
            {c.own?.predicted_max_c != null
              ? <>{fmtTemp(c.own.predicted_max_c, u)}{" "}
                  <span className="text-muted">({c.own.promotion_state === "shadow"
                    ? "shadow - measured, not used in the pick" : c.own.promotion_state ?? "state unknown"})</span></>
              : <span className="text-muted">no prediction for this day</span>}
          </dd>
        </dl>
      </div>

      <div className="mt-2 text-[10px] text-muted">
        {c.priced_at ? <>probabilities priced {fmtDateTime(c.priced_at)}</> : "not priced yet"}
        {c.edges_at && c.edges_at !== c.priced_at && <> · edges {fmtDateTime(c.edges_at)}</>}
        {st?.station_age_h != null && <> · station report {Number(st.station_age_h).toFixed(1)} h ago</>}
        {st?.forecast_run_at && <> · forecast run {fmtDateTime(st.forecast_run_at)}</>}
      </div>
    </div>
  );
}
