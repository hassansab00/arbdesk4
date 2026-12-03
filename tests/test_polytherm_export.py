import importlib.util,json,pathlib,tempfile,hashlib,gzip,unittest
spec=importlib.util.spec_from_file_location('pt_export',pathlib.Path(__file__).parents[1]/'scripts/polytherm_export.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Export(unittest.TestCase):
 def fixture(self,root):
  src=root/'input';src.mkdir();day='2026-12-03';record={'id':'f','recordType':'forecast','targetDate':day,'city':'shanghai','checkpoint':'scheduled-'+day,'stages':{'combined':{'data':{'predictionBucket':'21°C','forecastCutoffAt':'2026-12-02T21:30:00Z'}},'market_history':{'data':{'pricePaths':[{'bucket':'21°C','points':[{'at':'2026-12-02T21:00:00Z','price':.6},{'at':'2026-12-02T22:00:00Z','price':.9}]}]}}}}
  data={'revision':1,'filteredRecords':1,'truncated':False,'records':[record],'roster':[{'id':'shanghai'}]};self.save(src,day,data);return src,data,day
 def save(self,src,day,data):
  raw=m.encoded(data);(src/(day+'.json')).write_bytes(raw);(src/'receipt.json').write_text(json.dumps({'origin':m.ORIGIN,'projectId':m.PROJECT,'readAt':'2026-12-03T08:00:00+00:00','dates':[day],'files':{day+'.json':m.sha(raw)}}))
 def test_frozen_value_and_cutoff_preserved_idempotent(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src,data,day=self.fixture(root);index=m.build(src,root/'private');again=m.build(src,root/'private');self.assertEqual(index,again)
   blob=(root/'private'/index['snapshot']['path']).read_bytes();payload=json.loads(gzip.decompress(blob));record=payload['days'][day]['records'][0]
   self.assertEqual(record['stages']['combined']['data']['predictionBucket'],'21°C');self.assertEqual(record['stages']['market_history']['data']['pricePaths'][0]['points'],[{'at':'2026-12-02T21:00:00Z','price':.6}]);self.assertEqual(record['sourceRecordSha256'],m.sha(m.encoded(data['records'][0])))
 def test_original_mutation_and_removal_refused(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src,data,day=self.fixture(root);m.build(src,root/'private');data['records'][0]['stages']['combined']['data']['predictionBucket']='22°C';self.save(src,day,data)
   with self.assertRaisesRegex(ValueError,'original frozen forecast'):m.build(src,root/'private')
   data['records']=[];data['filteredRecords']=0;self.save(src,day,data)
   with self.assertRaisesRegex(ValueError,'original frozen forecast'):m.build(src,root/'private')
 def test_truncated_or_tampered_source_refused(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src,data,day=self.fixture(root);data['truncated']=True;self.save(src,day,data)
   with self.assertRaisesRegex(ValueError,'Complete bounded'):m.build(src,root/'private')
   (src/(day+'.json')).write_text('{}')
   with self.assertRaisesRegex(ValueError,'hash differs'):m.build(src,root/'private')
 def test_active_window_advances_after_366_dates_preserving_old_snapshot(self):
  import datetime as dt
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src=root/'input';src.mkdir();dates=[];files={}
   for n in range(367):
    day=str(dt.date(2026,11,24)+dt.timedelta(days=n));dates.append(day)
    record={'id':'f-'+day,'recordType':'forecast','targetDate':day,'city':'shanghai','checkpoint':'scheduled-'+day,'stages':{}}
    raw=m.encoded({'revision':1,'records':[record],'roster':[{'id':'shanghai'}]});(src/(day+'.json')).write_bytes(raw);files[day+'.json']=m.sha(raw)
   def receipt(count,at):
    (src/'receipt.json').write_text(json.dumps({'origin':m.ORIGIN,'projectId':m.PROJECT,'readAt':at,'dates':dates[:count],'files':files}))
   receipt(366,'2027-12-01T08:00:00+00:00');first=m.build(src,root/'private');old_path=root/'private'/first['snapshot']['path'];original_bytes=old_path.read_bytes();self.assertEqual(len(first['dates']),31)
   receipt(367,'2027-12-02T08:00:00+00:00');second=m.build(src,root/'private');self.assertEqual(len(second['dates']),31);self.assertEqual(second['dates'][-1],dates[366]);self.assertEqual(old_path.read_bytes(),original_bytes);self.assertEqual(second['previousSnapshot']['sha256'],first['snapshot']['sha256'])
   self.assertEqual(second,m.build(src,root/'private'))
 def test_export_cannot_write_private_forecasts_inside_public_source(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src,_,_=self.fixture(root)
   with self.assertRaisesRegex(ValueError,'outside the public source'):m.build(src,pathlib.Path(m.__file__).resolve().parents[1]/'data'/'private-leak')
 def test_same_receipt_migrates_old_manual_only_index_metadata(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);src,data,day=self.fixture(root);data['records'][0]['checkpoint']='manual-only';data['records'][0]['execution']={'mode':'manual'};self.save(src,day,data)
   current=m.build(src,root/'private');index_path=root/'private/data/polytherm/index.json';legacy=dict(current);legacy['latestForecastDate']=day;legacy.pop('activeDateLimit');index_path.write_bytes(m.encoded(legacy))
   upgraded=m.build(src,root/'private');self.assertIsNone(upgraded['latestForecastDate']);self.assertEqual(upgraded['activeDateLimit'],31);self.assertEqual(upgraded,m.build(src,root/'private'));self.assertEqual(upgraded['previousSnapshot']['sha256'],current['snapshot']['sha256'])
if __name__=='__main__':unittest.main()
