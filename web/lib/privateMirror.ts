import specs from './mirrorSpecs.json';

// Schema only. Aligned with private_archive_incremental.TABLES by a contract test.
export type Proof={sha256:string;bytes:number;rows:number|null};
export type Asset={asset:string;rows:number;from:string;to:string;gzip_bytes?:number;
 path?:string;snapshot_at?:string|null};
export type Dataset={table:string;assets:Asset[];rows_archived?:number;
 kind?:string;date_column?:string|null;coverage?:string;through?:string|null};
export type Manifest={datasets:Record<string,Dataset>};

function day(value:unknown){
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}(T|$)/.test(value))return '';
 const d=value.slice(0,10);
 try{return new Date(d+'T00:00:00Z').toISOString().slice(0,10)===d?d:'';}catch{return '';}
}

export function privateMirrorCatalog(raw:unknown,files:Record<string,Proof>):Manifest{
 const tables=(raw as {tables?:unknown})?.tables;
 if(!tables||typeof tables!=='object'||Array.isArray(tables))throw new Error('Private mirror catalog is missing.');
 const datasets:Record<string,Dataset>={};
 for(const [table,value] of Object.entries(tables)){
  // This recovery namespace includes multiple owners' private financial rows.
  // Keep it out of generic browser catalogs and raw-packet previews.
  if(table==='original_side_evidence')continue;
  if(!Object.prototype.hasOwnProperty.call(specs,table))continue;
  const schema=(specs as Record<string,{kind:string;time_column:string|null}>)[table];
  const state=value as {kind?:string;through?:string;files?:{file:string;rows:number;sha256:string;from?:string;to?:string;exported_at?:string}[]}|null;
  if(!state||state.kind!==schema.kind||!Array.isArray(state.files))throw new Error('Private mirror schema differs from its reader contract.');
  const seen=new Set<string>();
  const assets=state.files.map(f=>{
   if(!f||!/^[A-Za-z0-9_.-]+\.csv\.gz$/.test(f.file)||seen.has(f.file))throw new Error('Private mirror filename is invalid or repeated.');
   seen.add(f.file);
   const path=`data/mirror/${table}/${f.file}`,proof=files[path];
   if(!Number.isSafeInteger(f.rows)||f.rows<0||!proof||proof.rows!==f.rows||proof.sha256!==f.sha256
      ||!/^[a-f0-9]{64}$/.test(f.sha256)||!Number.isSafeInteger(proof.bytes)||proof.bytes<0)
    throw new Error('Private mirror file differs from its committed receipt.');
   const snapshot=schema.kind==='snapshot',stamp=day(f.exported_at);
   return {asset:f.file,path,rows:f.rows,gzip_bytes:proof.bytes,
    from:snapshot?stamp:day(f.from),to:snapshot?stamp:day(f.to),
    snapshot_at:snapshot?(f.exported_at??null):null};
  });
  datasets['mirror.'+table]={table,kind:schema.kind,date_column:schema.time_column,
   coverage:schema.kind==='snapshot'?'Stored snapshot versions; row totals count occurrences across versions.':
     table==='book_snapshots'?'Kept-book mirror; this does not cover every raw book snapshot.':
     table==='book_snapshots_full'?'Complete retained raw books before the UTC cutoff; late rows and corrections are reconciled nightly. Already-retired history is excluded.':
     table==='edges'?'Retained-edge mirror; this does not cover every historical edge.':
       'Periodic closed-window preservation; late backdated changes require reconciliation.',
   through:state.through??null,rows_archived:assets.reduce((n,a)=>n+a.rows,0),assets};
 }
 return {datasets};
}

/** Exact asset previews also work for snapshots and files spanning many dates. */
export function archiveAssetQuery(dataset:string,asset:string,download=false){
 const q=new URLSearchParams({dataset,asset,limit:'100'});
 if(download)q.set('redirect','1');
 return q;
}
