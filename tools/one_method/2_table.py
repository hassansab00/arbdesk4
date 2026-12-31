import glob,gzip,csv,json,pandas as pd,datetime as dt,sys;csv.field_size_limit(10**9)
A=__import__('os').environ['ARCHIVE']+'/data/mirror/'
W={}
for p in glob.glob(A+'fact_checkpoint_outcome/*.gz'):
    for r in csv.DictReader(gzip.open(p,'rt')):
        if r.get('winner_band_id'):W[r['checkpoint_id']]=(r['winner_band_id'],r['settled_at'])
B={}
for p in sorted(glob.glob(A+'bands/*.gz')):
    for r in csv.DictReader(gzip.open(p,'rt')):B[r['band_id']]=r
import pickle
for i,b in pickle.load(open('lab.pkl','rb')).items():
    if i not in B:B[i]={k:('' if b.get(k) is None else str(b.get(k))) for k in('band_label','band_lo','band_hi','open_low','open_high')}
print('bands',len(B),list(next(iter(B.values())).items())[:30])
first={}
for p in glob.glob(A+'prediction_checkpoints/*.gz'):
    for r in csv.DictReader(gzip.open(p,'rt')):
        if not r['top_band_id']:continue
        k=(r['city_key'],r['target_date'],r['checkpoint'])
        if k not in first or r['decided_at']<first[k]['decided_at']:first[k]=r
import collections
print(collections.Counter(k[2] for k in first))
rows=[];sample=1;miss=0
for (c,d,cp),r in first.items():
    if r['checkpoint_id'] not in W or not r['market']:continue
    m=json.loads(r['market']);P=json.loads(r['probs'] or '{}')
    if sample:print(list(m.values())[5],r['city_key']);sample=0
    w,st=W[r['checkpoint_id']]
    for b,x in m.items():
        if b not in B:miss+=1;continue
        rows.append(dict(cp=cp,rmax=r.get('running_max_c'),ck=r['checkpoint_id'],city=c,date=d,at=r['decided_at'],settled=st,band=b,ask=x.get('ask'),bid=x.get('bid'),last=x.get('last'),p=P.get(b),top=b==r['top_band_id'],mtop=b==r['market_top_band_id'],centre=r.get('centre_c'),sigma=r.get('sigma_c'),raw=r.get('raw_forecast_c'),fm=r['forecast_model'],won=int(b==w),**{k:B[b].get(k) for k in('market_id','band_index','band_label','band_lo','band_hi','open_low','open_high') if k in B[b]}))
df=pd.DataFrame(rows)
lo=pd.to_numeric(df.band_lo,errors='coerce').fillna(-999);bi=lo.groupby(df.ck).rank(method='first')-1
old=pd.to_numeric(df.band_index,errors='coerce');print('order check, share equal to stored index',(old==bi)[old.notna()].mean());df['band_index']=old.fillna(bi);print(len(df),df.ck.nunique(),'missing band',miss);print(df.head(3).T);df.to_pickle(S:=sys.argv[1]+'/eve2.pkl')
