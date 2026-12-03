/** Read-only projection of exact saved calls. Never fit, reselect or place orders. */
export const POLYTHERM_SCHEMA='polytherm-predictive-feed-v1';
export const POLYTHERM_ORIGIN='https://arbdesk4-scoreboard.hassansab.chatgpt.site';
export const POLYTHERM_PROJECT='appgprj_6af8a1f05e588191824bc510a55d3b14';
type Obj=Record<string,any>;
type AccuracyAccumulator={city:string;name:string;cohort:string;modelVersion:string;calls:number;scored:number;hits:number;lateCalls:number;unknownTiming:number;logLossSum:number;logLossN:number;brierSum:number;brierN:number};
export type PtBucket={bucket:string;probability:number};
export type PtRow={city:string;name:string;group:string;test:boolean;station:string|null;id:string|null;checkpoint:string|null;modelVersion:string|null;
 primary:string|null;raw:string|null;weather:string|null;pattern:string|null;market:string|null;probability:number|null;
 origin:string;issuedAt:string|null;recordedAt:string|null;cutoff:string|null;late:boolean|null;policy:string|null;
 weights:number[]|null;calibration:number|null;warnings:string[];blockers:string[];stages:{name:string;status:string}[];
 ladders:{primary:PtBucket[];weather:PtBucket[];pattern:PtBucket[]};settlement:{outcome:string;bucket:string|null;evaluationId:string|null;logLoss:number|null;brier:number|null};
 learning:Obj;quoteIdentityVerified:boolean|null;stateHash:string|null;candidateHash:string|null;sourceHash:string|null};
const ready=(s:Obj|undefined)=>s?.status==='ready';
const text=(v:unknown):string|null=>typeof v==='string'&&v.length>0?v:null;
const number=(v:unknown):number|null=>typeof v==='number'&&Number.isFinite(v)?v:null;
export function ptLadder(value:unknown):PtBucket[]{
 if(!Array.isArray(value)||!value.length)return[];
 if(!value.every(b=>text(b?.bucket)!==null&&number(b?.probability)!==null&&b.probability>=0&&b.probability<=1)||new Set(value.map(b=>b.bucket)).size!==value.length||Math.abs(value.reduce((s,b)=>s+b.probability,0)-1)>1e-6)return[];
 return value.map(b=>({bucket:b.bucket,probability:b.probability}));
}
function mode(ladder:PtBucket[]):string|null{return ladder.length?ladder.reduce((a,b)=>b.probability>a.probability?b:a).bucket:null;}
export function originalPtCall(r:Obj):boolean{return !r.retrospective&&r.execution?.mode!=='manual'&&r.executionMode!=='manual'&&r.execution?.mode!=='replay'&&r.executionMode!=='replay'&&r.recordType==='forecast'&&(r.checkpoint==='scheduled-'+r.targetDate||(r.targetDate==='2026-11-24'&&r.checkpoint==='session-20261123T213550Z'));}
function origin(r:Obj):string{if(r.retrospective||r.execution?.mode==='replay'||r.executionMode==='replay')return'replay';return originalPtCall(r)?'scheduled original':r.execution?.mode||r.executionMode||'manual / session';}
function marketAtCutoff(f:Obj,labels:string[]):string|null{
 const paths=f.stages?.market_history?.data?.pricePaths,cut=Date.parse(f.stages?.combined?.data?.forecastCutoffAt);
 if(!Array.isArray(paths)||!Number.isFinite(cut)||!labels.length||paths.length!==labels.length)return null;
 const prices=labels.map(bucket=>{const p=paths.find(p=>p.bucket===bucket);const points=p?.points?.filter((x:Obj)=>Number.isFinite(Date.parse(x.at))&&Date.parse(x.at)<=cut&&number(x.price)!==null&&x.price>=0&&x.price<=1);return points?.length?{bucket,price:points.reduce((a:Obj,b:Obj)=>Date.parse(b.at)>Date.parse(a.at)?b:a).price}:null;});
 if(prices.some(p=>!p))return null;
 const max=Math.max(...prices.map(p=>p!.price)),winners=prices.filter(p=>p!.price===max);return winners.length===1?winners[0]!.bucket:null;
}
function rowFor(roster:Obj,f:Obj|undefined,records:Obj[],blocked?:string):PtRow{
 const empty:PtRow={city:roster.id,name:roster.name||roster.id,group:roster.group||'unknown',test:roster.group==='test',station:null,id:null,checkpoint:null,modelVersion:null,primary:null,raw:null,weather:null,pattern:null,market:null,probability:null,origin:'unavailable',issuedAt:null,recordedAt:null,cutoff:null,late:null,policy:null,weights:null,calibration:null,warnings:[],blockers:[blocked||'No original forecast saved for this city/date.'],stages:[],ladders:{primary:[],weather:[],pattern:[]},settlement:{outcome:'pending',bucket:null,evaluationId:null,logLoss:null,brier:null},learning:{},quoteIdentityVerified:null,stateHash:null,candidateHash:null,sourceHash:null};
 if(!f)return empty;
 const stages=f.stages||{},c=stages.combined?.data||{},w=stages.weather?.data||{},p=stages.market?.data||{},sources=stages.weather_sources?.data||{},learning=stages.learning?.data||{};
 const ladders={primary:ptLadder(c.buckets),weather:ptLadder(w.buckets),pattern:ptLadder(p.buckets)};
 const blockers:string[]=[],warnings:string[]=[...(c.candidateGate?.reasons||[])];
 const legacyPoint=f.targetDate==='2026-11-24'&&f.checkpoint==='session-20261123T213550Z'&&!ready(stages.combined)&&text(w.predictionBucket);
 const primary=ready(stages.combined)?text(c.predictionBucket):legacyPoint||null;
 if(legacyPoint)blockers.push('Legacy original weather point; combined model was not fitted at issue.');
 const v2=c.outputPolicy?.version==='fitted-synthesis-argmax-v2';
 if(!primary)blockers.push('combined: '+(stages.combined?.status||'missing')+' — '+(stages.combined?.summary||'No saved primary selection.'));
 if(v2&&(!ladders.primary.length||mode(ladders.primary)!==primary))blockers.push('Saved combined argmax/ladder identity is invalid.');
 const raw=text(c.rawWeather?.predictionBucket)||(c.primarySource==='weather'&&c.selectionPolicy?.version==='raw-family-threshold-08-v1'?primary:null);
 const pattern=ready(stages.market)?mode(ladders.pattern):null,weather=ready(stages.weather)?mode(ladders.weather):null;
 const market=marketAtCutoff(f,ladders.pattern.map(b=>b.bucket));
 if(!raw)blockers.push('raw comparison: no frozen 0.8 selection saved.');
 if(!weather)blockers.push('weather: independent fitted ladder unavailable.');
 if(!pattern)blockers.push('pattern / Markov: fitted ladder unavailable.');
 if(!market)blockers.push('market favourite: complete same-cutoff path prices unavailable or tied.');
 if(v2&&(!ready(stages.weather)||!ready(stages.market)||number(c.temperatureCalibration)===null))blockers.push('Combined component/calibration evidence incomplete.');
 const weights=Array.isArray(c.componentWeights)&&c.componentWeights.every((v:unknown)=>number(v)!==null)?c.componentWeights:null;
 if(weights&&weights[0]===0)warnings.push('weather branch has zero mixture weight');
 const evaluations=records.filter(r=>r.recordType==='evaluation'&&r.forecastId===f.id&&ready(r.stages?.settlement)&&r.stages.settlement.data?.status==='ready');
 const valid=evaluations.filter(e=>{const s=e.stages.settlement.data;return s.originalBucket===primary&&['hit','miss'].includes(s.outcome)&&s.receiptSha256&&s.winnerMarketId&&['original_recorded_token','unique_original_bucket_on_dated_station_contract'].includes(s.identityBasis);});
 const unique=new Set(valid.map(e=>e.stages.settlement.data.settledBucket));let evaluation:Obj|undefined;
 if(unique.size===1)evaluation=valid[0];else if(unique.size>1)warnings.push('Conflicting verified settlement evidence; score held.');
 const settled=evaluation?.stages.settlement.data,scores=evaluation?.stages.learning?.data||{};
 const published=Date.parse(f.recordedAt),windowStart=Date.parse(sources.observationWindowUTC?.[0]);
 const late=Number.isFinite(published)&&Number.isFinite(windowStart)?published>=windowStart:null;
 const legs=stages.decision?.data?.legs||[];
 const quoteIdentityVerified=legs.length?legs.every((l:Obj)=>l.bucket===primary&&text(l.tokenId)!==null&&(!v2||number(l.modelSideProbability)!==null&&Math.abs(l.modelSideProbability-(l.side==='YES'?c.probability:1-c.probability))<1e-8)):null;
 if(quoteIdentityVerified===false)warnings.push('Saved quote identities do not match primary bucket/ladder.');
 return {...empty,id:f.id,station:text(sources.station),checkpoint:text(f.checkpoint),modelVersion:text(f.modelVersion),origin:origin(f),primary,raw,weather,pattern,market,
 probability:legacyPoint?null:number(c.probability),issuedAt:text(f.issuedAt),recordedAt:text(f.recordedAt),cutoff:text(c.forecastCutoffAt),late,
 policy:text(c.outputPolicy?.version)||text(c.selectionPolicy?.version)||text(c.primarySource),weights,calibration:number(c.temperatureCalibration),warnings:[...new Set(warnings)],blockers,
 stages:Object.entries(stages).map(([name,s])=>({name,status:(s as Obj).status||'missing'})),ladders,
 settlement:{outcome:unique.size>1?'conflict':settled?.outcome||'pending',bucket:text(settled?.settledBucket),evaluationId:text(evaluation?.id),logLoss:settled?.probabilityScoresAvailable?number(scores.bucketLogLoss):null,brier:settled?.probabilityScoresAvailable?number(scores.bucketBrier):null},
 learning,stateHash:text(c.modelStateSha256),candidateHash:text(c.candidateStateSha256),sourceHash:text(f.sourceRecordSha256),quoteIdentityVerified};
}
export function projectPtDay(day:Obj,view='original'){
 const records:Obj[]=day.records||[],forecast=records.filter(r=>r.recordType==='forecast');
 let selected:Obj[]=[];
 if(view==='original')selected=forecast.filter(originalPtCall);
 else if(view==='manual')selected=forecast.filter(r=>!originalPtCall(r)&&origin(r)!=='replay');
 else throw Error('Choose original or manual PolyTherm records.');
 const rows:PtRow[]=[];
 for(const city of day.roster||[]){
  const choices=selected.filter(f=>f.city===city.id);
  if(view==='manual'&&choices.length){for(const f of choices)rows.push(rowFor(city,f,records));}
  else rows.push(rowFor(city,choices.length===1?choices[0]:undefined,records,choices.length>1?'Multiple original identities found; selection held.':undefined));
 }
 const hashes=new Set(rows.filter(r=>r.id).map(r=>r.cutoff));
 return {targetDate:day.targetDate,sourceRevision:day.sourceRevision,rows,sameCutoff:hashes.size===1&&!hashes.has(null),manual:view==='manual',
  fitStates:records.filter(r=>r.recordType==='run'&&r.fitMetadata).map(r=>({id:r.id,weatherStateSha256:r.weatherStateSha256,executionMode:r.executionMode,fitMetadata:r.fitMetadata}))};
}
export function projectPolytherm(payload:Obj,date:string,view='original'){
 if(payload.schemaVersion!==POLYTHERM_SCHEMA||payload.sourceOrigin!==POLYTHERM_ORIGIN||payload.sourceProjectId!==POLYTHERM_PROJECT||!payload.days?.[date])throw Error('Verified PolyTherm date/source is unavailable.');
 const current=projectPtDay(payload.days[date],view),groups=new Map<string,AccuracyAccumulator>();
 for(const day of Object.values(payload.days) as Obj[]){
  for(const row of projectPtDay(day).rows){
   if(!row.id||!row.primary)continue;
   const key=row.city+'/'+row.modelVersion;let a=groups.get(key);
   if(!a){a={city:row.city,name:row.name,cohort:row.test?'test':'established',modelVersion:row.modelVersion||'unknown',calls:0,scored:0,hits:0,lateCalls:0,unknownTiming:0,logLossSum:0,logLossN:0,brierSum:0,brierN:0};groups.set(key,a);}
   a.calls++;if(row.late===true)a.lateCalls++;if(row.late===null)a.unknownTiming++;
   if(['hit','miss'].includes(row.settlement.outcome)){a.scored++;if(row.settlement.outcome==='hit')a.hits++;
    if(row.settlement.logLoss!==null){a.logLossSum+=row.settlement.logLoss;a.logLossN++;}if(row.settlement.brier!==null){a.brierSum+=row.settlement.brier;a.brierN++;}}
  }
 }
 return {...current,dates:Object.keys(payload.days).sort(),capturedAt:payload.capturedAt,scope:payload.scope,
  accuracyScope:{first:Object.keys(payload.days).sort()[0]||null,last:Object.keys(payload.days).sort().at(-1)||null,dates:Object.keys(payload.days).length,activeDisplayOnly:true},
  accuracy:[...groups.values()].map(a=>({...a,hitRate:a.scored?a.hits/a.scored:null,meanLogLoss:a.logLossN?a.logLossSum/a.logLossN:null,meanBrier:a.brierN?a.brierSum/a.brierN:null}))};
}
export type PolythermView=ReturnType<typeof projectPolytherm>;
