"""Post-study start-date sensitivity. Overlapping windows are descriptive only."""
import json
import sys
import statistics
from desk.v53_study import RESULT,checksum
from desk.v53_replication import inputs,YEARS

OUT=RESULT.with_name('v53-windows.json')


def roll(study,years,length):
    end=len(study.c)
    start=end-years*252
    rows=[]
    for a in range(start,end-length+1,21):
        run={k:study.run(k,a,a+length) for k in ['Equity','Static','Rotation']}
        r,e,s=run['Rotation'],run['Equity'],run['Static']
        rows.append(dict(start=r['start'],end=r['end'],rotation=r['net'],equity=e['net'],static=s['net'],
                         excess=r['net']-e['net'],risk_saved=e['dd']-r['dd'],static_gap=r['net']-s['net']))
    return dict(sessions=length,count=len(rows),wins=sum(x['excess']>0 for x in rows),
                static_wins=sum(x['static_gap']>0 for x in rows),
                lower_dd=sum(x['risk_saved']>0 for x in rows),
                joint=sum(x['excess']>0 and x['risk_saved']>0 for x in rows),
                median=statistics.median(x['excess'] for x in rows),
                worst=min(x['excess'] for x in rows),rows=rows)


def build():
    result=json.loads(RESULT.read_text(encoding='utf8'))
    groups={}
    for label,years in YEARS.items():
        s,qa=inputs(label)
        if result['groups'][label]['qa']!=qa:
            raise ValueError('Input archive differs.')
        groups[label]=[roll(s,years,n) for n in (252,756,1260) if n<years*252]
        print(label, [{k:round(v,2) for k,v in item.items() if k!='rows'} for item in groups[label]])
    return dict(archive=checksum(RESULT),groups=groups)


if __name__=='__main__':
    result=build()
    if sys.argv[1]=='verify':
        if result!=json.loads(OUT.read_text(encoding='utf8')):
            raise ValueError('Window results differ.')
    elif sys.argv[1]=='study':
        with OUT.open('x',encoding='utf8') as f:
            json.dump(result,f,allow_nan=False)
    else:
        raise ValueError('Use study or verify.')
