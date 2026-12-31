"""Audit underinvestment in the registered passive purchases without reranking stocks."""
from copy import copy
from math import floor
import json
import numpy as np
from desk import core_study as study,core_inputs as data,core_stock as e

REPORT=data.OUTPUT.with_name('core-stock-audit.json')


def staged(m,a,b,mode,scale):
    """Keep trying each unspent passive sleeve on later opens under the original daily cap."""
    w={'Hold ETF':1.,'Hold stocks':0.,'Hold 70/30':.7}[mode]
    p=m.p
    names=[e.CORE]+p.names
    cash=np.array([w*e.CAPITAL]+[(1-w)*e.CAPITAL/len(p.names)]*len(p.names))
    qty=np.zeros(len(cash))
    pending=cash>0
    values=[e.CAPITAL]
    fees=0.
    days=0
    for i in range(a,b+1):
        op=np.r_[m.op[i],p.o[i]]
        close=np.r_[m.close[i],p.c[i]]
        limits=np.floor(.01*np.r_[m.liq[i-1],p.liquidity[i-1]/p.c[i-1]])
        if pending.any() and not m.gaps[i-1]:
            for j in np.flatnonzero(pending):
                unit=op[j]+e.fee(names[j],op[j],False,scale)
                wanted=floor(cash[j]/unit)
                n=min(wanted,int(limits[j]))
                if n:
                    charge=e.fee(names[j],op[j]*n,False,scale)
                    fees+=charge
                    cash[j]-=n*op[j]+charge
                    qty[j]+=n
                    days=i-a+1
                pending[j]=n<wanted
        if min(cash)<-.0001:
            raise ValueError('Unfunded passive sleeve.')
        value=cash.sum()+qty@close
        if i==b:
            exit_cost=sum(e.fee(n,q*px,True,scale) for n,q,px in zip(names,qty,close))
            value-=exit_cost
            fees+=exit_cost
        values.append(value)
    return dict(net=float(value/e.CAPITAL-1),drawdown=float(max(1-values/np.maximum.accumulate(values))),
                fees=float(fees),funding_days=days,idle=float(cash.sum()))


def unrestricted(m):
    # Change execution capacity only. Signals still reference the original volume data.
    n=copy(m)
    n.p=copy(m.p)
    n.liq=np.full(len(m.close),1e15)
    n.p.liquidity=np.full_like(m.p.liquidity,1e15)
    return n


def evaluate():
    doc=study.check()
    registered=json.loads(data.OUTPUT.read_bytes())
    if registered['evaluator']!=data.digest(data.ROOT/'desk/core_study.py'):
        raise ValueError('The registered evaluation changed.')
    results={}
    for label,info in registered['panels'].items():
        m,_=study.panel(doc,label)
        if m is None:
            continue
        uncapped=unrestricted(m)
        results[label]={}
        for key,w in info['windows'].items():
            if 'reason' in w:
                continue
            a,b=[m.p.dates.get_loc(w[k]) for k in ('first','last')]
            results[label][key]={}
            for scale in (1,2):
                passive={mode:staged(m,a,b,mode,scale) for mode in e.MODES[1:]}
                capped={'Hybrid':w[str(scale)]['books']['Hybrid'],**passive}
                free={mode:e.run(uncapped,a,b,mode,scale)[0] for mode in e.MODES}
                results[label][key][str(scale)]={kind:dict(books=runs,goals=study.comparison(runs))
                    for kind,runs in [('Staged',capped),('Uncapped',free)]}
    return dict(code=data.digest(data.ROOT/'desk/core_audit.py'),registered=data.digest(data.OUTPUT),panels=results)


if __name__=='__main__':
    result=evaluate()
    if REPORT.exists():
        if result!=json.loads(REPORT.read_bytes()):
            raise ValueError('Different audit results.')
        print('Reproduced audit.')
    else:
        data.exclusive(REPORT,result)
    for label,runs in result['panels'].items():
        for k,x in runs['Full']['1'].items():
            print(label,k,[(round(r['net']*100,2),round(r['drawdown']*100,2),r.get('funding_days')) for r in x['books'].values()])
