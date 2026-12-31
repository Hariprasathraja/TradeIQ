"""Post-test diagnostic. Hold stock selection off to isolate the ETF timing rules."""
from unittest.mock import patch
import json
from desk import vol_study as s


def evaluate():
    doc=s.check()
    results=json.loads(s.REPORT.read_bytes())
    out={}
    for k,info in results['fresh'].items():
        m,_=s.panel(doc,k)
        w=info['windows']['Full']
        a,b=(int(m.p.dates.get_loc(w[t])) for t in ('first','last'))
        books=w['Staged']['1']['books']
        with patch.object(s.volatility,'select',return_value=[]),patch.object(s.adaptive,'select',return_value=[]):
            timing=s.adaptive.simulate(m,a,b)[0]
            scaled=s.volatility.simulate(m,a,b)[0]
        out[k]=dict(hold=books['Hold ETF'],defense=timing,adjusted_etf=scaled,adjusted_with_stocks=books['Adjusted'])
    return dict(report=s.src.digest(s.REPORT),code=s.src.digest(s.src.ROOT/'desk/vol_diagnostic.py'),results=out)


if __name__=='__main__':
    result=evaluate()
    target=s.REPORT.with_name('volatility-diagnostic.json')
    if target.exists():
        if result!=json.loads(target.read_bytes()):
            raise ValueError('Diagnostic replay differs.')
    else:
        s.src.exclusive(target,result)
    for k,rows in result['results'].items():
        print(k,[(round(r['net']*100,2),round(r['drawdown']*100,2),round(r['fees'])) for r in rows.values()])
