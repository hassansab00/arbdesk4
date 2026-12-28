"use client";
import {useEffect,useState} from 'react';
import {operatorFetch} from '../lib/operator';
import {useQuery} from '../lib/useQuery';
import {fmtUsd,fmtPct,pnlColor} from '../lib/format';
import {PrivateSideAccess} from './OriginalSideResults';
import type {AcnView,AcnDay,AcnPickDay} from '../lib/allCityNo';
import Explain from './Explain';
import PickHeading,{useHeadings,type Headings} from './PickHeading';
import type {HeadingPick} from '../lib/pickHeading';

const beirut=(v:string|null)=>v?new Date(v).toLocaleString('en-GB',{timeZone:'Asia/Beirut',dateStyle:'medium',timeStyle:'short'})+' Beirut':'—';
const STATE_TONE:Record<string,string>={open:'text-accent',won:'text-good',lost:'text-bad'};
const city=(c:string|null)=>c?c.replace(/_/g,' '):'—';
// the city's own clock, from the stored freeze's offset, with its zone named
const local=(v:string|null,zone:string|null)=>v?`${v.replace('T',' ').slice(0,16)} ${zone??''}`.trim():'—';

const asPick=(name:string|null,date:string,bucket:string|null):HeadingPick|null=>name&&bucket?{city:name,date,side:'NO',bucket}:null;

function Picks({d,live}:{d:AcnPickDay;live:Headings}){
 return <article className="rounded-lg border border-border bg-panel2 p-3 text-xs" aria-label={`All-City NO picks ${d.date}`}>
  <h4 className="text-sm font-semibold">Picks for {d.date}{d.decided&&d.picks.length?' · main position booked':''}</h4>
  {!d.picks.length&&<p className="mt-2 text-muted">No city has qualified yet.</p>}
  <ul className="mt-2 space-y-2">{d.picks.map(p=><li key={p.rank} className={p.rank===1?'rounded border border-accent p-2':'rounded border border-border p-2'}>
   <div className="flex flex-wrap items-baseline justify-between gap-2"><span><strong className={p.rank===1?'text-accent':'text-muted'}>{p.label}</strong> · {city(p.city)} · <span className="text-bad">NO</span> {p.bucket??'—'}</span><span className={`font-medium uppercase ${STATE_TONE[p.state]}`}>{p.state}</span></div>
   <PickHeading pick={asPick(p.city,d.date,p.bucket)} open={p.state==='open'} live={live}/>
   <p className="mt-1 text-muted">Saved NO ask {p.startAsk===null?'—':(p.startAsk*100).toFixed(1)+'¢'} (historical, not live) · {p.shares} shares · {fmtUsd(p.allIn)} all-in · edge {p.edge===null?'—':(p.edge*100).toFixed(2)+'¢'} · qualified {beirut(p.qualifiedAt)} · recorded {beirut(p.recordedAt)}{p.inTime?'':<span className="text-warn"> (after the city&apos;s day began: retrospective)</span>}{p.pnl===null?'':<> · <span className={pnlColor(p.pnl)}>{fmtUsd(p.pnl,{signed:true})}</span></>}</p>
  </li>)}</ul>
 </article>;
}

function Day({d}:{d:AcnDay}){
 return <article className="rounded-lg border border-border bg-panel2 p-3 text-xs" aria-label={`All-City NO ${d.date}`}>
  <header className="flex flex-wrap items-baseline justify-between gap-2">
   <h4 className="text-sm font-semibold">Target {d.date} · {d.entered?<>{city(d.city)} · <span className="text-bad">NO</span> {d.bucket??'—'}</>:'no entry'}</h4>
   {d.entered&&<span className={`font-medium uppercase ${STATE_TONE[d.state??'open']}`}>{d.state}</span>}
  </header>
  {d.entered&&<p className={`mt-1 ${d.bookedInTime?'text-good':'text-warn'}`}>{d.bookedInTime?'Booked before the city’s day began':'Retrospective simulation: booked after the city’s day began'} · quote {beirut(d.enteredAt)} · booked {beirut(d.decidedAt)}{!d.bookedInTime&&d.pickInTime?` · the pick itself was recorded in time, ${beirut(d.pickRecordedAt)}`:''}</p>}
  {d.entered&&<dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
   <dt className="text-muted">Freeze, city time</dt><dd>{local(d.localFreeze,d.cityZone)}</dd>
   <dt className="text-muted">Saved NO ask</dt><dd>{d.startAsk===null?'—':(d.startAsk*100).toFixed(1)+'¢'} <span className="text-muted">(historical, not live)</span></dd>
   <dt className="text-muted">Shares</dt><dd>{d.shares}</dd>
   <dt className="text-muted">All-in, fees included</dt><dd>{fmtUsd(d.allIn)} <span className="text-muted">({d.allIn?.toFixed(5)})</span></dd>
   <dt className="text-muted">Cost a share</dt><dd>{d.costPerShare===null?'—':(d.costPerShare*100).toFixed(2)+'¢'}</dd>
   <dt className="text-muted">p(NO), fixed prior</dt><dd>{fmtPct(d.pNo,2)}</dd>
   <dt className="text-muted">Edge</dt><dd>{d.edge===null?'—':(d.edge*100).toFixed(2)+'¢'}</dd>
   <dt className="text-muted">If NO wins</dt><dd className="text-good">{fmtUsd(d.profitIfWin,{signed:true})}</dd>
   <dt className="text-muted">If NO loses</dt><dd className="text-bad">{fmtUsd(d.allIn===null?null:-d.allIn,{signed:true})}</dd>
   <dt className="text-muted">Settled P&amp;L</dt><dd className={pnlColor(d.pnl)}>{d.pnl===null?'awaiting verified payout':fmtUsd(d.pnl,{signed:true})}</dd>
  </dl>}
  <p className="mt-2 text-muted">{d.reason}</p>
  {d.rejects.length>0&&<p className="mt-1 text-muted">Not taken: {d.rejects.map(([r,c])=>`${c} ${r}`).join(' · ')}</p>}
  <p className="mt-1 text-muted">{d.calls??'—'} first calls · {d.passing??'—'} passing{d.evidenceComplete?'':d.bookedAsQualified?` · booked as it qualified; ${d.missingCities.length} cities had not locked yet`:` · evidence incomplete: no call for ${d.missingCities.length} cit${d.missingCities.length===1?'y':'ies'}${d.missingCities.length?` (${d.missingCities.map(city).join(', ')})`:''}`} · decided {beirut(d.decidedAt)}{d.enteredAt?` · quote pair complete ${beirut(d.enteredAt)}`:''}{d.verifiedAt?` · payout verified ${beirut(d.verifiedAt)}`:''}</p>
  <p className="mt-1 text-muted">{d.card?`08:00 Beirut card written ${beirut(d.card.writtenAt)} · sha256 ${d.card.sha256.slice(0,12)}… · in the app only, sent nowhere`:'No 08:00 Beirut card for this date.'}</p>
 </article>;
}

export default function AllCityNoPanel(){
 const [session,setSession]=useState(0);
 useEffect(()=>{const refresh=()=>setSession(n=>n+1);window.addEventListener('ad4-private-evidence',refresh);return()=>window.removeEventListener('ad4-private-evidence',refresh);},[]);
 const q=useQuery<AcnView>(async()=>{
  const response=await operatorFetch('/api/all-city-no');const data=await response.json();
  return response.ok?{data,error:null}:{data:null,error:{message:data.error||'All-City NO read failed.'}};
 },[session],300000);
 const data=q.data;
 const live=useHeadings((data?.pickDays??[]).slice(0,6).flatMap(d=>d.picks.filter(p=>p.state==='open').map(p=>asPick(p.city,d.date,p.bucket)))
  .filter((p):p is HeadingPick=>p!==null));
 return <section className="space-y-3 rounded-lg border border-border bg-panel p-4 text-xs" aria-label="All-City NO price filter">
  <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-sm font-semibold">All-City NO price filter · paper</h2><button className="text-accent" onClick={q.refresh}>Refresh</button></div>
  <Explain><p className="text-muted">A separate paper strategy, not part of FreezeLedger&apos;s ledgers. For each target date: every city&apos;s first d1_eve call, both direct quotes within 120 s of its freeze, NO bought across at most the three cheapest asks at $4.97-$5.00 all-in, and an entry only at 6¢ or more over a fixed 47-city prior. The first city to qualify by quote time is taken, not the biggest edge. $30 bankroll, one main entry a day. Up to two more cities are marked secondary and tertiary; they are tracked apart and draw on no cash. To 26 Dec they pass the same checks. From 27 Dec they are the next cities whose NO is at least 75% likely from today&apos;s market price and costs 90¢ or less: far likelier to win in the replay, but with small wins, large losses and no proven profit. Picks and the main position are recorded in the hour a city qualifies. A position booked after the city&apos;s own trade date began is marked a retrospective simulation and counted apart. Prices are <strong>historical checkpoint quotes, not live</strong>. No order is placed.</p></Explain>
  {q.error?<PrivateSideAccess error={q.error} purpose="archive"/>:q.loading&&!data?<p className="text-muted">Loading All-City NO…</p>:data&&<>
   <p>Available <strong>{fmtUsd(data.balance.available)}</strong> of {fmtUsd(data.balance.start)} · settled <span className={pnlColor(data.balance.realized)}>{fmtUsd(data.balance.realized,{signed:true})}</span> · open at cost {fmtUsd(data.balance.openCost)} · {data.balance.entries} entries · {data.balance.won} won · {data.balance.lost} lost · {data.balance.open} open</p>
   <p>Booked before the day: <strong>{data.record.inTime.won} won · {data.record.inTime.lost} lost · {data.record.inTime.open} open</strong> · <span className="text-warn">retrospective simulation: {data.record.retrospective.won} won · {data.record.retrospective.lost} lost · {data.record.retrospective.open} open</span> · main picks recorded before the day: {data.record.mainPicksInTime.won} won · {data.record.mainPicksInTime.lost} lost · {data.record.mainPicksInTime.open} open</p>
   <p>Secondary and tertiary, city-record rule (to 26 Dec): {data.extras.picks} picks · {data.extras.won} won · {data.extras.lost} lost · {data.extras.open} open · settled <span className={pnlColor(data.extras.realized)}>{fmtUsd(data.extras.realized,{signed:true})}</span></p>
   <p>Secondary and tertiary, market-price rule (from 27 Dec): {data.extrasBar.picks} picks · {data.extrasBar.won} won · {data.extrasBar.lost} lost · {data.extrasBar.open} open · settled <span className={pnlColor(data.extrasBar.realized)}>{fmtUsd(data.extrasBar.realized,{signed:true})}</span></p>
   <div className="grid gap-2 md:grid-cols-2">{data.pickDays.slice(0,6).map(d=><Picks key={d.date} d={d} live={live}/>)}</div>
   <h3 className="text-sm font-semibold">Main ledger, by target date</h3>
   {data.truncated&&<p role="status" className="text-warn">Only the newest {data.days.length} target dates are shown; the balance above counts every one.</p>}
   {data.days.length?<div className="grid gap-2 md:grid-cols-2">{data.days.map(d=><Day key={d.date} d={d}/>)}</div>
    :<p className="text-muted">No All-City NO decision recorded yet. The first is written by the hourly run in which a city qualifies.</p>}
  </>}
 </section>;
}
