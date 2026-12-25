// All-City NO price filter (ALL_CITY_NO_PRICE_FILTER_PAPER, docs/ALL_CITY_NO.md): the page's projection of the
// paper ledger. Pure, so the route test can check it. Every figure is a stored figure from the decision or its
// settlement; the prices are the historical checkpoint quotes captured at each city's d1_eve freeze, not live.
// Nothing here places an order.
export const ACN_STRATEGY = 'ALL_CITY_NO_PRICE_FILTER_PAPER';
export const ACN_BANKROLL = 30;
type Num = number | string | null | undefined;

export interface AcnRow {
  decision_id: string; target_date: string; status: 'entered' | 'no_entry'; reason: string; evidence_complete: boolean;
  city_key: string | null; bucket: string | null; shares: Num; all_in: Num; p_no: Num; edge: Num; entered_at: string | null;
  cash_before: Num; decided_at: string; state: 'open' | 'won' | 'lost' | null; payout: Num; pnl: Num;
  verified_at: string | null; detail?: Record<string, unknown> | null; city_zone?: string | null;
}
export interface AcnDay {
  date: string; entered: boolean; reason: string; evidenceComplete: boolean; decidedAt: string;
  city: string | null; bucket: string | null; shares: number | null; allIn: number | null; pNo: number | null;
  edge: number | null; costPerShare: number | null; enteredAt: string | null; state: 'open' | 'won' | 'lost' | null;
  payout: number | null; pnl: number | null; profitIfWin: number | null; verifiedAt: string | null;
  calls: number | null; passing: number | null; missingCities: string[];
  // from the stored decision's detail: the selected city's own freeze (local, with its zone), station and saved NO ask
  localFreeze: string | null; cityZone: string | null; station: string | null; startAsk: number | null;
  // whether the position was written before the target day began in the city's own zone; if not, it is a
  // retrospective simulation. The main pick is its own record, with its own time.
  bookedInTime: boolean; pickRecordedAt: string | null; pickInTime: boolean;
  // booked in the hour it qualified, before the other cities locked
  bookedAsQualified: boolean;
  // why the other first calls did not qualify, most common first
  rejects: Array<[string, number]>;
  // the 08:00 Beirut card for this date, when written (in the app only)
  card: { writtenAt: string; sha256: string } | null;
}
export interface AcnCard { report_date: string; written_at: string; payload_sha256: string }
export interface AcnPickRow {
  target_date: string; rank: number; city_key: string; bucket: string | null; shares: Num; all_in: Num; p_no: Num;
  edge: Num; quote_pair_at: string; recorded_at: string; detail?: Record<string, unknown> | null;
  state: 'open' | 'won' | 'lost'; pnl: Num;
}
export interface AcnPick {
  rank: number; label: 'Main' | 'Secondary' | 'Tertiary'; city: string; bucket: string | null; shares: number | null;
  allIn: number | null; pNo: number | null; edge: number | null; startAsk: number | null; qualifiedAt: string;
  recordedAt: string; inTime: boolean; state: 'open' | 'won' | 'lost'; pnl: number | null;
}
export interface AcnPickDay { date: string; picks: AcnPick[]; decided: boolean }
// secondary and tertiary results, kept apart from the $30 balance (they draw on no cash)
export interface AcnExtras { picks: number; won: number; lost: number; open: number; realized: number }
export interface AcnTally { entries: number; won: number; lost: number; open: number; realized: number }
export interface AcnView {
  // positions booked before the city's day, positions booked after it began, and main picks recorded before it
  record: { inTime: AcnTally; retrospective: AcnTally; mainPicksInTime: AcnTally };
  // extras: the secondary and tertiary picks to 26 Dec; extrasBar: those from 27 Dec, chosen by scripts/market_bar.py
  pickDays: AcnPickDay[]; extras: AcnExtras; extrasBar: AcnExtras;
  strategy: string; days: AcnDay[]; capturedAt: string; truncated?: boolean;
  balance: { start: number; available: number; openCost: number; realized: number; entries: number; won: number; lost: number; open: number };
}

const n = (v: Num): number | null => {
  if (v === null || v === undefined || v === '') return null;
  const x = typeof v === 'number' ? v : Number(v);
  return Number.isFinite(x) ? x : null;
};
const round5 = (v: number) => Math.round(v * 1e5) / 1e5;

// Whether `at` falls before `target` begins in `zone`. Without a zone it is not shown to be, so false.
export function beforeDay(at: string | null, zone: string | null, target: string): boolean {
  if (!at || !zone) return false;
  try { return new Intl.DateTimeFormat('en-CA', { timeZone: zone }).format(new Date(at)) < target; } catch { return false; }
}
const tally = (xs: Array<{ state: string | null; pnl: number | null }>): AcnTally => ({
  entries: xs.length, won: xs.filter(x => x.state === 'won').length, lost: xs.filter(x => x.state === 'lost').length,
  open: xs.filter(x => x.state === 'open').length, realized: round5(xs.reduce((s, x) => s + (x.pnl ?? 0), 0)),
});

const str = (v: unknown): string | null => (typeof v === 'string' && v ? v : null);

export function day(r: AcnRow, cards?: Map<string, AcnCard>): AcnDay {
  const shares = n(r.shares), allIn = n(r.all_in), d = r.detail ?? {};
  const missing = Array.isArray(d.missing_cities) ? (d.missing_cities as unknown[]).map(String) : [];
  const entry = (d.entry && typeof d.entry === 'object' ? d.entry : {}) as Record<string, unknown>;
  const breakdown = (d.reject_breakdown && typeof d.reject_breakdown === 'object' ? d.reject_breakdown : {}) as Record<string, unknown>;
  const rejects = Object.entries(breakdown).map(([k, v]) => [k, n(v as Num) ?? 0] as [string, number])
    .filter(([, c]) => c > 0).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const c = cards?.get(r.target_date);
  const zone = str(entry.zone) ?? str(r.city_zone);
  return {
    date: r.target_date, entered: r.status === 'entered', reason: r.reason, evidenceComplete: r.evidence_complete,
    decidedAt: r.decided_at, city: r.city_key, bucket: r.bucket, shares, allIn, pNo: n(r.p_no), edge: n(r.edge),
    costPerShare: shares && allIn !== null ? allIn / shares : null, enteredAt: r.entered_at, state: r.state,
    payout: n(r.payout), pnl: n(r.pnl), profitIfWin: shares !== null && allIn !== null ? round5(shares - allIn) : null,
    verifiedAt: r.verified_at, calls: n(d.calls as Num), passing: n(d.passing as Num), missingCities: missing,
    localFreeze: str(entry.local_freeze), cityZone: zone, station: str(entry.station),
    startAsk: n(entry.start_ask as Num), rejects,
    bookedInTime: r.status === 'entered' && beforeDay(r.decided_at, zone, r.target_date), pickRecordedAt: null, pickInTime: false,
    bookedAsQualified: d.booked === 'as_qualified',
    card: c ? { writtenAt: c.written_at, sha256: c.payload_sha256 } : null,
  };
}

const LABELS = ['Main', 'Secondary', 'Tertiary'] as const;
const nextDate = (date: string) => new Date(Date.parse(date + 'T00:00:00Z') + 86400000).toISOString().slice(0, 10);
const beirutDate = (at: string) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Beirut' }).format(new Date(at));

const FIRST_BAR_TARGET = '2026-12-27';
// The picks by target date, newest first. Tomorrow (Beirut) is always listed, with no picks until a city qualifies.
export function projectPicks(rows: AcnPickRow[], decidedDates: Set<string>, capturedAt: string): { pickDays: AcnPickDay[]; extras: AcnExtras; extrasBar: AcnExtras } {
  const by = new Map<string, AcnPick[]>([[nextDate(beirutDate(capturedAt)), []]]);
  for (const r of rows) {
    const list = by.get(r.target_date) ?? [];
    list.push({
      rank: r.rank, label: LABELS[r.rank - 1], city: r.city_key, bucket: r.bucket, shares: n(r.shares),
      allIn: n(r.all_in), pNo: n(r.p_no), edge: n(r.edge), startAsk: n((r.detail ?? {}).start_ask as Num),
      qualifiedAt: r.quote_pair_at, recordedAt: r.recorded_at,
      inTime: beforeDay(r.recorded_at, str((r.detail ?? {}).zone), r.target_date), state: r.state, pnl: n(r.pnl),
    });
    by.set(r.target_date, list);
  }
  const pickDays = [...by].map(([date, picks]) => ({ date, picks: picks.sort((a, b) => a.rank - b.rank), decided: decidedDates.has(date) }))
    .sort((a, b) => b.date.localeCompare(a.date));
  const total = (extra: AcnPick[]): AcnExtras => ({
    picks: extra.length, won: extra.filter(p => p.state === 'won').length, lost: extra.filter(p => p.state === 'lost').length,
    open: extra.filter(p => p.state === 'open').length, realized: round5(extra.reduce((t, p) => t + (p.pnl ?? 0), 0)),
  });
  const extras = (bar: boolean) => total(pickDays.filter(d => (d.date >= FIRST_BAR_TARGET) === bar).flatMap(d => d.picks).filter(p => p.rank > 1));
  return { pickDays, extras: extras(false), extrasBar: extras(true) };
}

// `ledger`: every decision ever made (narrow columns), for the balance; `rows`: the cards shown, which may be
// capped. Without a ledger the shown rows are taken to be the whole ledger.
export function projectAllCityNo(rows: AcnRow[], capturedAt: string, ledger?: AcnRow[], cards?: AcnCard[], picks?: AcnPickRow[]): AcnView {
  const byDate = new Map((cards ?? []).filter(c => c && typeof c.report_date === 'string' && typeof c.written_at === 'string')
    .map(c => [c.report_date, c] as [string, AcnCard]));
  const days = rows.map(r => day(r, byDate)).sort((a, b) => b.date.localeCompare(a.date));
  const entries = (ledger ?? rows).map(r => day(r)).filter(x => x.entered);
  const openCost = entries.filter(x => x.state === 'open').reduce((s, x) => s + (x.allIn ?? 0), 0);
  const settled = entries.filter(x => x.state === 'won' || x.state === 'lost');
  const realized = settled.reduce((s, x) => s + (x.pnl ?? 0), 0);
  const picked = projectPicks(picks ?? [], new Set((ledger ?? rows).map(r => r.target_date)), capturedAt);
  const mains = new Map(picked.pickDays.flatMap(d => d.picks.filter(p => p.rank === 1).map(p => [d.date, p] as [string, AcnPick])));
  for (const x of days) {
    const p = mains.get(x.date);
    if (x.entered && p && p.city === x.city) { x.pickRecordedAt = p.recordedAt; x.pickInTime = p.inTime; }
  }
  return {
    strategy: ACN_STRATEGY, days, capturedAt, ...picked,
    record: {
      inTime: tally(entries.filter(x => x.bookedInTime)), retrospective: tally(entries.filter(x => !x.bookedInTime)),
      mainPicksInTime: tally([...mains.values()].filter(p => p.inTime)),
    },
    balance: {
      start: ACN_BANKROLL, available: round5(ACN_BANKROLL + realized - openCost), openCost: round5(openCost),
      realized: round5(realized), entries: entries.length, won: settled.filter(x => x.state === 'won').length,
      lost: settled.filter(x => x.state === 'lost').length, open: entries.filter(x => x.state === 'open').length,
    },
  };
}
