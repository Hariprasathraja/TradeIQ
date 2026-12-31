"""Secondary sensitivity checks. These never alter the registered results."""
from copy import copy
import json
import numpy as np
from desk import adaptive_study as s
from desk.adaptive_inputs import OUTPUT,DIR,FUNDS,END,ROOT,exclusive,digest

REPORT=OUTPUT.with_name('adaptive-checks.json')


def evaluate():
    doc=s.check()
    report=json.loads(OUTPUT.read_bytes())
    checks=dict(source=digest(OUTPUT),code=digest(ROOT/'desk/adaptive_checks.py'),alternates=[],fixed_costs={})
    for key in END:
        m,info=s.panel(doc,key)
        fresh=report['fresh'][key]['windows']
        # Isolate the direct effect of costs without running selection again.
        full=fresh['Full']['Staged']['1']['books']['Adaptive']
        checks['fixed_costs'][key]=full['net']-full['fees']/s.base.CAPITAL
        # All previously unused funds with complete annual bars and the original
        # starting capacity and jump checks qualify. No substitutions or gap fills.
        for year,w in fresh.items():
            if year=='Full' or w['partial']:
                continue
            a,b=[m.p.dates.get_loc(w[k]) for k in ('first','last')]
            dates=m.p.dates[a-1:b+1]
            for sym,f in s.frames(DIR/'Funds.csv.gz').items():
                if sym not in FUNDS or sym in doc['first']:
                    continue
                f=s.old.cleaned(f)
                pre=f.loc[:dates[0]]
                if len(pre)<200 or len(dates.difference(f.index)) or pre.Volume.tail(20).median()*.01*pre.Close.iloc[-1]<10000:
                    continue
                if f.Close.loc[dates].pct_change().abs().max()>.25:
                    continue
                n=copy(m)
                n.close=np.r_[pre.Close.to_numpy()[-a:],f.Close.loc[dates[1:]].to_numpy()]
                if len(n.close)<b+1:
                    n.close=np.r_[np.full(b+1-len(n.close),np.nan),n.close]
                n.op=f.Open.reindex(m.p.dates).to_numpy()
                n.ma=f.Close.rolling(200).mean().reindex(m.p.dates).to_numpy()
                n.liq=f.Volume.rolling(20).median().reindex(m.p.dates).to_numpy()
                if not np.isfinite(n.close[a-126:b+1]).all():
                    raise ValueError('Incomplete trailing peak.')
                results={str(cost):s.window(n,a,b,cost,False)[0] for cost in [1,2]}
                checks['alternates'].append(dict(sample=key,year=year,fund=sym,results=results))
    return checks


if __name__=='__main__':
    out=evaluate()
    if REPORT.exists():
        if out!=json.loads(REPORT.read_bytes()):
            raise ValueError('Audit mismatch.')
    else:
        exclusive(REPORT,out)
    print(out['fixed_costs'])
    for r in out['alternates']:
        for scale,row in r['results'].items():
            print(r['sample'],r['year'],r['fund'],scale,[(n,round(x['net']*100,2),round(x['drawdown']*100,2)) for n,x in row['books'].items()])
