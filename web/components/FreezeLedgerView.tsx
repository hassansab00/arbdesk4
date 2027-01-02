"use client";
import {useEffect,useState,type ReactNode} from 'react';
import {operatorFetch} from '../lib/operator';
import {useQuery} from '../lib/useQuery';
import {fmtUsd,fmtPct,pnlColor} from '../lib/format';
import {PrivateSideAccess} from './OriginalSideResults';
import type {FlView,FlDay,FlCard,FlDecision,FlAccuracy,FlExtra,FlNight,FlReplacements,FlOne,FlOnePick,FlOneRecord} from '../lib/freezeLedger';
import {FREEZE_LEDGER_POLICIES} from '../lib/freezeLedger';
import Explain from './Explain';
import AllCityNoPanel from './AllCityNoPanel';
import PickHeading,{useHeadings,type Headings} from './PickHeading';
import type {HeadingPick} from '../lib/pickHeading';

const beirut=(v:string|null)=>v?new Date(v).toLocaleString('en-GB',{timeZone:'Asia/Beirut',dateStyle:'medium',timeStyle:'short'})+' Beirut':'—';
const num=(v:unknown)=>v===null||v===undefined||v===''?null:Number(v);
const STATUS_TONE:Record<string,string>={Qualified:'text-good',Fallback:'text-accent',Unpriced:'text-muted',Blocked:'text-warn'};
const STATE_TONE:Record<string,string>={open:'text-accent',won:'text-good',lost:'text-bad'};

const asPick=(city:string,date:string,side:'YES'|'NO',bucket:string|null):HeadingPick|null=>bucket?{city,date,side,bucket}:null;

function TradeCard({c,main,date,live}:{c:FlCard;main:boolean;date:string;live:Headings}){
 return <article className="rounded-lg border border-border bg-panel2 p-3 text-xs">
  <header className="flex flex-wrap items-baseline justify-between gap-2">
   <h4 className="text-sm font-semibold">{c.city.replace(/_/g,' ')} · <span className={c.side==='YES'?'text-good':'text-bad'}>{c.side}</span> {c.bucket??'—'}</h4>
   <span className={`font-medium uppercase ${STATE_TONE[c.state]}`}>{c.state}</span>
  </header>
  <PickHeading pick={asPick(c.city,date,c.side,c.bucket)} open={c.state==='open'} live={live}/>
  <p className="mt-1 text-muted">{(main||(c.ledger==='qualified'&&c.slot===2))&&<strong className="mr-1 uppercase text-accent">{main?'Main':'Secondary'} pick ·</strong>}{c.ledger==='qualified'?`Qualified ledger · slot ${c.slot}`:'Fallback ledger'} · {c.station??'station —'} · model {c.model??'—'}</p>
  <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
   <dt className="text-muted">Stake</dt><dd>{fmtUsd(c.stake)}</dd>
   <dt className="text-muted">Shares</dt><dd>{c.shares}</dd>
   <dt className="text-muted">Cost incl. fee</dt><dd>{fmtUsd(c.cost)} <span className="text-muted">(fee {c.fee})</span></dd>
   <dt className="text-muted">Cost a share</dt><dd>{(c.costPerShare*100).toFixed(2)}¢</dd>
   <dt className="text-muted">Conservative p</dt><dd>{fmtPct(c.pConservative)}</dd>
   <dt className="text-muted">Edge after fees + 1¢</dt><dd>{(c.edge*100).toFixed(2)}¢</dd>
   <dt className="text-muted">If it wins</dt><dd className="text-good">{fmtUsd(c.profitIfWin,{signed:true})}</dd>
   <dt className="text-muted">If it loses</dt><dd className="text-bad">{fmtUsd(c.lossIfLose,{signed:true})}</dd>
   <dt className="text-muted">Conservative expectation</dt><dd className={pnlColor(c.conservativeExpectation)}>{fmtUsd(c.conservativeExpectation,{signed:true})}</dd>
   <dt className="text-muted">Settled P&amp;L</dt><dd className={pnlColor(c.pnl)}>{c.pnl===null?'awaiting venue payout':fmtUsd(c.pnl,{signed:true})}</dd>
  </dl>
  <p className="mt-2 text-muted">{c.reason}</p>
  <p className="mt-1 text-muted">Frozen {beirut(c.freezeAt)} · entered {beirut(c.enteredAt)}{c.settledAt?` · settled ${beirut(c.settledAt)}`:''} · calibration {c.calibration}</p>
 </article>;
}

function ExtraCard({x,date,live}:{x:FlExtra;date:string;live:Headings}){
 return <article className="rounded-lg border border-dashed border-border p-3 text-xs">
  <header className="flex flex-wrap items-baseline justify-between gap-2">
   <h4 className="text-sm font-semibold">{x.city.replace(/_/g,' ')} · <span className={x.side==='YES'?'text-good':'text-bad'}>{x.side}</span> {x.bucket??'—'}</h4>
   <span className={`font-medium uppercase ${STATE_TONE[x.state]}`}>{x.state}</span>
  </header>
  <PickHeading pick={asPick(x.city,date,x.side,x.bucket)} open={x.state==='open'} live={live}/>
  <p className="mt-1 text-muted"><strong className="uppercase">{x.rank} pick</strong> · no ledger cash · {x.station??'station —'}</p>
  <p className="mt-1">{x.chance!==null&&<>{fmtPct(x.chance)} likely from today&apos;s market price · </>}Edge {(x.edge*100).toFixed(2)}¢ · {x.shares} shares for {fmtUsd(x.cost)} · <span className="text-good">{fmtUsd(x.profitIfWin,{signed:true})}</span> if it wins / <span className="text-bad">{fmtUsd(x.lossIfLose,{signed:true})}</span> if it loses</p>
  <p className="mt-1 text-muted">Qualified {beirut(x.qualifiedAt)}, at the quotes saved then</p>
 </article>;
}

function NightPicks({night,live}:{night:FlNight|null|undefined;live:Headings}){
 return <section className="space-y-2 rounded-lg border border-accent bg-panel p-4 text-xs" aria-label="FreezeLedger night pick">
  <h3 className="text-sm font-semibold">Night pick · one YES a night, about 10:36pm Beirut</h3>
  <Explain><p className="text-muted">A second paper version beside the daily pick below. It waits until most cities have locked, keeps the ones where our bucket is also the market&apos;s favourite and YES costs 75¢ or less, and takes the one the market rates most likely. $5 at most, on neither ledger&apos;s cash. Prices are the ones saved at the pick, not live. US cities usually lock too late to be included. From trade date 1 Jan it only takes a city no other pick has for that date. In a replay of 33 nights that won 27, at 69¢ on average; that is too few nights to show it makes money.</p></Explain>
  {!night?<p role="alert" className="text-warn">The night picks could not be read.</p>:!night.picks.length?<p className="text-muted">No night pick recorded in these dates yet.</p>:<>
   <p>{night.won} won · {night.lost} lost · {night.open} open · settled <span className={pnlColor(night.realized)}>{fmtUsd(night.realized,{signed:true})}</span></p>
   <ByDate rows={night.picks} open={3}>{rows=><div className="grid gap-2 md:grid-cols-2">{rows.map(p=><article key={p.id} className="rounded-lg border border-border bg-panel2 p-3">
    <header className="flex flex-wrap items-baseline justify-between gap-2"><h4 className="text-sm font-semibold">{p.city.replace(/_/g,' ')} · <span className="text-good">YES</span> {p.bucket??'—'}</h4><span className={`font-medium uppercase ${STATE_TONE[p.state]}`}>{p.state}</span></header>
    <PickHeading pick={asPick(p.city,p.date,'YES',p.bucket)} open={p.state==='open'} live={live}/>
    <p className="mt-1 text-muted">For {p.date} · {p.station??'station —'} · picked {beirut(p.pickedAt)}</p>
    <p className="mt-1">YES at {(p.ask*100).toFixed(1)}¢ · market chance {fmtPct(p.marketProb)} · {p.shares} shares for {fmtUsd(p.cost)}</p>
    <p className="mt-1"><span className="text-good">{fmtUsd(p.profitIfWin,{signed:true})}</span> if it wins / <span className="text-bad">{fmtUsd(-p.cost,{signed:true})}</span> if it loses{p.pnl===null?'':<> · settled <span className={pnlColor(p.pnl)}>{fmtUsd(p.pnl,{signed:true})}</span></>}</p>
    {p.compared!==null&&<p className="mt-1 text-muted">Best of {p.candidates} that fit, from {p.compared} cities locked by then</p>}
   </article>)}</div>}</ByDate></>}
 </section>;
}

function Replacements({view,live}:{view:FlReplacements|null|undefined;live:Headings}){
 return <section className="space-y-2 rounded-lg border border-border bg-panel p-4 text-xs" aria-label="Replacement picks">
  <h3 className="text-sm font-semibold">Replacement picks · when one falls under 20%</h3>
  <Explain><p className="text-muted">Every hour, each open pick from FreezeLedger, the night pick and All-City NO is checked against the live market. If its chance is under 20%, the likeliest other city of the same trade date is added here, if it is at least 75% likely at 90¢ or less and its buy and sell prices are within 10¢. The losing pick stays on the record and still counts as a loss; this is a new paper pick with its own $5 at most. If a losing pick has none here, no city was good enough yet. On past days, picks like these won about 79% of the time at about 79¢, which is roughly break-even, not a proven profit.</p></Explain>
  {!view?<p role="alert" className="text-warn">The replacement picks could not be read.</p>:!view.picks.length?<p className="text-muted">None yet. They start with trade date 29 Dec.</p>:<>
   <p>{view.won} won · {view.lost} lost · {view.open} open · settled <span className={pnlColor(view.realized)}>{fmtUsd(view.realized,{signed:true})}</span></p>
   <ByDate rows={view.picks} open={2}>{rows=><div className="grid gap-2 md:grid-cols-2">{rows.map(p=><article key={p.id} className="rounded-lg border border-border bg-panel2 p-3">
    <header className="flex flex-wrap items-baseline justify-between gap-2"><h4 className="text-sm font-semibold">{p.city.replace(/_/g,' ')} · <span className={p.side==='YES'?'text-good':'text-bad'}>{p.side}</span> {p.bucket??'—'}</h4><span className={`font-medium uppercase ${STATE_TONE[p.state]}`}>{p.state}</span></header>
    <PickHeading pick={asPick(p.city,p.date,p.side,p.bucket)} open={p.state==='open'} live={live}/>
    <p className="mt-1"><strong>Replacement for {p.lost.city.replace(/_/g,' ')} {p.lost.side} {p.lost.bucket??''}</strong> <span className="text-muted">({p.lost.strategies.join(', ')}), which had fallen to {fmtPct(p.lost.chance)}</span></p>
    <p className="mt-1 text-muted">For {p.date} · {p.station??'station —'} · picked {beirut(p.pickedAt)}</p>
    <p className="mt-1">{p.side} at {(p.ask*100).toFixed(1)}¢ · {fmtPct(p.chance)} likely from the market price then · {p.shares} shares for {fmtUsd(p.cost)}</p>
    <p className="mt-1"><span className="text-good">{fmtUsd(p.profitIfWin,{signed:true})}</span> if it wins / <span className="text-bad">{fmtUsd(-p.cost,{signed:true})}</span> if it loses{p.pnl===null?'':<> · settled <span className={pnlColor(p.pnl)}>{fmtUsd(p.pnl,{signed:true})}</span></>}</p>
   </article>)}</div>}</ByDate></>}
 </section>;
}

// The newest dates stay open; older ones fold away, so a tab stays short.
function ByDate<T extends {date:string}>({rows,open,children}:{rows:T[];open:number;children:(rows:T[])=>ReactNode}){
 const dates=[...new Set(rows.map(r=>r.date))].slice(0,open);
 const recent=rows.filter(r=>dates.includes(r.date)),older=rows.filter(r=>!dates.includes(r.date));
 return <>{children(recent)}{older.length>0&&<details><summary className="cursor-pointer text-xs">Earlier dates ({older.length})</summary><div className="mt-2 space-y-2">{children(older)}</div></details>}</>;
}

function SmartCard({p,live}:{p:FlOnePick;live:Headings}){
 return <article className={`rounded-lg border p-3 ${p.tier==='strong'?'border-accent bg-panel2':'border-dashed border-border'}`}>
  <header className="flex flex-wrap items-baseline justify-between gap-2"><h4 className="text-sm font-semibold">{p.city.replace(/_/g,' ')} · <span className={p.side==='YES'?'text-good':'text-bad'}>{p.side}</span> {p.bucket??'—'}</h4><span className={`font-medium uppercase ${STATE_TONE[p.state]}`}>{p.state}</span></header>
  <PickHeading pick={asPick(p.city,p.date,p.side,p.bucket)} open={p.state==='open'} live={live}/>
  <p className="mt-1"><strong className={`uppercase ${p.tier==='strong'?'text-accent':'text-muted'}`}>{p.tier==='strong'?'Strong pick':'Extra'}</strong>{p.double&&<strong className="ml-1 rounded border border-good px-1 uppercase text-good">Double-confirmed</strong>} <span className="text-muted">· {p.station??'station —'} · picked {beirut(p.pickedAt)}</span></p>
  <p className="mt-1"><strong>{fmtPct(p.chance)} likely</strong> at {(p.ask*100).toFixed(1)}¢ <span className="text-muted">(our model {fmtPct(p.model)}, market {fmtPct(p.market)})</span> · {p.shares} shares for {fmtUsd(p.cost)}</p>
  <p className="mt-1"><span className="text-good">{fmtUsd(p.profitIfWin,{signed:true})}</span> if it wins / <span className="text-bad">{fmtUsd(-p.cost,{signed:true})}</span> if it loses{p.pnl===null?'':<> · settled <span className={pnlColor(p.pnl)}>{fmtUsd(p.pnl,{signed:true})}</span></>}</p>
 </article>;
}

function SmartPicks({view,live}:{view:FlOne|null|undefined;live:Headings}){
 const line=(name:string,r:FlOneRecord)=><p><strong>{name}</strong>: {r.won} won · {r.lost} lost · {r.open} open · settled <span className={pnlColor(r.realized)}>{fmtUsd(r.realized,{signed:true})}</span></p>;
 return <section className="space-y-2 rounded-lg border border-border bg-panel p-4 text-xs" aria-label="SmartPicks">
  <h2 className="text-sm font-semibold">SmartPicks · test, up to 10 a day</h2>
  <Explain><p className="text-muted">Every city, every temperature, YES and NO. When a city locks (18:00 its own time, the evening before), our model&apos;s chance and the market&apos;s price are combined into one chance, using what earlier results showed. A <strong>strong pick</strong> beats the live price, fee included, by at least 1¢; an <strong>extra</strong> by at least half a cent. Both cost 50¢ to 90¢. One per city, ten a day at most with five of them extras, and never against a pick already recorded for that city. <strong>Double-confirmed</strong> marks a strong NO on our own top temperature that is also at least 75% likely from the market price alone. It won 22 of 23 in the replay, but it was the best of about 17 rules tried on those days, so expect less. Later night and replacement picks cannot bet against a pick here. Every night it learns from the dates that have settled. Replayed night by night on 25 Oct to 29 Dec, strong picks won 104 of 139 and made 3.6¢ a share after fees (likely range: a 2.4¢ loss to a 9.5¢ profit); extras won 107 of 145 and lost 1.5¢ a share. It runs beside the other picks and replaces none of them.</p></Explain>
  {!view?<p role="alert" className="text-warn">SmartPicks could not be read.</p>:<>
   {line('Double-confirmed',view.double)}{line('Strong',view.strong)}{line('Extras',view.extra)}
   <p className="text-muted">Learned from results up to {view.learnedThrough??'—'}</p>
   {!view.picks.length?<p className="text-muted">None yet. They start with trade date 1 Jan, as each city locks.</p>:
    <ByDate rows={view.picks} open={2}>{rows=>[...new Set(rows.map(p=>p.date))].map(date=><div key={date} className="space-y-2">
     <h3 className="text-sm font-semibold">Trade date {date}</h3>
     <div className="grid gap-2 md:grid-cols-2">{rows.filter(p=>p.date===date).map(p=><SmartCard key={p.id} p={p} live={live}/>)}</div></div>)}</ByDate>}</>}
 </section>;
}

function DecisionRow({d}:{d:FlDecision}){
 return <tr className="border-t border-border align-top">
  <th scope="row" className="px-2 py-1 font-medium">{d.city_key.replace(/_/g,' ')}<div className="text-muted">{d.station??''}</div></th>
  <td className={`px-2 ${STATUS_TONE[d.status]}`}>{d.status}</td>
  <td className="px-2">{d.side?`${d.side} ${d.bucket??''}`:(d.bucket??'—')}</td>
  <td className="px-2">{d.model??'—'}</td>
  <td className="px-2">{num(d.edge_yes)===null?'—':(num(d.edge_yes)!*100).toFixed(1)+'¢'} / {num(d.edge_no)===null?'—':(num(d.edge_no)!*100).toFixed(1)+'¢'}</td>
  <td className="px-2 text-muted">{d.reason}</td>
 </tr>;
}

function Day({day,live}:{day:FlDay;live:Headings}){
 return <section className="space-y-2 rounded-lg border border-border bg-panel p-4" aria-label={`Trade date ${day.date}`}>
  <div className="flex flex-wrap items-baseline justify-between gap-2">
   <h3 className="text-sm font-semibold">Trade date {day.date}</h3>
   <p className="text-xs text-muted">{day.recorded?`${day.counts.Qualified} qualified · ${day.counts.Fallback} fallback · ${day.counts.Unpriced} unpriced · ${day.counts.Blocked} blocked`:'No decision rows recorded for this date.'}</p>
  </div>
  {day.cards.length>0&&<p className="text-xs">Spent {fmtUsd(day.spent)} of $5.00 a ledger · open {day.open} · potential <span className="text-good">{fmtUsd(day.potentialProfit,{signed:true})}</span> / <span className="text-bad">{fmtUsd(day.potentialLoss,{signed:true})}</span> · settled <span className={pnlColor(day.realized)}>{fmtUsd(day.realized,{signed:true})}</span></p>}
  {day.cards.length+day.extras.length>0&&<div className="grid gap-2 md:grid-cols-2">{day.cards.map(c=><TradeCard key={c.entryId} c={c} main={c.entryId===day.mainEntryId} date={day.date} live={live}/>)}{day.extras.map(x=><ExtraCard key={x.city} x={x} date={day.date} live={live}/>)}</div>}
  {day.cards.length===0&&day.recorded&&<p className="text-xs text-muted">No paper entry on this date. Each city's reason is below.</p>}
  {day.decisions.length>0&&<details className="text-xs"><summary className="cursor-pointer">Every city's decision ({day.decisions.length})</summary>
   <div className="overflow-x-auto"><table className="mt-2 w-full min-w-[760px] text-left"><caption className="sr-only">FreezeLedger decisions for {day.date}</caption>
    <thead><tr>{['City','Status','Pick','Model','Edge YES / NO','Reason'].map(h=><th key={h} className="px-2 py-1">{h}</th>)}</tr></thead>
    <tbody>{day.decisions.map(d=><DecisionRow key={d.decision_id} d={d}/>)}</tbody></table></div></details>}
 </section>;
}

function Accuracy({rows}:{rows:FlAccuracy[]}){
 const pick=rows.filter(r=>r.split==='all'||String(r.split).startsWith('model:'));
 if(!pick.length)return <p className="text-xs text-muted">No PolyTherm fitted-weather forecast has been scored against venue settlement yet.</p>;
 return <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-left text-xs"><caption className="sr-only">PolyTherm fitted weather accuracy against settlement</caption>
  <thead><tr>{['Window','Split','Scored','Hit rate','Mean log loss','Uniform log loss','AD4 d1_eve hits on matched days'].map(h=><th key={h} className="px-2 py-1">{h}</th>)}</tr></thead>
  <tbody>{pick.map(r=><tr key={`${r.win}-${r.split}`} className="border-t border-border"><td className="px-2 py-1">{r.win}</td><td className="px-2">{r.split}</td><td className="px-2">{r.n}</td>
   <td className="px-2">{r.n?`${r.hits}/${r.n} (${fmtPct(r.hits/r.n)})`:'—'}</td><td className="px-2">{num(r.mean_log_loss)?.toFixed(3)??'—'}</td><td className="px-2">{num(r.uniform_log_loss)?.toFixed(3)??'—'}</td>
   <td className="px-2">{r.ad4_matched?`AD4 ${r.ad4_hits}/${r.ad4_matched} · PTW ${r.ptw_hits_on_ad4_days}/${r.ad4_matched}`:'—'}</td></tr>)}</tbody></table></div>;
}

const TABS=[['smartpicks','SmartPicks'],['freezeledger','FreezeLedger'],['night','Night pick'],['replacements','Replacements'],['all-city-no','All-City NO'],['accuracy','Accuracy']] as const;
type Tab=typeof TABS[number][0];
const tabOf=(hash:string):Tab|null=>TABS.find(([id])=>'#'+id===hash)?.[0]??null;

export default function FreezeLedgerView(){
 const [tab,setTab]=useState<Tab>('freezeledger');
 useEffect(()=>{const read=()=>{const t=tabOf(window.location.hash);if(t)setTab(t);};read();window.addEventListener('hashchange',read);return()=>window.removeEventListener('hashchange',read);},[]);
 const show=(t:Tab)=>{setTab(t);window.history.replaceState(null,'','#'+t);};
 const [days,setDays]=useState(14),[session,setSession]=useState(0),[policy,setPolicy]=useState<string>(FREEZE_LEDGER_POLICIES[0]);
 useEffect(()=>{const refresh=()=>setSession(n=>n+1);window.addEventListener('ad4-private-evidence',refresh);return()=>window.removeEventListener('ad4-private-evidence',refresh);},[]);
 const q=useQuery<FlView>(async()=>{
  const response=await operatorFetch('/api/freeze-ledger?days='+days+'&policy='+encodeURIComponent(policy));const data=await response.json();
  return response.ok?{data,error:null}:{data:null,error:{message:data.error||'FreezeLedger read failed.'}};
 },[days,session,policy],300000);
 const data=q.data;
 const live=useHeadings([...(data?.days??[]).flatMap(d=>[...d.cards,...d.extras].filter(c=>c.state==='open').map(c=>asPick(c.city,d.date,c.side,c.bucket))),
  ...(data?.night?.picks??[]).filter(p=>p.state==='open').map(p=>asPick(p.city,p.date,'YES',p.bucket)),
  ...(data?.one?.picks??[]).filter(p=>p.state==='open').map(p=>asPick(p.city,p.date,p.side,p.bucket)),
  ...(data?.replacements?.picks??[]).filter(p=>p.state==='open').map(p=>asPick(p.city,p.date,p.side,p.bucket))].filter((p):p is HeadingPick=>p!==null));
 const range=<label className="inline-flex items-center gap-2 text-xs"><span className="whitespace-nowrap">Trade dates shown</span> <select className="input" aria-label="FreezeLedger days shown" value={days} onChange={e=>setDays(Number(e.target.value))}>{[7,14,30,60].map(d=><option key={d} value={d}>{d}</option>)}</select></label>;
 return <div className="space-y-4">
  <nav aria-label="FreezeLedger views" className="flex flex-wrap gap-2">{TABS.map(([id,name])=><button key={id} type="button" aria-current={tab===id?'page':undefined} onClick={()=>show(id)}
   className={`rounded-lg border px-3 py-1.5 text-xs ${tab===id?'border-accent font-semibold text-accent':'border-border text-muted'}`}>{name}</button>)}</nav>
  {tab==='all-city-no'?<AllCityNoPanel/>:<>
  {tab!=='freezeledger'?tab!=='accuracy'&&<div className="flex flex-wrap items-center justify-between gap-2 text-xs">{range}<button className="text-accent" onClick={q.refresh}>Refresh</button></div>:
  <section className="space-y-2 rounded-lg border border-border bg-panel p-4 text-xs">
   <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-sm font-semibold">FreezeLedger · daily paper YES/NO picks at each city's d1_eve</h2><button className="text-accent" onClick={q.refresh}>Refresh</button></div>
   <Explain><p className="text-muted">Paper only: no order is placed and no signing credential exists. Each city is frozen at 18:00 city-local the evening before its trade date. The model (ArbDesk4 d1_eve or PolyTherm fitted weather) is the one with more hits on at least 12 earlier matched settled calls for that city; otherwise ArbDesk4. Both direct books are captured within 120 s and an entry needs at least 6¢ a share over cost with fees and 1¢ slippage. $2.50 a slot, up to $5 for a single entry at the venue minimum, $5 a day, $30 bankroll per ledger counting open entries. The fallback ledger keeps a daily pick when nothing qualifies; it is recorded separately and does not count as the strategy's result. From trade date 24 Dec, up to two more cities that cleared 6¢ and took no ledger slot show as secondary and tertiary picks, using no ledger cash. From trade date 27 Dec the daily pick and those two use today&apos;s market price instead of the city&apos;s record: a side at least 75% likely, at 90¢ or less. In the 23-date replay that daily pick won 20 of 23 against 7 of 23 before; its profit is not proven. From trade date 31 Dec the secondary and tertiary picks need our model and the market to agree on the same temperature, with YES at 65-75¢: on past dates about 73% won. The daily pick used that rule on 31 Dec only and is back on the 27 Dec rule from 1 Jan. From 1 Jan no pick takes the opposite side of another pick in the same city. From trade date 3 Jan the 6¢ rule takes NO only: on past dates its YES picks won 10 of 29 and lost money. A day where nothing clears has no daily pick.</p></Explain>
   {range}
   <label className="ml-4 inline-flex items-center gap-2">Rules <select className="input" aria-label="FreezeLedger policy version" value={policy} onChange={e=>setPolicy(e.target.value)}>
    <option value="freeze-ledger-v2">v2 · priced against calls the market priced alike (from 20 Dec)</option>
    <option value="freeze-ledger-v1">v1 · the city's record at any price (retired 20 Dec)</option></select></label>
  </section>}
  {q.error?<PrivateSideAccess error={q.error} purpose="archive"/>:q.loading&&!data?<p className="text-xs text-muted">Loading FreezeLedger…</p>:data&&<>
   {tab==='smartpicks'&&<SmartPicks view={data.one} live={live}/>}
   {tab==='night'&&<NightPicks night={data.night} live={live}/>}
   {tab==='replacements'&&<Replacements view={data.replacements} live={live}/>}
   {tab==='freezeledger'&&<>
   <ByDate rows={data.days} open={2}>{rows=><>{rows.map(day=><Day key={day.date} day={day} live={live}/>)}</>}</ByDate>
   <section className="grid gap-2 sm:grid-cols-2">{data.balances.map(b=><div key={b.ledger} className="rounded-lg border border-border bg-panel p-3 text-xs">
    <h3 className="text-sm font-semibold capitalize">{b.ledger} ledger</h3>
    <p className="mt-1">Available <strong>{fmtUsd(num(b.available))}</strong> of {fmtUsd(num(b.bankroll_start))} · settled <span className={pnlColor(num(b.realized_pnl))}>{fmtUsd(num(b.realized_pnl),{signed:true})}</span> · open at cost {fmtUsd(num(b.open_cost))}</p>
    <p className="text-muted">{b.entries} entries · {b.won} won · {b.lost} lost · {b.open} open</p></div>)}</section>
   {data.truncated&&<p role="alert" className="text-xs text-warn">More rows exist than this read returned, so some days below are incomplete. Choose fewer trade dates.</p>}
   {data.policy==='freeze-ledger-v1'&&<p role="status" className="text-xs text-warn">v1 is retired: it priced a bucket from the city's top-bucket record at any price, which overstated cheap buckets (Chicago 20 Dec: YES at 19¢). It makes no new decisions; its open entries still settle here.</p>}
   {!data.promoted&&<p role="status" className="text-xs text-warn">The conservative calibration on these cards is {data.policy==='freeze-ledger-v1'?'fl-cal-v1':'fl-cal-v2 (only earlier settled calls whose bucket the market priced in the same band)'}, a candidate. Its promotion is blocked until replay and live settled results support it.</p>}
   <p className="text-xs text-muted">Trade dates {data.from} to {data.to} · read {beirut(data.capturedAt)} · reports: {data.reports.length?data.reports.slice(0,4).map(r=>`${r.kind} ${r.report_date}`).join(' · '):'none saved yet'}</p>
   </>}
   {tab==='accuracy'&&<section className="space-y-2 rounded-lg border border-border bg-panel p-4"><h2 className="text-sm font-semibold">PolyTherm fitted weather · predictions against settlement</h2>
    <Explain><p className="text-xs text-muted">Hit: the predicted bucket is the venue's winning bucket. Log loss and Brier over the whole ladder, against a uniform ladder. Compared with ArbDesk4's first d1_eve call on the same city and date.</p></Explain>
    <Accuracy rows={data.accuracy}/></section>}
  </>}
  </>}
 </div>;
}
