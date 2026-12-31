"""Post-study sensitivity only. Never imported by the execution path."""
import json
from desk.v52_data import RAW,frames,common,GROUPS
from desk.v52_study import REPORT
from desk.v52 import ETF,Market,review,create,process_day,metrics
from desk.model import Panel

OUT=REPORT.with_name('v52-sensitivity.json')


def diagnostic(m):
    # Only the overall halt changes. The stock sub-account still halts at 10%.
    state=create()
    state['limits']['halt']=.30
    n=len(m.close)
    for i in range(n-1260,n):
        if i<n-1:
            review(m,i-1,state)
        process_day(m,i,state,final=i==n-1)
    return metrics(state)


if __name__=='__main__':
    locked=json.loads(REPORT.read_text(encoding='utf8'))
    data={}
    for file in RAW:
        data.update(frames(file))
    dates,_=common(data)
    results={}
    for name,assets in GROUPS.items():
        m=Market(Panel({n:data[n].loc[dates] for n in assets},assets),data[ETF].loc[dates])
        if m.data_id!=locked['groups'][name]['data']:
            raise ValueError('Unexpected input change.')
        r=diagnostic(m)
        results[name]=r
        print(name,r['total'],r['total_dd'],r['ai_pp'],r['halted'])
    OUT.write_text(json.dumps(results,allow_nan=False,indent=2),encoding='utf8')
