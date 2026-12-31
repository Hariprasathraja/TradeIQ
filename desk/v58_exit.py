"""Post-study liquidation sensitivity only. Run separately from the saved trial."""
import json
import math
import sys
from unittest.mock import patch
from desk.v58_study import (ROOT, REPORT, MANIFEST, FACTS, SETTINGS, Trial, panels, hashes,
                            digest, exclusive, read_results)
from desk.v56 import CAPITAL, fee

EXIT = ROOT/'reports/v58-exit.json'


def liquidation(trial,symbols,method,setting):
    """Stop new orders on the first of the final five closes and sell with daily capacity."""
    m = trial.m
    start = len(m.dates)-5
    n = len(symbols)
    # Observe the final valuation calls without changing prices, fees, or historical code.
    module = 'desk.v56.fee' if method=='Basket' else 'desk.v58.fee'
    with patch(module,wraps=fee) as observer:
        stats,nav = trial.run(method,253,start+1,setting)
    calls = [c.args for c in observer.call_args_list[-n:]]
    if len(calls)!=n or not all(c[3] and c[1]==m.price['Close'][start,j+1] and
                               c[2]==m.med[start,j+1] for j,c in enumerate(calls)):
        raise ValueError('Terminal holdings cannot be recovered.')
    # Reverse the hypothetical liquidation, then schedule actual constrained sales.
    cash = nav[-1]-sum(c[0]*c[1]-fee(*c) for c in calls)
    if cash < -1e-5:
        raise ValueError('Negative cash after reconstructing the book.')
    units = [c[0] for c in calls]
    orders = []
    for t in range(start,start+5):
        for j,s in enumerate(symbols):
            adv = float(m.med[t,j+1])
            q = min(units[j],math.floor(setting[2]*adv))
            if q:
                px = float(m.price['Close'][t,j+1])
                charge = fee(q,px,adv,True,setting[1],m.region)
                cash += q*px-charge
                units[j] -= q
                orders.append(dict(date=m.dates[t],symbol=s,qty=q,price=px,cost=charge))
    return dict(orders=orders,residual=dict(zip(symbols,units)),net=None if any(units) else cash/CAPITAL-1)


def compute():
    result = read_results()
    if hashes()!=json.loads(MANIFEST.read_text())['hashes']:
        raise ValueError('Input archive mismatch.')
    facts = json.loads(FACTS.read_text())
    out = {}
    for name,m,meta in panels():
        if m is None or not result['panels'][name]['runs'][0]['full']['V58']['over_cap']:
            continue
        t = Trial(m,meta['symbols'],facts)
        out[name] = {method:liquidation(t,meta['symbols'],method,SETTINGS[0])
                     for method in ['V58','Basket','Matched']}
        print(name,[(k,v['net'],v['orders'][-1]['date']) for k,v in out[name].items()])
    return dict(report=digest(REPORT),study='Post-study, base costs, next open. Liquidate from fifth-last close.',panels=out)


if __name__=='__main__':
    data = compute()
    if sys.argv[1:] == ['save']:
        exclusive(EXIT,data)
    elif data!=json.loads(EXIT.read_text()):
        raise ValueError('Exit audit changed.')
