"""Post-study start-date sensitivity, without changing any allocation rule."""
import json
import sys
from types import SimpleNamespace
from desk.v62_study import (MANIFEST, REPORT, FACTS, ROOT, digest, hashes, read_results,
                            panels, Diversified, SETTINGS, exclusive)
from desk.v59 import outcome
from desk.v62 import BENCH

OUT = ROOT/'reports/v62-starts.json'


def shifted(m,gold,offset,years,symbols,facts):
    stop = offset+253+252*years
    if offset<0 or stop>len(m.dates):
        raise ValueError('Start date outside panel.')
    window = slice(offset,stop)
    market = SimpleNamespace(region=m.region,dates=m.dates[window],
        price={k:x[window] for k,x in m.price.items()},med=m.med[window])
    return Diversified(market,symbols,facts,gold.iloc[window])


def compute():
    read_results()
    if hashes()!=json.loads(MANIFEST.read_text())['hashes']:
        raise ValueError('Study inputs changed.')
    facts = json.loads(FACTS.read_text())
    result = {}
    for key,m,gold,meta in panels():
        if m is None:
            continue
        rows = []
        years = meta['years']-1
        for offset in range(0,253,21):
            t = shifted(m,gold,offset,years,meta['symbols'],facts)
            for setting in (SETTINGS[0],SETTINGS[2]):
                metrics,_ = t.run(253,len(t.m.dates),setting)
                rows.append(dict(start=t.m.dates[253],end=t.m.dates[-1],execution=setting[0],
                    covered=all(r['covered']>=.75*len(meta['symbols']) for r in t.audit),
                    values={k:{f:metrics[k][f] for f in ('net','dd','feasible')} for k in ['V62',*BENCH]}))
        result[key] = rows
        for execution in ('Open','Close'):
            print(key,execution,[(b,counts(rows,execution,b)) for b in ('ETF','GoldMix','Matched')])
    return dict(report=digest(REPORT),panels=result)


def counts(rows,execution,benchmark):
    sample = [r for r in rows if r['execution']==execution]
    valid = [r for r in sample if r['covered'] and all(r['values'][k]['feasible'] for k in ('V62',benchmark))]
    pairs = [outcome(r['values']['V62'],r['values'][benchmark]) for r in valid]
    return dict(starts=len(sample),invalid=len(sample)-len(valid),higher=sum(x for x,y in pairs),
                lower=sum(y for x,y in pairs),both=sum(x and y for x,y in pairs))


if __name__=='__main__':
    data = compute()
    if sys.argv[1:]==['save']:
        exclusive(OUT,data)
    elif json.loads(OUT.read_text())!=data:
        raise ValueError('Results changed.')
