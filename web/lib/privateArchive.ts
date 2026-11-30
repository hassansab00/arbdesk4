import {createHash} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import {decodePayload} from './archiveFormat';
import {privateMirrorCatalog,type Proof,type Manifest} from './privateMirror';

export const PRIVATE_ARCHIVE_REPO='hassansab00/Arbdesk4-archive-001';
const INDEX='web/public/archive/index.json',RECEIPT='data/private_archive_snapshot.json';
type Fetcher=typeof fetch;
const times:Record<string,string>={model_skill:'computed_at',observations:'valid_at',forecasts:'for_date',trades:'traded_at',research:'captured_at',resolution:'captured_at',edges:'computed_at',book_evidence:'captured_at',forecast_features:'for_date',forecast_models:'for_date',probabilities:'resolution_date',correlation:'computed_at',live_capture:'captured_at',forecast_variables:'for_date',model_payloads:'for_date',signal_inputs:'fired_at',decisions:'decided_at',ladders:'observed_at',books:'observed_at'};

function verified(data:Buffer,proof:Proof|undefined){
 if(!proof||!Number.isSafeInteger(proof.bytes)||proof.bytes!==data.length
   ||!/^[a-f0-9]{64}$/.test(proof.sha256)||createHash('sha256').update(data).digest('hex')!==proof.sha256)
  throw new Error('Private archive bytes do not match their committed receipt.');
}

/** Strict RFC 4180 parsing, including quoted newlines and doubled quotes. */
export function privateCsv(text:string):Record<string,string>[]{
 const records:string[][]=[];let row:string[]=[],field='',quoted=false,closed=false;
 const end=()=>{row.push(field);if(row.length!==1||row[0]!=='')records.push(row);row=[];field='';closed=false;};
 for(let i=0;i<text.length;i++){
  const c=text[i];
  if(quoted){if(c==='"'){if(text[i+1]==='"'){field+='"';i++;}else{quoted=false;closed=true;}}else field+=c;continue;}
  if(c==='"'){if(field||closed)throw new Error('Malformed private CSV quote.');quoted=true;}
  else if(c===','){row.push(field);field='';closed=false;}
  else if(c==='\n')end();
  else if(c!=='\r'){if(closed)throw new Error('Malformed private CSV field.');field+=c;}
 }
 if(quoted)throw new Error('Truncated private CSV.');
 if(field||row.length||closed)end();
 if(!records.length)return[];
 const head=records.shift()!;
 if(head.some(x=>!x)||new Set(head).size!==head.length)throw new Error('Invalid private CSV header.');
 return records.map(values=>{if(values.length!==head.length)throw new Error('Private CSV column count differs.');return Object.fromEntries(head.map((key,i)=>[key,values[i]]));});
}

export async function readPrivateArchive(query:URLSearchParams,token:string,fetcher:Fetcher=fetch){
 if(!token)throw new Error('AD4_PRIVATE_ARCHIVE_READ_TOKEN is not configured on this deployment.');
 const api=`https://api.github.com/repos/${PRIVATE_ARCHIVE_REPO}`;
 const request=async(path:string,raw=false)=>{
  const response=await fetcher(api+path,{headers:{Authorization:`Bearer ${token}`,Accept:raw?'application/vnd.github.raw+json':'application/vnd.github+json'},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10_000)});
  if(!response.ok)throw new Error(`Private archive request failed (${response.status}).`);
  return response;
 };
 const meta=await(await request('')).json();
 if(meta.full_name!==PRIVATE_ARCHIVE_REPO||meta.private!==true||meta.visibility!=='private'||meta.archived||meta.disabled)
  throw new Error('Archive destination is not the approved active private repository.');
 const ref=await(await request('/git/ref/heads/main')).json(),commit=ref.object?.sha;
 if(typeof commit!=='string'||!/^[a-f0-9]{40}$/.test(commit))throw new Error('Private archive commit is unavailable.');
 const raw=async(path:string)=>Buffer.from(await(await request(`/contents/${path}?ref=${commit}`,true)).arrayBuffer());
 const receipt=JSON.parse((await raw(RECEIPT)).toString('utf8'));
 if(receipt.destination?.repo!==PRIVATE_ARCHIVE_REPO||receipt.destination?.private!==true||!receipt.files)
  throw new Error('Private archive receipt identifies another destination.');
 const dataset=query.get('dataset'),source=query.get('source');
 if(source&&source!=='mirror')throw new Error('Unknown private archive source.');
 const mirror=source==='mirror'||!!dataset?.startsWith('mirror.');
 if(source==='mirror'&&dataset&&!dataset.startsWith('mirror.'))throw new Error('Unknown private mirror dataset.');
 const indexPath=mirror?'data/mirror/manifest.json':INDEX;
 const indexBytes=await raw(indexPath);verified(indexBytes,receipt.files[indexPath]);
 const index=mirror?privateMirrorCatalog(JSON.parse(indexBytes.toString('utf8')),receipt.files):
  JSON.parse(indexBytes.toString('utf8')) as Manifest;
 if(!dataset)return {...index,repo:PRIVATE_ARCHIVE_REPO,private_commit:commit,manifest_source:'verified private commit',can_fetch_rows:true,source:mirror?'mirror':'archive'};
 if(!/^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)?$/.test(dataset)
   ||(!mirror&&!Object.prototype.hasOwnProperty.call(times,dataset))
   ||!Object.prototype.hasOwnProperty.call(index.datasets??{},dataset))throw new Error('Unknown private archive dataset.');
 const ds=index.datasets[dataset],from=query.get('from'),to=query.get('to'),asset=query.get('asset');
 const date=(s:string|null):s is string=>{
  if(!s||!/^\d{4}-\d{2}-\d{2}$/.test(s))return false;
  try{return new Date(s+'T00:00:00Z').toISOString().slice(0,10)===s;}catch{return false;}
 };
 const ranged=from!==null||to!==null;
 if(ranged&&(!date(from)||!date(to)||to<from||Date.parse(to)-Date.parse(from)>31*86400000))
  throw new Error('Choose a private archive range of at most 32 dates.');
 if(!asset&&!ranged)throw new Error('Choose a private archive range or a registered complete file.');
 const column=mirror?ds.date_column:times[dataset];
 if(mirror&&!column&&(!asset||ranged))throw new Error('Choose a private mirror file; this dataset has no row-date filter.');
 const limit=Number(query.get('limit')??500),offset=Number(query.get('offset')??0);
 if(!Number.isSafeInteger(limit)||limit<1||limit>5000||!Number.isSafeInteger(offset)||offset<0||offset>100000)throw new Error('Invalid private archive page.');
 const wanted=ds.assets.filter(a=>(!asset||a.asset===asset)&&(!ranged||((!a.to||a.to>=from!)&&(!a.from||a.from<=to!))));
 if(asset&&wanted.length!==1)throw new Error('Private asset is not registered for this date range.');
 if(wanted.some(a=>!/^[A-Za-z0-9_.-]+\.csv\.gz$/.test(a.asset)))throw new Error('Invalid private archive asset name.');
 const pathOf=(a:typeof wanted[number])=>mirror?a.path!:`data/archive/${dataset}/${a.asset}`;
 // The whole-file link is owner-gated and pinned too; no server credential enters the URL.
 if(asset&&query.get('redirect')==='1'){
  const proof=receipt.files[pathOf(wanted[0])] as Proof|undefined;
  if(!proof||proof.rows!==wanted[0].rows||!Number.isSafeInteger(proof.bytes)||proof.bytes<0||!/^[a-f0-9]{64}$/.test(proof.sha256))
   throw new Error('Private file differs from its committed receipt.');
  return{download:`https://github.com/${PRIVATE_ARCHIVE_REPO}/raw/${commit}/${pathOf(wanted[0])}`,private_commit:commit,sha256:proof.sha256,note:'The complete private file requires GitHub access.'};
 }
 if(wanted.length>16||wanted.reduce((n,a)=>n+(receipt.files[pathOf(a)]?.bytes??0),0)>32*1024*1024)
  throw new Error('Use the complete-file download or a smaller private range.');
 const rows:Record<string,unknown>[]=[];let matched=0;
 for(const a of wanted){
  const path=pathOf(a),proof=receipt.files[path] as Proof|undefined;
  if(!proof||proof.bytes>16*1024*1024)throw new Error('Use the complete-file download for this large private asset.');
  const bytes=await raw(path);verified(bytes,proof);
  const parsed=privateCsv(gunzipSync(bytes,{maxOutputLength:128*1024*1024}).toString('utf8'));
  if(parsed.length!==a.rows||parsed.length!==proof.rows)throw new Error('Private row count differs from its verified receipt.');
  for(const row of parsed){
   if(ranged){const stamp=column?row[column]?.slice(0,10):null;
    if(!date(stamp??null))throw new Error('Private row date is missing or invalid.');
    if(stamp!<from!||stamp!>to!)continue;
   }
   if(matched>=offset&&rows.length<limit)rows.push(row.payload?{...row,payload:decodePayload(row.payload)}:row);matched++;
  }
 }
 return{dataset,table:ds.table,kind:ds.kind,coverage:ds.coverage,private_commit:commit,matched,returned:rows.length,offset,limit,assets_read:wanted.map(x=>x.asset),rows};
}
