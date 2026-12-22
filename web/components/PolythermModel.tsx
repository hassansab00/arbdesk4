"use client";
import {useEffect,useState} from 'react';
import {operatorFetch} from '../lib/operator';
import {useQuery} from '../lib/useQuery';
import {PrivateSideAccess} from './OriginalSideResults';
import type {PolythermView,PtRow} from '../lib/polytherm';
import type {readPolytherm} from '../lib/polythermArchive';
import Explain from './Explain';
type View=PolythermView&{archive:Awaited<ReturnType<typeof readPolytherm>>['archive']};
const pct=(v:number|null)=>v===null?'Unavailable':(100*v).toFixed(1)+'%';
const stamp=(v:string|null)=>v?new Date(v).toLocaleString('en-GB',{timeZone:'Asia/Beirut',dateStyle:'medium',timeStyle:'short'})+' Beirut':'Unavailable';
const bucket=(v:string|null)=>v||'Unavailable';
function Detail({row}:{row:PtRow}){
 return <details className="rounded border border-border p-3 text-xs">
  <summary className="cursor-pointer font-medium">{row.name} · lineage, probabilities and learning</summary>
  <div className="mt-3 space-y-2">
   <p>{row.origin} · {row.modelVersion||'No model version'} · policy {row.policy||'unavailable'} · station {row.station||'unavailable'}</p>
   <p>Issued {stamp(row.issuedAt)} · published {stamp(row.recordedAt)} · cutoff {stamp(row.cutoff)} · {row.late===true?'INTRADAY / LATE — skip prospective day-ahead entry':row.late===false?'Before city-local midnight':'Timing proof unavailable'}</p>
   <p>Learned weather / pattern weights: {row.weights?.length===2?`${pct(row.weights[0])} / ${pct(row.weights[1])}`:'Unavailable or historical single-branch selector'} · calibration temperature: {row.calibration??'Unavailable'}. A zero branch weight means that branch did not contribute to this mixture.</p>
   <p>Market comparison uses the last saved price for every bucket at or before this call’s cutoff. {row.primary&&row.market?(row.primary===row.market?'The primary matches the saved market favourite.':'The primary differs from the saved market favourite.'):'Complete comparison unavailable.'}</p>
   {!!row.warnings.length&&<p role="status" className="text-warn">Research warnings: {row.warnings.join('; ')}. These do not replace the saved selection or establish trading readiness.</p>}
   {!!row.blockers.length&&<p role="alert" className="text-warn">Evidence gaps: {row.blockers.join(' · ')}</p>}
   <p>Component stages: {row.stages.map(s=>`${s.name}: ${s.status}`).join(' · ')||'No saved stages'}. This view does not certify the original raw-checkpoint manifest.</p>
   <p>Direct-side quote identity: {row.quoteIdentityVerified===true?'matches saved primary':row.quoteIdentityVerified===false?'MISMATCH — held':'no quote proof'}. Quotes remain historical research; no order or fill is created here.</p>
   <div className="overflow-x-auto"><table className="w-full text-left text-xs"><caption className="sr-only">{row.name} frozen probability ladders</caption><thead><tr><th>Bucket</th><th>Saved primary probability</th><th>Independent weather</th><th>Pattern / Markov</th></tr></thead><tbody>
    {[...new Set([...row.ladders.primary,...row.ladders.weather,...row.ladders.pattern].map(b=>b.bucket))].map(b=><tr key={b} className="border-t border-border"><td className="py-1">{b}</td>{(['primary','weather','pattern'] as const).map(k=><td key={k}>{pct(row.ladders[k].find(v=>v.bucket===b)?.probability??null)}</td>)}</tr>)}
   </tbody></table></div>
   <p>Verified settlement: {row.settlement.outcome} · {row.settlement.bucket||'pending'} · original-ladder log-loss {row.settlement.logLoss?.toFixed(4)??'unavailable'} · Brier {row.settlement.brier?.toFixed(4)??'unavailable'}.</p>
   <p>Training rows {row.learning.trainingEvents??'unavailable'} · label availability {typeof row.learning.maxTrainingLabelAvailableAt==='number'?stamp(new Date(row.learning.maxTrainingLabelAvailableAt*1000).toISOString()):'unavailable'}. Later reconciliation cannot change this call.</p>
   <div className="break-all text-muted">Forecast {row.id||'unavailable'}<br/>Checkpoint {row.checkpoint||'unavailable'}<br/>Weather state {row.stateHash||'unavailable'}<br/>Candidate state {row.candidateHash||'unavailable'}<br/>Source record {row.sourceHash||'unavailable'}</div>
  </div>
 </details>;
}
export default function PolythermModel(){
 const [date,setDate]=useState(''),[view,setView]=useState('original'),[session,setSession]=useState(0);
 useEffect(()=>{const refresh=()=>setSession(n=>n+1);window.addEventListener('ad4-private-evidence',refresh);return()=>window.removeEventListener('ad4-private-evidence',refresh);},[]);
 const q=useQuery<View>(async()=>{const params=new URLSearchParams({view});if(date)params.set('date',date);
  const response=await operatorFetch('/api/polytherm?'+params);const data=await response.json();return response.ok?{data,error:null}:{data:null,error:{message:data.error||'PolyTherm read failed.'}};
 },[date,view,session],300000);
 const data=q.data,saved=data?.rows.filter(r=>r.id).length??0,scored=data?.rows.filter(r=>['hit','miss'].includes(r.settlement.outcome)).length??0;
 return <section id="predictive-polytherm" tabIndex={-1} className="scroll-mt-20 space-y-3 rounded-lg border border-border bg-panel p-4">
  <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-sm font-semibold">PolyTherm · daily paper model</h2><button className="text-xs text-accent" onClick={q.refresh}>Refresh PolyTherm</button></div>
  <Explain><p className="text-xs text-muted">The existing private pipeline fits weather and residual pattern / Markov models, learns mixture weights and calibrates separately. This panel reads its frozen outputs; it does not blend PolyTherm into ArbDesk4’s existing predictions. No orders or fills.</p></Explain>
  <div className="flex flex-wrap items-center gap-3 text-xs"><label>Forecast date <select className="input" aria-label="PolyTherm forecast date" value={date} onChange={e=>setDate(e.target.value)}><option value="">Latest saved date</option>{data?.dates.slice().reverse().map(d=><option key={d}>{d}</option>)}</select></label>
   <label>Call origin <select className="input" aria-label="PolyTherm call origin" value={view} onChange={e=>setView(e.target.value)}><option value="original">Original scheduled calls</option><option value="manual">Separate manual / session updates</option></select></label></div>
  {q.error?<PrivateSideAccess error={q.error} purpose="archive"/>:q.loading&&!data?<p className="text-xs text-muted">Loading saved PolyTherm forecasts…</p>:data&&<>
   <p className="text-xs">Predictions for {data.targetDate} · {saved} saved calls · {scored} verified results. {data.manual?'MANUAL / SESSION — separate from original accuracy.':'Original scheduled cohort; historical selectors stay unchanged.'}</p>
   <p className="text-xs text-muted">Last source read {stamp(data.capturedAt)} · execution: private daily research runner · view refreshes every five minutes while visible.</p>
   {(data.archive.stale||data.archive.expectedCallMissing||data.archive.expectedCallIncomplete)&&<p role="alert" className="text-xs text-warn">{data.archive.stale?'The imported snapshot is stale. ':''}{data.archive.expectedCallMissing?`No imported call exists for expected target ${data.archive.expectedTarget}. Latest saved original target is ${data.archive.latestSavedTarget||'none'}.`:''}{data.archive.expectedCallIncomplete?` Only ${data.archive.expectedOriginalCount} of ${data.archive.expectedRosterCount} requested original calls are imported or a primary is missing.`:''} A schedule is not proof of completion.</p>}
   <p className="text-xs text-muted">Primary matches the same-cutoff market favourite on {data.rows.filter(r=>r.primary&&r.market&&r.primary===r.market).length} of {data.rows.filter(r=>r.primary&&r.market).length} comparable saved calls. Agreement alone is not an edge.</p>
   {data.rows.some(r=>r.warnings.length>0)&&<p role="status" className="text-xs text-warn">Research validation warnings are active. The computed selection remains visible; validated incremental skill and trade readiness are not established.{data.rows.some(r=>r.weights?.[0]===0)?' At least one saved mixture gives weather zero weight.':''}</p>}
   {!data.sameCutoff&&<p className="text-xs text-warn">These saved calls do not all share one cutoff. Each row retains its own original checkpoint and cutoff; no columns are taken from a later call.</p>}
   <div className="overflow-x-auto"><table className="w-full min-w-[960px] text-left text-xs"><caption className="sr-only">Saved PolyTherm forecasts and same-call comparisons</caption><thead><tr>{['City','Saved primary forecast','Raw weather — 0.8 comparison','Fitted weather mode','Residual pattern / Markov','Market favourite at cutoff','Verified result'].map(c=><th key={c} className="px-2 py-2">{c}</th>)}</tr></thead><tbody>
    {data.rows.map((r,i)=><tr key={r.id||r.city} className={`border-t border-border ${r.test?'bg-accent/5':''}`}><th scope="row" className="px-2 py-3 font-medium">{r.name}{r.test&&<span className="ml-1 text-accent">TEST</span>}<div className="text-muted">{r.station||'Station unavailable'}</div></th>
     <td className="px-2"><strong>{bucket(r.primary)}</strong><div className="text-muted">{r.probability===null?'':pct(r.probability)} · {r.policy==='fitted-synthesis-argmax-v2'?'calibrated combined':'historical original selector'}</div>{r.late&&<div className="text-warn">INTRADAY / LATE</div>}{r.blockers.length>0&&<div className="text-warn">Evidence incomplete — see details</div>}</td>
     <td className="px-2">{bucket(r.raw)}</td><td className="px-2">{bucket(r.weather)}</td><td className="px-2">{bucket(r.pattern)}</td><td className="px-2">{bucket(r.market)}</td><td className="px-2">{r.settlement.outcome.toUpperCase()}<div className="text-muted">{r.settlement.bucket}</div></td>
    </tr>)}
   </tbody></table></div>
   <div className="space-y-2">{data.rows.map(r=><Detail key={r.id||r.city} row={r}/>)}</div>
   <details className="rounded border border-border p-3 text-xs"><summary className="cursor-pointer">Verified original-call accuracy · separated by model version and test cohort</summary>
    <p className="my-2 text-muted">Active display window: {data.accuracyScope.first}–{data.accuracyScope.last} ({data.accuracyScope.dates} dates); older immutable snapshots remain separately preserved. Only retained exact-call venue evaluations count. User reports, manual updates and replays are excluded. Late calls are counted and identified; these totals are not untouched prospective evidence or trading returns.</p>
    <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-left"><thead><tr>{['City / cohort','Version','Verified hits','Pending','Late / unknown timing','Log-loss','Brier'].map(c=><th key={c} className="p-1">{c}</th>)}</tr></thead><tbody>{data.accuracy.map(a=><tr key={a.city+a.modelVersion} className="border-t border-border"><td className="p-1">{a.name} · {a.cohort}</td><td>{a.modelVersion}</td><td>{a.hits}/{a.scored} · {pct(a.hitRate)}</td><td>{a.calls-a.scored}</td><td>{a.lateCalls} / {a.unknownTiming}</td><td>{a.meanLogLoss?.toFixed(4)??'Unavailable'}</td><td>{a.meanBrier?.toFixed(4)??'Unavailable'}</td></tr>)}</tbody></table></div>
   </details>
   <details className="rounded border border-border p-3 text-xs"><summary className="cursor-pointer">Saved fit chronology and state lineage</summary><p className="my-2 text-muted">Base fitting, mixture weights and calibration can use different eligible dates. A held latest-data comparison is not the primary. Calibration training is not validation.</p>
    {data.fitStates.map(s=>{const fit=s.fitMetadata,range=(keys:unknown)=>{if(typeof keys==='number'&&Number.isInteger(keys)&&keys>=0)return `${keys} dates (exact range unavailable)`;const dates=[...new Set((Array.isArray(keys)?keys:[]).filter((k):k is string=>typeof k==='string').map(k=>k.includes('/')?k.split('/')[1]:k))].sort();return dates.length?`${dates[0]}–${dates[dates.length-1]} (${dates.length} dates)`:'Unavailable';};return <div key={s.id} className="my-3 space-y-1 break-all"><p>{s.id} · {s.executionMode||'original saved mode'}</p><p>Weather training: {range(fit.weather?.trainingDates)}. Mixture weight fit: {range(fit.candidate?.synthesis?.stackingKeys)}. Later calibration: {range(fit.candidate?.synthesis?.calibrationKeys)}.</p>{fit.candidate?.researchLatestSynthesis&&<p className="text-warn">Latest-data candidate: held comparison only; not primary. Weight fit {range(fit.candidate.researchLatestSynthesis.stackingKeys)}; calibration {range(fit.candidate.researchLatestSynthesis.calibrationKeys)}.</p>}</div>;})}
   </details>
  </>}
 </section>;
}
