"""V9 research features. Use prices through the decision close and strictly earlier filings."""
import json
import numpy as np
import pandas as pd
from desk import v90_source as src, v90_prices as prices, v90_facts as facts, v67_feed as feed
from desk import vol_study

RECOVERY=feed.DIR/'BhavCopy_NSE_CM_0_0_0_20261218_F_0000.csv.zip'
WEIGHTS=dict(quality=.25,growth=.20,momentum=.20,resilience=.15,value=.10,forecast=.10)
FEATURES=['quality','growth','momentum','resilience','value','roe','debt_ratio','cash_yield','consistency','sales_growth','earnings_growth','ret63','ret126','downside','dip','earnings_yield']


def market():
    m,_=vol_study.watch()
    if list(m.p.names)!=src.SYMBOLS or str(m.p.dates[-1].date())!=src.ASOF:
        raise ValueError('Price panel changed')
    gold=pd.read_csv(prices.GOLD,index_col=0,parse_dates=True)
    if not gold.index.is_unique or not gold.index.is_monotonic_increasing:
        raise ValueError('Gold dates')
    day=pd.Timestamp('2026-12-18')
    if day not in gold.index:
        if src.digest(RECOVERY)!=RECOVERY.with_suffix('.sha256').read_text().strip():
            raise ValueError('Gold receipt')
        row=feed.parse(RECOVERY.read_bytes(),day).loc['GOLDBEES']
        if row.ISIN!='INF204KB17I5' or abs(row.PrvsClsgPric-gold.loc[:day].Close.iloc[-1])>.005:
            raise ValueError('Gold identity or previous close')
        gold.loc[day]=row[feed.FIELDS].to_numpy(float)
    g=gold.reindex(m.p.dates).astype(float)
    valid=g.loc['2020':]
    if (not np.isfinite(valid).all().all() or valid.min().min()<=0 or
        valid.Close.pct_change().abs().max()>.25 or
        (valid.Low>valid[['Open','Close']].min(axis=1)).any() or
        (valid.High<valid[['Open','Close']].max(axis=1)).any()):
        raise ValueError('Gold bars invalid')
    m.gold=g.Close.to_numpy()
    m.gold_open=g.Open.to_numpy()
    m.gold_liq=g.Volume.rolling(20).median().to_numpy()
    return m


def history(records):
    by_name={n:[] for n in src.SYMBOLS}
    for r in records:
        by_name[r['name']].append(r)
    return by_name


def financial(records,day,strict=False):
    # Date comparison deliberately excludes a report even if released intraday today.
    known={}
    for r in sorted(records,key=lambda x:x['published']):
        if r['published'][:10]<day and not (strict and r['issuer_only']):
            known.setdefault(r['end'],r)
    if not known:
        return None
    end=pd.Timestamp(max(known))
    if (pd.Timestamp(day)-end).days>155:
        return None
    q=[known.get(str((end-pd.offsets.QuarterEnd(k)).date())) for k in range(5)]
    if None in q:
        return None
    bal=next((x for x in q[:3] if x['equity'] and x['equity']>0 and x['debt'] is not None and x['debt']>=0),None)
    cf=next((x for x in q if x['operating_cash'] is not None and x['end'].endswith('03-31')),None)
    if not bal or (not cf and not q[0]['bank']):
        return None
    profits=np.array([r['profit'] for r in q[:4]])
    sales=np.array([r['revenue'] for r in q[:4]])
    trailing=float(profits.sum())
    cap=q[0]['cap']
    if any(not .25<=x['cap']/x['revenue']<=500 for x in q):
        return None
    if min(sales)<=0 or not .01<cap/bal['equity']<500 or abs(trailing/cap)>1.:
        return None
    return dict(period=q[0]['end'],published=max(r['published'] for r in q),source=q[0]['url'],
        exact=all(not r['issuer_only'] for r in q),basis=q[0]['basis'],roe=trailing/bal['equity'],
        debt_ratio=bal['debt']/bal['equity'],cash_yield=cf['operating_cash']/bal['equity'] if cf else None,
        consistency=-float(np.std(profits/sales)),sales_growth=sales[0]/q[4]['revenue']-1,
        earnings_growth=(profits[0]-q[4]['profit'])/max(abs(q[4]['profit']),.02*q[4]['revenue']),
        earnings_yield=trailing/cap,bank=q[0]['bank'])


def rank(a):
    return (a.rank(method='average')-.5)/a.count() if a.count() else a*0


def screen(m,h,i,strict=False):
    p=m.p
    day=str(p.dates[i].date())
    rows=[]
    for j,n in enumerate(p.names):
        f=financial(h[n],day,strict)
        if f is None:
            continue
        bars=p.c[i-125:i+1,j]
        rets=bars[1:]/bars[:-1]-1
        rows.append(dict(f,name=n,sector=p.sectors[n],day=day,idx=i,j=j,
                         ret63=p.c[i,j]/p.c[i-63,j]-1,ret126=p.c[i,j]/p.c[i-126,j]-1,
                         downside=np.sqrt(np.mean(np.minimum(0,rets)**2)),dip=p.c[i,j]/bars.max()-1))
    a=pd.DataFrame(rows)
    if len(a)<8:
        return pd.DataFrame()
    a['quality']=(rank(a.roe)+rank(a.consistency)+rank(-a.debt_ratio)+rank(a.cash_yield))/4
    # Bank funding and cash movements are not comparable with industrial borrowings.
    banks=a.bank
    a.loc[banks,'quality']=(rank(a.roe)[banks]+rank(a.consistency)[banks]+rank(-a.loc[banks,'debt_ratio']))/3
    a['growth']=(rank(a.sales_growth)+rank(a.earnings_growth))/2
    a['momentum']=(rank(a.ret63)+rank(a.ret126))/2
    a['resilience']=(rank(-a.downside)+rank(a.dip))/2
    peer=a.groupby('sector').earnings_yield.transform(rank)
    a['value']=(peer+rank(a.earnings_yield))/2
    a['base']=sum(w*a[k] for k,w in WEIGHTS.items() if k!='forecast')
    return a


def dataset(m,strict=False):
    h=history(json.loads(facts.FACTS.read_bytes())['accepted'])
    dates=m.p.dates
    points=np.r_[np.flatnonzero(dates.month[1:]!=dates.month[:-1]),len(dates)-1]
    return {int(i):screen(m,h,int(i),strict) for i in points if dates[i]>=pd.Timestamp('2021-05-01')}
