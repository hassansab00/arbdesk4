"""Project verified saved PolyTherm API reads into a private, content-addressed UI feed.

No fitting, forecasting, settlement verification, orders or public data writes.
The daily research task calls this after its exact-ID readbacks, then publishes
ONLY the resulting data/polytherm files to the approved private archive.
"""
import argparse, datetime as dt, gzip, hashlib, io, json, pathlib, re
ORIGIN='https://arbdesk4-scoreboard.hassansab.chatgpt.site'
PROJECT='appgprj_6af8a1f05e588191824bc510a55d3b14'
SCHEMA='polytherm-predictive-feed-v1'
ACTIVE_DATES=31
def original(record):
 return record.get('recordType')=='forecast' and not record.get('retrospective') and record.get('execution',{}).get('mode') not in ('manual','replay') and record.get('executionMode') not in ('manual','replay') and (record.get('checkpoint')=='scheduled-'+record.get('targetDate','') or (record.get('targetDate')=='2026-11-24' and record.get('checkpoint')=='session-20261123T213550Z'))
def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(data):return hashlib.sha256(data).hexdigest()
def subset(value,keys):return {k:value[k] for k in keys if k in value}
def project_record(record):
 out=subset(record,('id','recordType','city','targetDate','checkpoint','issuedAt','recordedAt','modelVersion','retrospective','execution','executionMode','selectionPolicy','status','summary','sourceCommit','forecastId','weatherStateSha256','testSubject','researchCohort'))
 out['sourceRecordSha256']=sha(encoded(record))
 if record.get('recordType')=='forecast':
  out['stages']={}
  for name,stage in record.get('stages',{}).items():
   x=subset(stage,('status','summary','sourceRefs'));data=stage.get('data',{})
   if name=='weather_sources':
    data=subset(data,('station','timezone','ruleHash','contractSha256','observationWindowUTC','cityLocalAt','beirutAt','chronology','timing','observedMaximumC'))
   elif name=='weather':data=subset(data,('buckets','unit','mean','sigmaC','predictionBucket','probability','sampleSize','maximumConstraintC'))
   elif name=='market_history':
    # Keep every saved point at/before the original cutoff for an exact last-price
    # comparator. Never replace a missing path with fitted pattern probabilities.
    cutoff=record.get('stages',{}).get('combined',{}).get('data',{}).get('forecastCutoffAt')
    def stamp(v):return dt.datetime.fromisoformat(v.replace('Z','+00:00')).timestamp()
    paths=[]
    if cutoff:
     for path in data.get('pricePaths',[]):
      eligible=[p for p in path.get('points',[]) if p.get('at') and stamp(p['at'])<=stamp(cutoff)]
      paths.append({'bucket':path.get('bucket'),'points':sorted(eligible,key=lambda p:stamp(p['at']))[-1:]})
    data={'pricePaths':paths,'basis':'last saved all-bucket path prices at or before original fitting cutoff'}
   elif name=='market':data=subset(data,('buckets','predictionBucket','sampleSize','markovTransitionCount','markovIntegrated','chartTouchTarget','executableBidTouchStatus'))
   elif name=='decision':
    data={**subset(data,('action','positionsIssued','qualification')),'legs':[subset(l,('side','bucket','tokenId','ask','bid','bookAt','bookHash','bookAgeSeconds','bookFresh','modelSideProbability','evidence')) for l in data.get('legs',[])]}
   # combined and learning retain the exact full saved ladders and policy metadata.
   x['data']=data;out['stages'][name]=x
 elif record.get('recordType')=='evaluation':out['stages']=record.get('stages',{})
 elif record.get('recordType')=='run':
  ws=record.get('weatherState',{});cs=record.get('candidateState',{})
  out['fitMetadata']={'weather':subset(ws,('modelVersion','familyWeights','trainingDates','fitCutoff','maxLabelAvailableAt')),
   'candidate':subset(cs,('modelVersion','synthesis','selectionAudit','servingFitSchedule','developmentMetricsModelRole','researchLatestSynthesis','evaluationStatus'))}
 return out

def build(input_dir,archive_root):
 src=pathlib.Path(input_dir);root=pathlib.Path(archive_root);
 if root.resolve().is_relative_to(pathlib.Path(__file__).resolve().parents[1]):raise ValueError('Private feed must remain outside the public source checkout')
 receipt=json.loads((src/'receipt.json').read_text())
 if receipt.get('origin')!=ORIGIN or receipt.get('projectId')!=PROJECT:raise ValueError('Unverified PolyTherm source identity')
 dates=receipt['dates'];assert isinstance(dates,list) and len(set(dates))==len(dates)
 # Bound display/transfer, not immutable source history or any training window.
 dates=sorted(dates)[-ACTIVE_DATES:]
 days={};all_ids={}
 for day in sorted(dates):
  assert re.fullmatch(r'\d{4}-\d{2}-\d{2}',day) and day>='2026-11-24';dt.date.fromisoformat(day)
  file=src/(day+'.json');raw=file.read_bytes()
  if receipt['files'].get(file.name)!=sha(raw):raise ValueError('Saved source response hash differs: '+day)
  data=json.loads(raw)
  if data.get('truncated') is True or len(data.get('records',[]))>=200 or data.get('filteredRecords',len(data['records']))!=len(data['records']):raise ValueError('Complete bounded dated API read required')
  records=[]
  for record in data['records']:
   if record.get('targetDate')!=day or not record.get('id'):raise ValueError('Saved city/date/ID differs')
   digest=sha(encoded(record))
   if record['id'] in all_ids and all_ids[record['id']]!=digest:raise ValueError('Immutable source ID conflict')
   all_ids[record['id']]=digest
   if record.get('recordType') in ('forecast','evaluation','run'):records.append(project_record(record))
  roster=data.get('roster',[])
  if len({r['id'] for r in roster})!=len(roster):raise ValueError('Duplicate roster city')
  days[day]={'targetDate':day,'sourceRevision':data['revision'],'sourceResponseSha256':sha(raw),'records':records,'roster':roster}
 payload={'schemaVersion':SCHEMA,'sourceOrigin':ORIGIN,'sourceProjectId':PROJECT,'capturedAt':receipt['readAt'],'days':days,
  'activeDateLimit':ACTIVE_DATES,'scope':'Bounded active display snapshot; older immutable snapshots remain preserved separately. Saved paper-model output projection. No refit, trade, fill or automatic model promotion. Original raw checkpoint completion is not certified by this feed.'}
 raw=encoded(payload);blob=gzip.compress(raw,mtime=0);digest=sha(blob)
 if len(raw)>32*1024*1024 or len(blob)>4*1024*1024:raise ValueError('Private feed transfer bound exceeded; use a bounded history export')
 folder=root/'data/polytherm';(folder/'snapshots').mkdir(parents=True,exist_ok=True)
 target=folder/'snapshots'/(digest+'.json.gz')
 if target.exists() and target.read_bytes()!=blob:raise ValueError('Immutable snapshot path conflict')
 index={'schemaVersion':SCHEMA,'sourceOrigin':ORIGIN,'sourceProjectId':PROJECT,'capturedAt':receipt['readAt'],'dates':sorted(days),'latestForecastDate':max((d for d,v in days.items() if any(original(r) for r in v['records'])),default=None),'activeDateLimit':ACTIVE_DATES,
  'snapshot':{'path':'data/polytherm/snapshots/'+digest+'.json.gz','sha256':digest,'bytes':len(blob),'payloadSha256':sha(raw),'uncompressedBytes':len(raw)}}
 old=folder/'index.json'
 # A rerun cannot silently mutate an already exported original forecast.
 if old.exists():
  prior=json.loads(old.read_text());proof=prior.get('snapshot',{})
  if prior.get('schemaVersion')!=SCHEMA or prior.get('sourceOrigin')!=ORIGIN or prior.get('sourceProjectId')!=PROJECT or not re.fullmatch('[a-f0-9]{64}',proof.get('sha256','')) or proof.get('path')!='data/polytherm/snapshots/'+proof['sha256']+'.json.gz' or not 0<proof.get('bytes',0)<=4*1024*1024 or not 0<proof.get('uncompressedBytes',0)<=32*1024*1024:raise ValueError('Prior private snapshot identity or bounds differ')
  prior_path=root/proof['path'];prior_bytes=prior_path.read_bytes()
  if len(prior_bytes)!=proof['bytes'] or sha(prior_bytes)!=proof['sha256']:raise ValueError('Prior private snapshot hash differs')
  with gzip.GzipFile(fileobj=io.BytesIO(prior_bytes)) as stream:prior_raw=stream.read(32*1024*1024+1)
  if len(prior_raw)!=proof['uncompressedBytes'] or sha(prior_raw)!=proof.get('payloadSha256'):raise ValueError('Prior private decoded snapshot differs')
  old_payload=json.loads(prior_raw)
  if dt.datetime.fromisoformat(receipt['readAt'])<dt.datetime.fromisoformat(prior['capturedAt']):raise ValueError('Older snapshot cannot replace newer export')
  new_forecasts={r['id']:r['sourceRecordSha256'] for d in days.values() for r in d['records'] if r['recordType']=='forecast'}
  if prior.get('capturedAt')==receipt['readAt'] and old_payload.get('days')==days and prior.get('latestForecastDate')==index['latestForecastDate'] and prior.get('activeDateLimit')==ACTIVE_DATES:return prior
  first=min(days) if days else None
  old_dates=list(old_payload['days'])
  if old_dates and (not days or max(days)<max(old_dates)):raise ValueError('Active feed cannot move backward or erase its dated history')
  # Expired display dates remain in the immutable prior snapshot. Overlapping
  # dates must still retain every exact source forecast; never relabel/delete.
  old_retained={r['id']:r['sourceRecordSha256'] for day,v in old_payload['days'].items() if first is None or day>=first for r in v['records'] if r['recordType']=='forecast'}
  if any(new_forecasts.get(k)!=v for k,v in old_retained.items()):raise ValueError('Export must retain every original frozen forecast unchanged')
  index['previousSnapshot']={'capturedAt':prior['capturedAt'],**prior['snapshot']}
  payload['previousSnapshot']=index['previousSnapshot']
  # Recompute after including the durable predecessor link. Previous files
  # are never overwritten/deleted, so active-window rollover loses no bytes.
  raw=encoded(payload);blob=gzip.compress(raw,mtime=0);digest=sha(blob)
  if len(raw)>32*1024*1024 or len(blob)>4*1024*1024:raise ValueError('Private feed transfer bound exceeded')
  target=folder/'snapshots'/(digest+'.json.gz')
  index['snapshot']={'path':'data/polytherm/snapshots/'+digest+'.json.gz','sha256':digest,'bytes':len(blob),'payloadSha256':sha(raw),'uncompressedBytes':len(raw)}
 target.write_bytes(blob);old.write_bytes(encoded(index));return index
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input-dir',required=True);p.add_argument('--archive-root',required=True);a=p.parse_args()
 index=build(a.input_dir,a.archive_root);print(json.dumps({'snapshot':index['snapshot'],'dates':index['dates'],'changesServingModel':False}))
