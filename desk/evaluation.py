"""Same decisions as the forward book with fresh capital for every window."""
from dataclasses import asdict
import json
from config import ROOT
from desk.engine import Limits,summary,replay
from desk.service import load

RESULT = ROOT/'reports/decision-v5.json'


def study(p,cfg):
    runs = []
    for count in (252,756,1260):
        if len(p.dates)<count+512:
            continue
        base = replay(p,cfg,count)
        stress = replay(p,cfg,count,2)
        baseline = summary(replay(p,cfg,count,filter_cost=False))
        rows = dict(sessions=count,start=base['curve'][0]['date'],end=base['last'],
                    normal=summary(base),stress=summary(stress),baseline=baseline,curve=base['curve'],fills=base['fills'])
        runs.append(rows)
    if not runs:
        raise ValueError('Need at least 764 sessions to compare.')
    return dict(limits=asdict(cfg),runs=runs,skipped=p.skipped,data_id=p.data_id,rules_id=p.rules_id,
                cleared=len(runs)==3 and all(m['net']>0 and m['excess']>0 and m['closed']>=20 and not m['halted']
                            for x in runs for m in (x['normal'],x['stress'])))


if __name__=='__main__':
    p = load()
    result = study(p,Limits())
    for r in result['runs']:
        print(r['sessions'],r['normal'],r['stress']['net'])
    RESULT.write_text(json.dumps(result,allow_nan=False),encoding='utf8')
