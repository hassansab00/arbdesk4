import {createHash} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {POLYTHERM_SCHEMA,POLYTHERM_ORIGIN,POLYTHERM_PROJECT,projectPolytherm,projectPtDay,originalPtCall} from './polytherm';
const REPO='hassansab00/Arbdesk4-archive-001';
const hash=(v:Buffer)=>createHash('sha256').update(v).digest('hex');
const digest=(v:unknown):v is string=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const date=(v:unknown):v is string=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
let cached:{hash:string;payload:any;compressedHash:string;bytes:number;decodedBytes:number}|null=null;
export function expectedPtTarget(now=new Date()){
 const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Beirut',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(now).map(p=>[p.type,p.value]));
 const d=`${parts.year}-${parts.month}-${parts.day}`;
 return Number(parts.hour)*60+Number(parts.minute)>=23*60+30?new Date(Date.parse(d+'T00:00:00Z')+86400000).toISOString().slice(0,10):d;
}
export async function readPolytherm(query:URLSearchParams,token:string,fetcher:typeof fetch=fetch,now=new Date()){
 if(!token)throw Error('PolyTherm private archive reader is not configured.');
 const selected=query.get('date'),view=query.get('view')||'original';
 if((selected&&!date(selected))||!['original','manual'].includes(view))throw Error('PolyTherm query requires a dated original or manual view.');
 const api=`https://api.github.com/repos/${REPO}`,deadline=Date.now()+25000;
 const request=async(path:string,raw=false,limit=128*1024)=>{
  const remaining=deadline-Date.now();if(remaining<=0)throw Error('PolyTherm private read deadline exceeded.');
  const response=await fetcher(api+path,{headers:{Authorization:`Bearer ${token}`,Accept:raw?'application/vnd.github.raw+json':'application/vnd.github+json'},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(Math.min(10000,remaining))});
  if(!response.ok)throw Error(`PolyTherm private archive request failed (${response.status}).`);
  const reader=response.body?.getReader();if(!reader)throw Error('PolyTherm response has no body.');const chunks:Uint8Array[]=[];let size=0;
  try{for(;;){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>limit)throw Error('PolyTherm response exceeds its bounded transfer.');chunks.push(value);}}
  catch(e){await reader.cancel();throw e;}return Buffer.concat(chunks,size);
 };
 const meta=JSON.parse((await request('')).toString());
 if(meta.full_name!==REPO||meta.private!==true||meta.visibility!=='private'||meta.archived||meta.disabled)throw Error('PolyTherm archive is not the approved active private repository.');
 const commit=JSON.parse((await request('/git/ref/heads/main')).toString()).object?.sha;
 if(typeof commit!=='string'||!/^[a-f0-9]{40}$/.test(commit))throw Error('PolyTherm private commit is unavailable.');
 const raw=(p:string,limit?:number)=>request(`/contents/${p}?ref=${commit}`,true,limit);
 const index=JSON.parse((await raw('data/polytherm/index.json')).toString()),proof=index.snapshot;
 if(index.schemaVersion!==POLYTHERM_SCHEMA||index.sourceOrigin!==POLYTHERM_ORIGIN||index.sourceProjectId!==POLYTHERM_PROJECT||!Array.isArray(index.dates)||index.dates.length>366||!index.dates.every(date)||new Set(index.dates).size!==index.dates.length||!Number.isFinite(Date.parse(index.capturedAt)))throw Error('PolyTherm private index source or dates differ.');
 if(!proof||!digest(proof.sha256)||!digest(proof.payloadSha256)||proof.path!==`data/polytherm/snapshots/${proof.sha256}.json.gz`||!Number.isSafeInteger(proof.bytes)||proof.bytes<1||proof.bytes>4*1024*1024||!Number.isSafeInteger(proof.uncompressedBytes)||proof.uncompressedBytes<1||proof.uncompressedBytes>32*1024*1024)throw Error('PolyTherm requires a bounded content-addressed snapshot.');
 let payload:any;
 if(cached&&cached.hash===proof.payloadSha256&&cached.compressedHash===proof.sha256&&cached.bytes===proof.bytes&&cached.decodedBytes===proof.uncompressedBytes)payload=cached.payload;
 else{
  const bytes=await raw(proof.path,4*1024*1024);if(bytes.length!==proof.bytes||hash(bytes)!==proof.sha256)throw Error('PolyTherm committed snapshot bytes differ.');
  const decoded=gunzipSync(bytes,{maxOutputLength:32*1024*1024});if(decoded.length!==proof.uncompressedBytes||hash(decoded)!==proof.payloadSha256)throw Error('PolyTherm decoded snapshot bytes differ.');payload=JSON.parse(decoded.toString());cached={hash:proof.payloadSha256,payload,compressedHash:proof.sha256,bytes:proof.bytes,decodedBytes:proof.uncompressedBytes};
 }
 const latestOriginal=Object.keys(payload.days||{}).filter(d=>payload.days[d].records?.some(originalPtCall)).sort().at(-1)||null;
 if(payload.capturedAt!==index.capturedAt||JSON.stringify(Object.keys(payload.days||{}).sort())!==JSON.stringify([...index.dates].sort())||index.latestForecastDate!==latestOriginal)throw Error('PolyTherm snapshot/index membership differs.');
 const day=selected||index.latestForecastDate||[...index.dates].sort().at(-1);if(!date(day)||!index.dates.includes(day))throw Error('PolyTherm saved date is unavailable.');
 const expected=expectedPtTarget(now),expectedDay=payload.days?.[expected]?projectPtDay(payload.days[expected]):null;
 const expectedRows=expectedDay?.rows||[],originalCount=expectedRows.filter(r=>r.id!==null).length,rosterCount=expectedRows.length;
 const snapshotAgeHours=(now.getTime()-Date.parse(index.capturedAt))/3600000;
 if(snapshotAgeHours<-.1)throw Error('PolyTherm source capture time is in the future.');
 return {...projectPolytherm(payload,day,view),archive:{privateCommit:commit,snapshotSha256:proof.sha256,capturedAt:index.capturedAt,snapshotAgeHours,stale:snapshotAgeHours>26,expectedTarget:expected,latestSavedTarget:index.latestForecastDate,expectedCallMissing:originalCount===0,expectedCallIncomplete:originalCount<rosterCount||expectedRows.some(r=>!r.primary),expectedOriginalCount:originalCount,expectedRosterCount:rosterCount,executionLocation:'existing private PolyTherm daily research runner',modelServingChanged:false}};
}
