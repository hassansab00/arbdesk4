import pandas as pd,numpy as np,sys,warnings;warnings.filterwarnings('ignore')
from scipy.optimize import minimize
S='./'
d=pd.read_pickle(S+'eve2.pkl');CP=sys.argv[1] if len(sys.argv)>1 else 'd1_eve'
d=d[(d.cp==CP)&(d.city!='wellington')].copy()
for c in('ask','bid','last','p','centre','sigma','raw','band_lo','band_hi','band_index','rmax'):d[c]=pd.to_numeric(d[c],errors='coerce')
d['bid']=d.bid.fillna(0);d['ask']=d.ask.fillna(1)
d['mid']=((d.bid+d.ask)/2).clip(.0005,.9995);g=d.groupby('ck')
d['q']=d.mid/g.mid.transform('sum');d['p']=d.p.fillna(0).clip(5e-4,.9995)
d=d[(g.mid.transform('sum').between(.8,1.4))&(g.won.transform('sum')==1)].copy();g=d.groupby('ck')
lg=lambda x:np.log(x/(1-x));d['q']=d.q.clip(5e-4,.9995)
d['mi']=(d.q*d.band_index).groupby(d.ck).transform('sum');d['pi']=(d.p*d.band_index).groupby(d.ck).transform('sum')
d['wi']=(d.won*d.band_index).groupby(d.ck).transform('sum')
d['z']=d.band_index-d.mi;d['gap']=(d.pi-d.mi).clip(-2,2)
d['date']=pd.to_datetime(d.date)
# city's past market error & model error (index units), known results only (dates at least 2 days earlier)
e=d.drop_duplicates('ck')[['ck','city','date','mi','pi','wi']].sort_values('date');e['me']=(e.wi-e.mi).clip(-3,3);e['pe']=(e.wi-e.pi).clip(-3,3)
out=[]
for c,x in e.groupby('city'):
    x=x.set_index('date')
    for t,r in x.iterrows():
        h=x[x.index<=t-pd.Timedelta(days=2)]
        n=len(h);l=h[-7:]
        out.append((r.ck,h.me.sum()/(n+20),l.me.sum()/(len(l)+7),h.pe.sum()/(n+20),l.pe.sum()/(len(l)+7),(h.me.abs().sum()+20*.8)/(n+20)))
d=d.merge(pd.DataFrame(out,columns=['ck','cm','cm7','cp_','cp7','cabs']),on='ck')
d['L']=lg(d.q);d['LP']=lg(d.p)
z=d.z.clip(-3,3)
F={'bias':1+0*z,'L':d.L,'dLP':(d.LP-d.L).clip(-3,3),'z2':-z**2,'gz':d.gap*z,'cm':d.cm*z,'cm7':d.cm7*z,'cp':d.cp_*z,'cp7':d.cp7*z,'abs':(d.cabs-.8)*z**2,'top':d.top.astype(float),'mtop':d.mtop.astype(float),'z':z}
X=pd.DataFrame(F).astype(float);cols=list(X)
def fit(Xa,y,off,l2):
    mu=Xa.mean(0);sd=Xa.std(0)+1e-9;mu[0]=0;sd[0]=1;A=(Xa-mu)/sd
    def f(w):
        s=off+A@w;p=1/(1+np.exp(-s));return -(y*np.log(p+1e-12)+(1-y)*np.log(1-p+1e-12)).sum()+l2*(w**2).sum(),A.T@(p-y)+2*l2*w
    r=minimize(f,np.zeros(A.shape[1]),jac=True,method='L-BFGS-B').x;return r,mu,sd
sets={'market tempered':['bias'],'+our model':['bias','dLP','gz','top','z2'],'+city record':['bias','dLP','gz','top','z2','cm','cm7','cp','cp7','abs','z']}
dates=sorted(d.date.unique());start=pd.Timestamp('2026-10-25')
weeks=pd.date_range(start,max(dates),freq='7D')
for k,cs in sets.items():d['P_'+k]=np.nan
for w in weeks:
    tr=(d.date<w-pd.Timedelta(days=1)).values;te=((d.date>=w)&(d.date<w+pd.Timedelta(days=7))).values
    for k,cs in sets.items():
        XX=X[cs+['L']].values;r,mu,sd=fit(XX[tr],d.won.values[tr],d.L.values[tr],20)
        s=d.L.values[te]+((XX[te]-mu)/sd)@r;d.loc[te,'P_'+k]=1/(1+np.exp(-s))
t=d[d['P_market tempered'].notna()].copy()
def ll(p):
    p=p/p.groupby(t.ck).transform('sum');return -np.log(p[t.won==1].clip(1e-6)).set_axis(t.date[t.won==1])
base=ll(t.q);print(CP,'calls',t.ck.nunique(),'market',round(base.mean(),4),'our model',round(ll(t.p).mean(),4))
rng=np.random.default_rng(1)
def ci(v,days):
    a=pd.DataFrame({'v':np.asarray(v),'d':np.asarray(days)}).groupby('d').v.agg(['sum','count']).values
    b=[(lambda s:s[:,0].sum()/s[:,1].sum())(a[rng.integers(0,len(a),len(a))]) for _ in range(2000)];return np.quantile(b,[.05,.95])
for k in sets:
    x=ll(t['P_'+k]);dl=(x.values-base.values);print(f'  {k}: {x.mean():.4f} diff {dl.mean():+.4f}',ci(dl,base.index).round(4))
fee=lambda a:a+.05*a*(1-a)
Y=[]
for k in sets:
    P=t['P_'+k]
    y=pd.DataFrame({'date':t.date,'ck':t.ck,'city':t.city,'b':t.band_label,'side':'YES','P':P,'c':fee(t.ask),'w':t.won})
    n=pd.DataFrame({'date':t.date,'ck':t.ck,'city':t.city,'b':t.band_label,'side':'NO','P':1-P,'c':fee(1-t.bid),'w':1-t.won});a=pd.concat([y,n]);a['m']=k;Y.append(a)
Y=pd.concat(Y);Y=Y[(Y.c>.02)&(Y.c<.995)];Y['e']=Y.P-Y.c;Y.to_pickle(S+f'bets2_{CP}.pkl')


at=d.drop_duplicates('ck').set_index('ck')['at']
Y['at']=Y.ck.map(at);Y['hr']=Y['at'].str[:13]
base0=Y[(Y.m=='+our model')]
def show(nm,a):
    v=a.w-a.c;l,h=ci(v,a.date);x=a[a.date>='2026-12-22'];print(f"{nm}: {int(a.w.sum())}/{len(a)} {a.w.mean():.0%} cost {a.c.mean():.3f} {100*v.mean():+.1f}c ({100*l:+.1f}..{100*h:+.1f}) days {a.date.nunique()} | exam {int(x.w.sum())}/{len(x)} {100*(x.w-x.c).mean():+.1f}c")
def seq(Y,th=.01,lo=.5,hi=.9,cap=5):
    a=Y[Y.c.between(lo,hi)&(Y.e>=th)].sort_values('e',ascending=False).drop_duplicates('ck')
    return a.sort_values(['date','hr','e'],ascending=[1,1,0]).groupby('date').head(cap)
print('all dates scored',t.date.nunique(),'gap', sorted(set(pd.date_range(t.date.min(),t.date.max()))-set(t.date))[:20])
show('live order',seq(base0))
for s in(.005,.01,.02):
    z=seq(base0).copy();z['c']+=s;show(f'pay {100*s}c more after choosing',z)
z=base0.copy();z['c']+=.01;z['e']-=.01;show('1c worse and rechecked',seq(z))
for th in(0,.005,.015,.02):show(f'edge {th}',seq(base0,th))
for a_,b_ in((.55,.9),(.6,.9),(.5,.85),(.4,.9)):show(f'price {a_}-{b_}',seq(base0,.01,a_,b_))
for s in('YES','NO'):show(s,seq(base0)[lambda q:q.side==s])
A=seq(base0);A['mo']=A.date.dt.strftime('%m');print(A.groupby('mo').agg(n=('w','size'),w=('w','sum'),ev=('c',lambda c:100*(A.w[c.index]-c).mean())))
print('worst by date pnl/share', (A.w-A.c).groupby(A.date).sum().sort_values().head(4).to_dict(),'losing days',((A.w-A.c).groupby(A.date).sum()<0).sum(),'of',A.date.nunique())
A.to_pickle('picks.pkl')
