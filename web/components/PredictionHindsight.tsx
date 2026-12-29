"use client";

import { useMemo } from "react";
import { supabase } from "@/lib/supabase";
import { useQuery } from "@/lib/useQuery";
import { DataState } from "@/components/DataState";
import { compareFocus, summariseByMoment, type HindsightRow } from "@/lib/focus";
import type { FocusSet } from "@/components/FocusFilter";
import { displayTz, fmtDateTime, tzLabel } from "@/lib/time";
import { captureDelay } from "@/lib/cityValidation";
import {sideIdentity} from '../lib/originalSides';
import {OriginalSideCell,OriginalSideHistory,useOriginalSideRows} from './OriginalSideResults';
import Explain from './Explain';

/**
 * WAS THE DESK RIGHT? - graded only on calls frozen before the answer.
 *
 * Until 26 Sep this panel graded each band's LATEST probability, with no time
 * limit. The engine re-prices through the day and after it, reading the
 * running maximum, so what it graded was mostly the thermometer read back:
 * over its last 30 days 627 of 647 city-days had last been priced after 15:00
 * local, 306 after the day had ended, and it showed 25 Sep as 32 hits of 35.
 *
 * Every row now names the moment its call was frozen (called_when):
 *   day_ahead    the last probability computed before the city's local day
 *                began - the forecast in the only sense that matters
 *   d1_eve ...   the prediction checkpoints, each written once at a fixed
 *                local time and never changed, graded against the bucket the
 *                venue confirmed
 *   postpeak_1h  an hour after the peak the day has mostly answered itself;
 *                shown apart and never as the headline
 *
 * THE HEADLINE IS THE CALIBRATION GAP of the day-ahead call, not the hit rate.
 * A hit rate alone cannot be judged - eleven buckets means blind guessing
 * scores about 9% - and what matters is whether the stated confidence matches
 * the realised frequency. The market's record on the same days sits beside
 * the engine's, because that is the price any edge has to beat.
 *
 * THE TOTALS FOLLOW THE PAGE'S CITY SELECTION (wave F, 6 Oct). The page reads
 * every row of v_prediction_hindsight a page at a time (readAllRows, with a
 * truncation flag) and passes them in; the totals below are added up from the
 * visible rows by lib/focus.ts summariseByMoment, with the view's own filters.
 * Both cover the last 30 days (sql/ad4_prediction_history_30_days.sql).
 * The database's total (v_prediction_hindsight_summary, every city traded in
 * them) is still read: the same function over every row must equal it, and
 * when it does not the panel says the rows are incomplete rather than show a
 * total built on a short read.
 *
 * ONE CALL PER CHECKPOINT (4 Oct). A checkpoint captured by two engine
 * versions counts once, the first capture (v_checkpoint_calls.first_call);
 * 81 second captures had been counted as city-days. The selector below picks
 * the detail table AND the summary line above it; the headline stays the
 * day-ahead call and says so. Each row shows the checkpoint's scheduled local
 * time beside the moment it was actually captured.
 */

type Summary = {
  called_when: string; call_order: number; after_peak: boolean;
  days: number; hits: number; claimed_pct: number | null;
  market_days: number; market_hits: number; model_hits_on_market_days: number;
  mae_c: number | null; bias_c: number | null;
  first_day: string | null; last_day: string | null;
};

type Row = {
  city_key: string; for_date: string; called_when: string; called_at: string | null;
  predicted_band: string | null; predicted_pct: number | null;
  actual_band: string | null; observed_max_c: number | null;
  forecast_max_c: number | null; forecast_error_c: number | null;
  hit: boolean | null; market_band: string | null; market_hit: boolean | null;
  outcome_source: string | null;
  scheduled_local: string | null; engine_version: string | null;
  call_order?: number | null; after_peak?: boolean | null; prob_on_winner?: number | string | null;
};

const n = (v: unknown) => {
  const x = typeof v === "number" ? v : parseFloat(String(v ?? ""));
  return Number.isFinite(x) ? x : null;
};

export const MOMENT: Record<string, string> = {
  day_ahead: "Day ahead",
  d1_eve: "Evening before",
  morning: "Morning",
  noon: "12:00 local · scheduled",
  prepeak_2h: "2 h before typical peak",
  prepeak_1h: "1 h before typical peak",
  postpeak_1h: "1 h after typical peak",
};

const WHEN: Record<string, string> = {
  day_ahead: "the last pricing before the city's local day began",
  d1_eve: "scheduled at 18:00 on the previous day in the city's timezone",
  morning: "scheduled at 09:00 in the city's timezone",
  noon: "scheduled at local noon; the actual capture can follow the day's peak",
  prepeak_2h: "scheduled two hours before the typical peak; see the actual capture time and delay",
  prepeak_1h: "scheduled one hour before the typical peak; see the actual capture time and delay",
  postpeak_1h: "scheduled one hour after the city's typical monthly peak; today's maximum is not guaranteed final",
};

/** One moment's record, with the interval that says whether its gap means anything. */
export function summarise(s: Summary) {
  const days = Number(s.days);
  const hits = Number(s.hits);
  if (!days) return null;
  const actual = hits / days;
  const claimed = (n(s.claimed_pct) ?? 0) / 100;
  // Two standard errors on the realised rate. A gap inside this band is not
  // yet evidence of miscalibration.
  const ci = 2 * Math.sqrt((actual * (1 - actual)) / days);
  const md = Number(s.market_days);
  return {
    days, hits, actual, claimed, ci,
    gap: actual - claimed,
    significant: Math.abs(actual - claimed) > ci,
    marketDays: md,
    marketRate: md ? Number(s.market_hits) / md : null,
    modelRateOnMarketDays: md ? Number(s.model_hits_on_market_days) / md : null,
    mae: n(s.mae_c),
    bias: n(s.bias_c),
  };
}

const pct = (x: number) => `${(x * 100).toFixed(1)}%`;

/** "2026-10-03 09:00" from a timestamp without a zone (the city's local clock). */
export const localClock = (v: string | null) => (v ? v.replace("T", " ").slice(0, 16) : "—");

/** "09:36 UTC" from a timestamptz. */
export const utcClock = (v: string | null) => {
  if (!v) return "—";
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? "—" : `${d.toISOString().slice(11, 16)} UTC`;
};

/** A row's verdict; a call not yet graded is pending, never a miss. */
export const verdict = (hit: boolean | null) => (hit === null ? "pending" : hit ? "hit" : "miss");

export default function PredictionHindsight({
  rows: allRows, loading, error, truncated, onRetry, cities, active, focus, universe, moment, setMoment, cityZones = {},
}: {
  rows: HindsightRow[]; loading: boolean; error: string | null; truncated: boolean; onRetry: () => void;
  /** the page's selection and every active city today */
  cities: string[]; active: string[]; focus: FocusSet | null;
  /** the cities the focus is judged against, frozen when it was recorded (focus_set_universes) */
  universe: string[] | null;
  moment: string; setMoment: (m: string) => void;
  cityZones?: Record<string, string | null>;
}) {
  // The database's own total over every city, the reference the rows must add up to.
  const sq = useQuery<Summary[]>(
    () => supabase.from("v_prediction_hindsight_summary").select("*").order("call_order"),
    [], 1800000, 50);
  const shown = useMemo(() => {
    const want = new Set(cities);
    return (allRows as Row[]).filter((r) => want.has(r.city_key));
  }, [allRows, cities]);
  const summaries = useMemo(() => summariseByMoment(shown as HindsightRow[]) as Summary[], [shown]);
  // Every row, every city: must equal the database's summary, moment by moment.
  const short = useMemo(() => {
    const mine = new Map(summariseByMoment(allRows as HindsightRow[]).map((x) => [x.called_when, x]));
    return (sq.data ?? []).filter((x) => {
      const m = mine.get(x.called_when);
      return !m || Number(m.days) !== Number(x.days) || Number(m.hits) !== Number(x.hits);
    }).map((x) => x.called_when);
  }, [allRows, sq.data]);
  const rows = useMemo(() => shown.filter((r) => r.called_when === moment)
    .sort((a, b) => (a.for_date < b.for_date ? 1 : a.for_date > b.for_date ? -1 : a.city_key.localeCompare(b.city_key)))
    .slice(0, 300), [shown, moment]);
  const sideRows=useOriginalSideRows(rows.map(r=>sideIdentity(r.city_key,r.for_date,r.called_when,r.called_at,r.predicted_band,r.engine_version)));
  // Judged against the universe recorded with the set, never today's roster:
  // a city retired or added later must not move its record in or out.
  const versus = useMemo(() => {
    if (!focus || !universe) return null;
    // The rows cover 30 days: a window that opened before them would be read short.
    if (focus.evaluate_from < new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10)) return null;
    const members = focus.city_keys.filter((k) => universe.includes(k));
    return compareFocus(allRows as HindsightRow[], members, universe, moment,
                        focus.evaluate_from, focus.window_to);
  }, [allRows, focus, universe, moment]);
  const head = useMemo(() => {
    const d = summaries.find(x => x.called_when === "day_ahead");
    return d ? summarise(d) : null;
  }, [summaries]);
  const chosen = useMemo(() => {
    const d = summaries.find(x => x.called_when === moment);
    return d ? summarise(d) : null;
  }, [summaries, moment]);
  const before = summaries.filter(x => !x.after_peak);
  const after = summaries.filter(x => x.after_peak);
  const s = head;

  const line = (x: Summary) => {
    const r = summarise(x);
    if (!r) return null;
    return <tr key={x.called_when} className="border-t border-border">
      <td className="px-2 py-1" title={WHEN[x.called_when] ?? ""}>{MOMENT[x.called_when] ?? x.called_when}</td>
      <td className="px-2 py-1 font-mono">{r.days}</td>
      <td className="px-2 py-1 font-mono">{pct(r.actual)}</td>
      <td className="px-2 py-1 font-mono text-muted">{pct(r.claimed)}</td>
      <td className={`px-2 py-1 font-mono ${r.significant ? (r.gap < 0 ? "text-bad" : "text-good") : "text-muted"}`}
          title={`±${(r.ci * 100).toFixed(1)}pp at 95% on ${r.days} days`}>
        {r.gap > 0 ? "+" : ""}{(r.gap * 100).toFixed(1)} pp{r.significant ? "" : " (noise)"}
      </td>
      <td className="px-2 py-1 font-mono">
        {r.marketRate === null ? "—" : `${pct(r.marketRate)} vs ${pct(r.modelRateOnMarketDays ?? 0)}`}
      </td>
      <td className="px-2 py-1 font-mono text-muted">{r.marketDays || "—"}</td>
      <td className="px-2 py-1 text-muted">{x.first_day === x.last_day ? x.first_day : `${x.first_day} – ${x.last_day}`}</td>
    </tr>;
  };

  return <section className="space-y-2">
    <h2 className="text-sm font-semibold">Was it right?</h2>
    <p className="text-xs text-muted">
      The last 30 days, refreshed every 30 minutes while this tab is visible. Older calls stay on record.{" "}
      <button type="button" className="underline" onClick={() => { onRetry(); sq.refresh(); }}>
        Refresh now
      </button>
    </p>
    <Explain><p className="max-w-3xl text-xs leading-relaxed text-muted">
      These are <strong>saved original calls</strong>, scored only
      after the day settled: the day-ahead call is the last pricing before the city&apos;s local day
      began, and each checkpoint is recorded once after its scheduled city-local time. Nothing
      captured before its scheduled local moment counts. The actual capture time is shown separately;
      the hourly tick can arrive after the scheduled time. <strong>The number that matters is the gap</strong>{" "}
      between what the desk claimed and what happened — a hit rate on its own says nothing, since
      eleven buckets means blind guessing scores about 9%.
    </p></Explain>
    <Explain><p className="max-w-3xl text-xs text-muted">
      A saved call is not proof it preceded the day&apos;s actual maximum. Peak-relative names use a typical monthly peak;
      the capture window extends 75 minutes after the schedule. Use the verified before-expected-peak filter in City accuracy
      to separate late captures and missing timing evidence. Live forecast updates never replace these saved calls.
    </p></Explain>
    <p className="text-[11px] text-muted">
      Totals for the {cities.length === active.length ? `${active.length} active cities` : `${cities.length} selected ${cities.length === 1 ? "city" : "cities"}`},
      added up from the visible rows.
    </p>
    {short.length > 0 && !loading && !error && <p className="text-[11px] text-warn">
      The rows read do not add up to the database&apos;s own count at {short.map((k) => MOMENT[k] ?? k).join(", ")}
      (v_prediction_hindsight_summary): a day may have settled between the two reads, or the read is
      short. Reload before relying on these totals.
    </p>}
    <DataState
      relation="v_prediction_hindsight"
      truncated={truncated}
      loading={loading} error={error} isEmpty={!summaries.length}
      emptyTitle="Nothing has settled yet"
      emptyBody={<>A day appears here once its outcome is banked - into{" "}
        <code className="rounded bg-panel2 px-1">fact_band_outcome</code> for the day-ahead call and{" "}
        <code className="rounded bg-panel2 px-1">fact_checkpoint_outcome</code> for the checkpoints -
        which the daily pipeline does after the day ends and the venue confirms the winner.</>}
      onRetry={onRetry}
    >
      {s && <div className="grid gap-3 rounded border border-border bg-panel p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div>
          <div className="text-xs text-muted">Day-ahead top pick was right</div>
          <div className="font-mono text-xl">{pct(s.actual)}</div>
          <div className="text-xs text-muted">{s.hits} of {s.days} city-days</div>
        </div>
        <div>
          <div className="text-xs text-muted">The desk claimed</div>
          <div className="font-mono text-xl">{pct(s.claimed)}</div>
          <div className="text-xs text-muted">average stated confidence</div>
        </div>
        <div title="Realised minus claimed. Negative means it was more confident than it turned out to deserve.">
          <div className="text-xs text-muted">Calibration gap</div>
          <div className={`font-mono text-xl ${s.significant ? (s.gap < 0 ? "text-bad" : "text-good") : "text-muted"}`}>
            {s.gap > 0 ? "+" : ""}{(s.gap * 100).toFixed(1)} pp
          </div>
          <div className="text-xs text-muted">±{(s.ci * 100).toFixed(1)} at 95%</div>
        </div>
        <div title="On the days the market had a favourite before the day began: how often its favourite won, against how often the engine's did on those same days.">
          <div className="text-xs text-muted">Market vs engine, same days</div>
          <div className="font-mono text-xl">
            {s.marketRate === null ? "—" : `${pct(s.marketRate)} / ${pct(s.modelRateOnMarketDays ?? 0)}`}
          </div>
          <div className="text-xs text-muted">{s.marketDays} city-days both called</div>
        </div>
        <div title="Positive means the day came out warmer than the centre the engine priced (recorded from 23 Sep; days without one are left out).">
          <div className="text-xs text-muted">Priced centre error</div>
          <div className="font-mono text-xl">{s.mae === null ? "—" : `${s.mae.toFixed(2)}°C`}</div>
          <div className="text-xs text-muted">
            mean absolute{s.bias === null ? "" : `; bias ${s.bias > 0 ? "+" : ""}${s.bias.toFixed(2)}°C`}
          </div>
        </div>
      </div>}

      {s && <p className={`text-xs ${s.significant ? "text-warn" : "text-muted"}`}>
        {s.significant
          ? s.gap < 0
            ? `Overconfident: it states ${pct(s.claimed)} on its best bucket and hits ${pct(s.actual)}. `
              + `The gap is larger than the ${(s.ci * 100).toFixed(1)}pp interval on ${s.days} days, so it is `
              + `unlikely to be noise — the stated probabilities are too high, not the forecast too wrong.`
            : `Underconfident: it hits ${pct(s.actual)} while only claiming ${pct(s.claimed)}, by more than `
              + `the ${(s.ci * 100).toFixed(1)}pp interval. Edges computed from these probabilities are understated.`
          : `Claimed ${pct(s.claimed)} and hit ${pct(s.actual)} over ${s.days} days. The difference is inside `
            + `the ±${(s.ci * 100).toFixed(1)}pp interval, so there is no measured miscalibration yet — `
            + `not the same as being well calibrated, only that this much evidence cannot tell.`}
      </p>}

      <div className="overflow-x-auto rounded border border-border">
        <table className="w-full text-xs">
          <thead className="bg-panel2 text-muted"><tr>
            {["Call frozen", "City-days", "Engine hit", "Claimed", "Gap", "Market / engine, same days", "Market days", "Settled days"]
              .map((h, i) => <th key={i} className="px-2 py-1.5 text-left font-normal">{h}</th>)}
          </tr></thead>
          <tbody>
            {before.map(line)}
            {after.length > 0 && <tr className="border-t border-border bg-panel2">
              <td colSpan={8} className="px-2 py-1 text-muted">
                After the typical peak — later information, shown separately; the maximum may still rise.
              </td>
            </tr>}
            {after.map(line)}
          </tbody>
        </table>
      </div>
      <Explain><p className="text-xs text-muted">
        &quot;(noise)&quot; means the gap is inside two standard errors of the hit rate on that many
        days. These are the last 30 days, so samples are small.
      </p></Explain>
    </DataState>

    {focus && versus && <FocusVersus v={versus} focus={focus} />}

    <div className="flex flex-wrap items-center gap-2 pt-2 text-xs">
      <span className="text-muted">Show the calls frozen at</span>
      {Object.keys(MOMENT).map(k =>
        <button key={k} onClick={() => setMoment(k)}
          className={`rounded border px-2 py-0.5 ${moment === k ? "border-accent text-accent" : "border-border text-muted"}`}>
          {MOMENT[k]}
        </button>)}
    </div>
    <p className="text-xs text-muted">
      <strong>{MOMENT[moment] ?? moment}</strong>: {WHEN[moment] ?? ""}.{" "}
      {chosen
        ? <>Right on {chosen.hits} of {chosen.days} city-days ({pct(chosen.actual)}), claiming {pct(chosen.claimed)}
          {chosen.marketRate === null ? "" : `; the market's favourite ${pct(chosen.marketRate)} against the engine's ${pct(chosen.modelRateOnMarketDays ?? 0)} on the ${chosen.marketDays} city-days both called`}.
          {moment !== "day_ahead" && " One call per city-day: the checkpoint's first capture."}</>
        : "Nothing settled at this moment yet."}
      {moment !== "day_ahead" && " The headline above is the day-ahead call, not this one."}
    </p>
    <DataState
      relation="v_prediction_hindsight"
      truncated={false}
      loading={loading} error={error} isEmpty={!rows.length}
      emptyTitle="No settled calls at this moment yet"
      emptyBody={<>{WHEN[moment]}. Rows appear after the day ends and its outcome is banked.</>}
      onRetry={onRetry}
    >
      <div className="overflow-x-auto rounded border border-border">
        <table className="w-full text-xs">
          <thead className="bg-panel2 text-muted"><tr>
            {["Day", "City", "Scheduled (city local)", "Captured (city local)", "Capture delay", "Your time", "Engine called", "Sure", "Market called", "Actual", "Observed", "Priced centre", "Error", "Prediction", "Source", "YES buy / YES net P&L", "NO buy / NO net P&L"]
              .map((h, i) => <th key={i} className="px-2 py-1.5 text-left font-normal">{h}</th>)}
          </tr></thead>
          <tbody>
            {rows.map(r => <tr key={`${r.city_key}-${r.for_date}-${r.called_when}`} className="border-t border-border">
              <td className="whitespace-nowrap px-2 py-1">{r.for_date}</td>
              <td className="px-2 py-1">{r.city_key}</td>
              <td className="whitespace-nowrap px-2 py-1 font-mono text-muted"
                  title={r.scheduled_local ? "the checkpoint's time on the city's own clock" : "the day-ahead call has no fixed time: it is the last pricing before the local day began"}>
                {r.scheduled_local ? localClock(r.scheduled_local) : "before the day"}
              </td>
              <td className="whitespace-nowrap px-2 py-1 font-mono text-muted"
                  title={`${r.called_at ?? ""}${r.engine_version ? ` - engine ${r.engine_version}` : ""}`}>
                {cityZones[r.city_key]
                  ? `${fmtDateTime(r.called_at, cityZones[r.city_key]!)} ${r.called_at ? tzLabel(cityZones[r.city_key]!, new Date(r.called_at)) : ""}`
                  : utcClock(r.called_at)}
              </td>
              <td className="whitespace-nowrap px-2 py-1 font-mono text-muted" title="Actual capture minus the scheduled city-local instant. Legacy rows may lack a server freeze receipt; check City accuracy for verified evidence.">
                {(() => { const delay=captureDelay(r.scheduled_local,r.called_at,cityZones[r.city_key]);
                  return delay == null ? '—' : `${delay.toFixed(1)} min`; })()}
              </td>
              <td className="whitespace-nowrap px-2 py-1 font-mono text-muted" title={displayTz()}>
                {fmtDateTime(r.called_at)}
              </td>
              <td className="px-2 py-1">{r.predicted_band ?? "—"}</td>
              <td className="px-2 py-1 font-mono">{r.predicted_pct === null ? "—" : `${r.predicted_pct}%`}</td>
              <td className={`px-2 py-1 ${r.market_hit === null ? "text-muted" : r.market_hit ? "text-good" : "text-bad"}`}>
                {r.market_band ?? "—"}
              </td>
              <td className="px-2 py-1">{r.actual_band ?? "—"}</td>
              <td className="px-2 py-1 font-mono">{r.observed_max_c === null ? "—" : `${r.observed_max_c}°C`}</td>
              {/* the centre that was priced, in every row (v_prediction_hindsight, audit repair 3) */}
              <td className="px-2 py-1 font-mono text-muted">{r.forecast_max_c === null ? "not recorded" : `${r.forecast_max_c}°C`}</td>
              <td className={`px-2 py-1 font-mono ${Math.abs(n(r.forecast_error_c) ?? 0) > 2 ? "text-warn" : "text-muted"}`}>
                {r.forecast_error_c === null ? "—" : `${n(r.forecast_error_c)! > 0 ? "+" : ""}${r.forecast_error_c}`}
              </td>
              <td className={`px-2 py-1 ${r.hit === null ? "text-muted" : r.hit ? "text-good" : "text-bad"}`}>{verdict(r.hit)}</td>
              <td className="px-2 py-1 text-muted" title={r.outcome_source === "venue"
                ? "The venue confirmed which contract paid."
                : "Banked from the weather outcome after the day ended."}>
                {r.outcome_source ?? "—"}
              </td>
              {(['YES','NO'] as const).map(side=><td key={side} className="px-2 py-1 align-top">
                <OriginalSideCell side={side} loading={sideRows.loading} error={sideRows.error}
                  call={sideRows.calls.get(sideIdentity(r.city_key,r.for_date,r.called_when,r.called_at,r.predicted_band,r.engine_version).row_key)}/>
              </td>)}
            </tr>)}
          </tbody>
        </table>
      </div>
      {rows.length >= 300 && <p className="text-xs text-muted">
        Showing the 300 most recent calls at this moment; the figures above use all of them.
      </p>}
    </DataState>
    <OriginalSideHistory cities={cities} checkpoint={moment}/>
  </section>;
}

const ivl = (x: [number, number] | null) => (x ? `${pct(x[0])}–${pct(x[1])}` : "—");
const pp = (x: number | null) => (x === null ? "—" : `${x > 0 ? "+" : ""}${(x * 100).toFixed(1)} pp`);

/**
 * THE SEASONAL FOCUS 10 AGAINST EVERY ACTIVE CITY (wave F, F.5). The rows
 * docs/FOCUS_PREREG.md says count: settled calls on target dates from the
 * set's evaluation start, at the chosen moment, where both groups have a call
 * for the same date, moment and predictor version. A running view; the formal
 * reading is on 1 Dec over the whole window.
 */
function FocusVersus({ v, focus }: { v: ReturnType<typeof compareFocus>; focus: FocusSet }) {
  const cell = (g: typeof v.focus) => <>
    <td className="px-2 py-1 font-mono">{g.n ? `${g.hits}/${g.n}` : "—"}</td>
    <td className="px-2 py-1 font-mono">{g.rate === null ? "—" : pct(g.rate)}</td>
    <td className="px-2 py-1 font-mono text-muted">{ivl(g.interval)}</td>
    <td className="px-2 py-1 font-mono">{g.probOnWinner === null ? "—" : pct(g.probOnWinner)}</td>
    <td className="px-2 py-1 font-mono">{g.marketRate === null ? "—" : `${pct(g.marketRate)} (${g.marketN})`}</td>
  </>;
  return <div className="space-y-1 rounded border border-border bg-panel p-3 text-xs">
    <div className="font-semibold">{focus.label} against the cities active when it was recorded · {MOMENT[v.moment] ?? v.moment} · target dates {v.from} to {v.to}</div>
    {v.focus.n === 0
      ? <p className="text-muted">
          No settled call on a target date from {v.from} yet. The set was recorded on{" "}
          {focus.recorded_at.slice(0, 10)}, before any of these outcomes; the first one is graded after
          {" "}{v.from} ends and the venue confirms the winner.
        </p>
      : <>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="text-muted"><tr>
              {["Group", "Hits", "Hit rate", "95% (Wilson)", "Mean prob. on winner", "Market top-1, same rows"]
                .map((h) => <th key={h} className="px-2 py-1 text-left font-normal">{h}</th>)}
            </tr></thead>
            <tbody>
              <tr className="border-t border-border"><td className="px-2 py-1">{focus.label}</td>{cell(v.focus)}</tr>
              <tr className="border-t border-border"><td className="px-2 py-1">Every city in the universe</td>{cell(v.universe)}</tr>
              <tr className="border-t border-border"><td className="px-2 py-1">The other cities</td>{cell(v.rest)}</tr>
            </tbody>
          </table>
        </div>
        <p className="text-muted">
          Focus minus the universe, per date then averaged: <b className="text-text">{pp(v.vsUniverse.mean)}</b>{" "}
          (90% {v.vsUniverse.interval ? `${pp(v.vsUniverse.interval[0])} to ${pp(v.vsUniverse.interval[1])}` : "needs two dates"});
          minus the others: <b className="text-text">{pp(v.vsRest.mean)}</b>{" "}
          (90% {v.vsRest.interval ? `${pp(v.vsRest.interval[0])} to ${pp(v.vsRest.interval[1])}` : "needs two dates"}).
          {" "}{v.dates} target {v.dates === 1 ? "date" : "dates"}; a call counts only where both groups have one for
          the same date, moment and engine version ({v.versions} {v.versions === 1 ? "version" : "versions"}).
        </p>
        <Explain><p className="text-muted">
          Running view, provisional. The reading that decides it is on 1 Dec over the whole window: focusing
          is said to help only if the 90% interval of focus minus the others is above zero then
          (docs/FOCUS_PREREG.md). A higher hit rate in easier cities is not a better predictor.
        </p></Explain>
      </>}
  </div>;
}

