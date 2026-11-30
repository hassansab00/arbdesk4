"use client";

import {useEffect,useRef,useState} from "react";
import {fmtInt} from "@/lib/format";
import {operatorFetch} from "@/lib/operator";
import {archiveAssetQuery,type Asset,type Dataset} from "@/lib/privateMirror";
import {PrivateSideAccess} from "./OriginalSideResults";

type Manifest={datasets:Record<string,Dataset>;updated_at?:string;can_fetch_rows?:boolean;repo?:string;private_commit?:string};
type Window={dataset:string;table:string;matched:number;returned:number;rows:Record<string,unknown>[];assets_read:string[]};
const card="rounded border border-border bg-panel p-4";
const button="rounded border border-border px-3 py-1 text-xs hover:bg-panel2 disabled:opacity-40";

export default function ArchiveBrowser(){
 const [source,setSource]=useState("archive");
 return <div className="space-y-3">
  <label className="flex items-center gap-2 text-xs text-muted">
   Archive source
   <select className="input" value={source} onChange={e=>setSource(e.target.value)}>
    <option value="archive">Archived exports</option>
    <option value="mirror">Private mirrors</option>
   </select>
  </label>
  <ArchiveSource key={source} mirror={source==="mirror"}/>
 </div>;
}

function ArchiveSource({mirror}:{mirror:boolean}){
 const endpoint=mirror?"/api/private-archive":"/api/archive";
 const [idx,setIdx]=useState<Manifest|null>(null),[err,setErr]=useState<string|null>(null);
 const [locked,setLocked]=useState(false),[revision,setRevision]=useState(0);
 const [open,setOpen]=useState<string|null>(null),[win,setWin]=useState<Window|null>(null);
 const [busy,setBusy]=useState(false),[rowError,setRowError]=useState<string|null>(null);
 const [links,setLinks]=useState<Record<string,string>>({});
 const active=useRef(true),pending=useRef<AbortController|null>(null);
 useEffect(()=>{
  active.current=true;
  const refresh=()=>setRevision(v=>v+1);
  window.addEventListener("ad4-private-evidence",refresh);
  return()=>{active.current=false;pending.current?.abort();window.removeEventListener("ad4-private-evidence",refresh);};
 },[]);
 useEffect(()=>{
  const controller=new AbortController();
  setIdx(null);setErr(null);setLocked(false);setWin(null);setLinks({});
  (async()=>{try{
   const r=await operatorFetch(endpoint+(mirror?"?source=mirror":""),{signal:controller.signal});
   const body=await r.json();
   if(controller.signal.aborted)return;
   if(r.status===401){setLocked(true);return;}
   if(!r.ok)throw new Error(body.error??`Archive request failed (${r.status}).`);
   if(!body.datasets||typeof body.datasets!=="object"||Array.isArray(body.datasets))throw new Error("Archive index is not readable.");
   setIdx(body);
  }catch(e){if(!controller.signal.aborted)setErr(e instanceof Error?e.message:String(e));}})();
  return()=>controller.abort();
 },[endpoint,mirror,revision]);

 async function readAsset(dataset:string,a:Asset,download=false){
  pending.current?.abort();
  const controller=new AbortController();pending.current=controller;
  setBusy(true);setRowError(null);if(!download)setWin(null);
  try{
   const q=archiveAssetQuery(dataset,a.asset,download);
   if(mirror)q.set("source","mirror");
   const r=await operatorFetch(endpoint+"?"+q,{signal:controller.signal}),body=await r.json();
   if(controller.signal.aborted||!active.current)return;
   if(r.status===401){setLocked(true);setWin(null);setLinks({});return;}
   if(!r.ok)throw new Error(body.error??`Archive request failed (${r.status}).`);
   if(download){
    const url=new URL(body.download);
    if(url.origin!=="https://github.com"||!url.pathname.startsWith("/"+idx?.repo+"/raw/"))throw new Error("Archive download link is invalid.");
    setLinks(v=>({...v,[dataset+"/"+a.asset]:url.href}));
   }else{
    if(!Array.isArray(body.rows))throw new Error("Archive rows are not readable.");
    setWin(body);
   }
  }catch(e){if(!controller.signal.aborted&&active.current)setRowError(e instanceof Error?e.message:String(e));}
  finally{if(!controller.signal.aborted&&active.current)setBusy(false);}
 }
 if(locked)return <PrivateSideAccess purpose="archive" error="Private archives require an owner session."/>;
 if(err)return <div className={card}>
  <p className="text-sm text-bad">Archive index unavailable: {err}</p>
  <button className={button} onClick={()=>setRevision(v=>v+1)}>Retry</button>
 </div>;
 if(!idx)return <p className="text-xs text-muted" role="status">Loading archive index…</p>;
 const datasets=Object.entries(idx.datasets);
 const count=(d:Dataset)=>d.rows_archived??d.assets.reduce((n,a)=>n+a.rows,0);
 const total=datasets.reduce((n,[,d])=>n+count(d),0);
 return <div className="space-y-3">
  <div className={card+" space-y-1"}>
   <div className="flex flex-wrap items-baseline gap-x-3 text-sm">
    <span className="font-semibold">{mirror?"Private mirrors":"Archive"}</span>
    <span className="font-mono">{fmtInt(total)} stored row occurrences</span>
    <span className="text-muted">across {datasets.length} datasets · {idx.repo??"repository"}</span>
   </div>
   <p className="text-xs text-muted">{mirror?
    "Preserved files read from a verified private commit. Snapshot totals include repeated records across versions. Preservation does not remove live database rows.":
    "Preserved history files. Preview one file or request its complete download link."}</p>
   {idx.private_commit&&<p className="text-xs text-muted">Verified commit: <code>{idx.private_commit.slice(0,12)}</code></p>}
   {idx.can_fetch_rows===false&&<p className="text-xs text-warn">Files are listed, but this deployment cannot fetch their rows. They are not deleted by a read failure.</p>}
   {!datasets.length&&<p className="text-xs text-muted">No files are listed in this index.</p>}
  </div>
  {datasets.map(([name,d])=><div key={name} className={card}>
   <button type="button" className="flex w-full flex-wrap items-baseline justify-between gap-2 text-left"
    onClick={()=>{pending.current?.abort();setBusy(false);setOpen(open===name?null:name);setWin(null);setRowError(null);}}>
    <span className="text-sm font-semibold">{name}</span>
    <span className="font-mono text-xs">{fmtInt(count(d))} row occurrences</span>
    <span className="text-xs text-muted">{d.table} · {d.assets.length} files{d.kind?" · "+d.kind:""}</span>
    <span className="text-[10px] text-muted">{open===name?"hide":"show"}</span>
   </button>
   {open===name&&<div className="mt-2 space-y-1 border-t border-border pt-2">
    {d.coverage&&<p className="text-xs text-muted">{d.coverage}</p>}
    {d.assets.map(a=><div key={a.asset} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
     <span className="font-mono">{d.kind==="snapshot"?
      (a.snapshot_at??(a.from||"Date not recorded")):
      ((a.from||"Beginning of retained history")+" → "+(a.to||"Date not recorded"))}</span>
     <span className="text-muted break-all" title={a.asset}>{a.asset}</span>
     <span className="font-mono text-muted">{fmtInt(a.rows)} rows</span>
     {a.gzip_bytes!==undefined&&<span className="text-muted">{(a.gzip_bytes/1e6).toFixed(1)} MB</span>}
     <button className={button} disabled={busy||idx.can_fetch_rows===false} onClick={()=>readAsset(name,a)}>Show rows</button>
     {links[name+"/"+a.asset]?
      <a className="text-accent hover:underline" href={links[name+"/"+a.asset]} target="_blank" rel="noopener noreferrer">Download file →</a>:
      <button className={button} disabled={busy} onClick={()=>readAsset(name,a,true)}>Get file link</button>}
    </div>)}
    <p className="text-xs text-muted">Private file downloads require your GitHub access.</p>
   </div>}
  </div>)}
  {busy&&<p role="status" className="text-xs text-muted">Reading archive file…</p>}
  {rowError&&<p role="alert" className={card+" text-sm text-bad"}>{rowError}</p>}
  {win&&<div className={card+" overflow-x-auto"}>
   <p className="mb-2 text-xs text-muted">{fmtInt(win.matched)} rows matched in {win.table}, returned {win.returned}; previewing the first {Math.min(25,win.rows.length)}.
    {win.assets_read?.length?" File: "+win.assets_read.join(", "):""}</p>
   {win.rows.length>0&&<table className="w-full text-left text-[11px]">
    <thead className="text-muted"><tr>{Object.keys(win.rows[0]).slice(0,8).map(k=><th key={k} className="p-1 font-normal">{k}</th>)}</tr></thead>
    <tbody>{win.rows.slice(0,25).map((r,i)=><tr key={i} className="border-t border-border">
     {Object.keys(win.rows[0]).slice(0,8).map(k=><td key={k} className="p-1 font-mono">{String(r[k]??"").slice(0,40)}</td>)}
    </tr>)}</tbody>
   </table>}
  </div>}
 </div>;
}
