"""Project verified saved PolyTherm API reads into a private, content-addressed UI feed.

No fitting, forecasting, settlement verification, orders or public data writes.
The daily research task calls this after its exact-ID readbacks, then publishes
ONLY the resulting data/polytherm files to the approved private archive.
"""
import argparse, datetime as dt, gzip, hashlib, json, pathlib, re
ORIGIN='https://arbdesk4-scoreboard.hassansab.chatgpt.site'
PROJECT='appgprj_6af8a1f05e588191824bc510a55d3b14'
SCHEMA='polytherm-predictive-feed-v1'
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
 src=pathlib.Path(input_dir);root=pathlib.Path(archive_root);receipt=json.loads((src/'receipt.json').read_text())
 if receipt.get('origin')!=ORIGIN or receipt.get('projectId')!=PROJECT:raise ValueError('Unverified PolyTherm source identity')
 dates=receipt['dates'];assert len(dates)<=366 and len(set(dates))==len(dates)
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
  'scope':'Saved paper-model output projection. No refit, trade, fill or automatic model promotion. Original raw checkpoint completion is not certified by this feed.'}
 raw=encoded(payload);blob=gzip.compress(raw,mtime=0);digest=sha(blob)
 if len(raw)>32*1024*1024 or len(blob)>4*1024*1024:raise ValueError('Private feed transfer bound exceeded; use a bounded history export')
 folder=root/'data/polytherm';(folder/'snapshots').mkdir(parents=True,exist_ok=True)
 target=folder/'snapshots'/(digest+'.json.gz')
 if target.exists() and target.read_bytes()!=blob:raise ValueError('Immutable snapshot path conflict')
 index={'schemaVersion':SCHEMA,'sourceOrigin':ORIGIN,'sourceProjectId':PROJECT,'capturedAt':receipt['readAt'],'dates':sorted(days),'latestForecastDate':max(days) if days else None,
  'snapshot':{'path':'data/polytherm/snapshots/'+digest+'.json.gz','sha256':digest,'bytes':len(blob),'payloadSha256':sha(raw),'uncompressedBytes':len(raw)}}
 old=folder/'index.json'
 # A rerun cannot silently mutate an already exported original forecast.
 if old.exists():
  prior=json.loads(old.read_text());prior_path=root/prior['snapshot']['path'];old_payload=json.loads(gzip.decompress(prior_path.read_bytes()))
  if dt.datetime.fromisoformat(receipt['readAt'])<dt.datetime.fromisoformat(prior['capturedAt']):raise ValueError('Older snapshot cannot replace newer export')
  old_forecasts={r['id']:r['sourceRecordSha256'] for d in old_payload['days'].values() for r in d['records'] if r['recordType']=='forecast'}
  new_forecasts={r['id']:r['sourceRecordSha256'] for d in days.values() for r in d['records'] if r['recordType']=='forecast'}
  if any(new_forecasts.get(k)!=v for k,v in old_forecasts.items()):raise ValueError('Export must retain every original frozen forecast unchanged')
 target.write_bytes(blob);old.write_bytes(encoded(index));return index
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input-dir',required=True);p.add_argument('--archive-root',required=True);a=p.parse_args()
 index=build(a.input_dir,a.archive_root);print(json.dumps({'snapshot':index['snapshot'],'dates':index['dates'],'changesServingModel':False}))
