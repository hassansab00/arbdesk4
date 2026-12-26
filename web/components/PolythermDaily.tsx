"use client";
import {useEffect,useState} from 'react';
import {operatorFetch} from '../lib/operator';
import {useQuery} from '../lib/useQuery';
import {PrivateSideAccess} from './OriginalSideResults';
import type {PtwDaily} from '../lib/polythermDaily';
import Explain from './Explain';
import PolythermModel from './PolythermModel';
const pct=(v:number|null)=>v===null?'—':(100*v).toFixed(1)+'%';
const share=(h:number,n:number)=>n?`${h}/${n} · ${pct(h/n)}`:'—';
const stamp=(v:string|null)=>v===null?'—':new Date(v).toLocaleString('en-GB',{timeZone:'Asia/Beirut',dateStyle:'medium',timeStyle:'short'})+' Beirut';
const name=(k:string)=>k.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
// a comparator's hits, with PolyTherm's on the same city-days when that is fewer than all it scored
const versus=(h:number,n:number,pt:number,all:number)=>share(h,n)+(n&&n<all?` (PolyTherm ${pt}/${n} there)`:'');
const yes=(v:boolean|null)=>v===null?'—':v?'Hit':'Miss';

export default function PolythermDaily(){
 const [date,setDate]=useState(''),[session,setSession]=useState(0),[old,setOld]=useState(false);
 useEffect(()=>{const refresh=()=>setSession(n=>n+1);window.addEventListener('ad4-private-evidence',refresh);return()=>window.removeEventListener('ad4-private-evidence',refresh);},[]);
 const q=useQuery<PtwDaily>(async()=>{
  const response=await operatorFetch('/api/polytherm-daily'+(date?'?date='+date:''));const data=await response.json();
  return response.ok?{data,error:null}:{data:null,error:{message:data.error||'PolyTherm read failed.'}};
 },[date,session],300000);
 const data=q.data,made=data?.rows.filter(r=>r.result!=='no call'&&r.result!=='not due').length??0;
 return <section id="predictive-polytherm" tabIndex={-1} className="scroll-mt-20 space-y-3 rounded-lg border border-border bg-panel p-4">
  <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-sm font-semibold">PolyTherm · daily calls and results</h2><button className="text-xs text-accent" onClick={q.refresh}>Refresh PolyTherm</button></div>
  <Explain><p className="text-xs text-muted">PolyTherm&apos;s fitted-weather model, run by ArbDesk4 itself since 20 Dec 2026: one call a city at 18:00 city time the evening before, frozen, then scored against the venue&apos;s winning bucket. ArbDesk4&apos;s own evening-before call and the market favourite are counted on the same city-days. It is not blended into ArbDesk4&apos;s predictions; FreezeLedger can use it. A city with no call shows the reason and is never counted as a miss. No orders or fills.</p></Explain>
  {q.error?<PrivateSideAccess error={q.error} purpose="archive"/>:q.loading&&!data?<p className="text-xs text-muted">Loading PolyTherm calls…</p>:data&&(!data.date?<p className="text-xs text-muted">No PolyTherm call has been saved yet.</p>:<>
   <p className="text-xs">Last {data.days.length} dates: PolyTherm {share(data.total.hits,data.total.scored)} · ArbDesk4 {versus(data.total.ad4Hits,data.total.ad4Scored,data.total.ptwOnAd4,data.total.scored)} · market favourite {versus(data.total.marketHits,data.total.marketScored,data.total.ptwOnMarket,data.total.scored)}. <span className="text-muted">Read {stamp(data.capturedAt)}</span></p>
   <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-left text-xs"><caption className="sr-only">PolyTherm results by target date</caption>
    <thead className="text-muted"><tr>{['Target date','Calls made','Scored','PolyTherm','ArbDesk4','Market favourite'].map(h=><th key={h} className="px-2 py-1 font-normal">{h}</th>)}</tr></thead>
    <tbody>{data.days.map(d=><tr key={d.date} className={`border-t border-border ${d.date===data.date?'bg-accent/5':''}`}><td className="px-2 py-1"><button className="text-accent" aria-label={`Show PolyTherm calls for ${d.date}`} onClick={()=>setDate(d.date)}>{d.date}</button></td>
     <td className="px-2">{d.made}/{d.cities}</td><td className="px-2">{d.scored}</td><td className="px-2">{share(d.hits,d.scored)}</td><td className="px-2">{versus(d.ad4Hits,d.ad4Scored,d.ptwOnAd4,d.scored)}</td><td className="px-2">{versus(d.marketHits,d.marketScored,d.ptwOnMarket,d.scored)}</td></tr>)}</tbody></table></div>
   <h3 className="text-xs font-semibold">Calls for {data.date} · {made} of {data.rows.length} cities</h3>
   <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-left text-xs"><caption className="sr-only">PolyTherm calls for {data.date}</caption>
    <thead className="text-muted"><tr>{['City','PolyTherm call','Winner','Result','ArbDesk4','Market favourite','Frozen'].map(h=><th key={h} className="px-2 py-1 font-normal">{h}</th>)}</tr></thead>
    <tbody>{data.rows.map(r=><tr key={r.city} className="border-t border-border"><th scope="row" className="px-2 py-1 font-medium">{name(r.city)}</th>
     {r.result==='no call'||r.result==='not due'?<td colSpan={6} className="px-2 text-muted">{r.result==='no call'?'No call':'Not yet'}: {r.reason??'reason not recorded'}</td>:<>
     <td className="px-2"><strong>{r.pick??'—'}</strong> <span className="text-muted">{pct(r.prob)}</span></td><td className="px-2">{r.winner??'—'}</td>
     <td className={`px-2 ${r.result==='hit'?'text-good':r.result==='miss'?'text-bad':'text-muted'}`}>{r.result==='hit'?'Hit':r.result==='miss'?'Miss':'Pending'}</td>
     <td className="px-2">{yes(r.ad4Hit)}</td><td className="px-2">{yes(r.marketHit)}</td><td className="whitespace-nowrap px-2 text-muted">{stamp(r.frozenAt)}</td></>}</tr>)}</tbody></table></div>
  </>)}
  <details className="text-xs" onToggle={e=>{if(e.currentTarget.open)setOld(true);}}><summary className="cursor-pointer text-muted">History: the old outside PolyTherm runner. Its last scheduled call was for 3 Dec 2026.</summary>
   <div className="mt-2">{old&&<PolythermModel/>}</div></details>
 </section>;
}
