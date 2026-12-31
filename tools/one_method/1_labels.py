import glob,gzip,re,json,os,pickle
from concurrent.futures import ProcessPoolExecutor as E
R=__import__('os').environ['ARCHIVE']+'/data/original_sides/history/'
def f(p):
    x=gzip.open(p,'rt').read().replace('\\"','"').replace('\\\\u00b0','°').replace('\\u00b0','°').replace('\\\\"','"');o={}
    for m in re.finditer(r'\{"band_hi": [^{}]*?"band_label": "[^"]*"[^{}]*?\}',x):
        try:b=json.loads(m[0]);o[b['band_id']]=b
        except Exception:pass
    return o
if __name__=='__main__':
    o={}
    with E(3) as p:
        for r in p.map(f,glob.glob(R+'*.gz')):o.update(r)
    print(len(o));pickle.dump(o,open('lab.pkl','wb'))
