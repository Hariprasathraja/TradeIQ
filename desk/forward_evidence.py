"""Prospective V5.2 measurements. Reads cash, positions and completed bars only."""
from hashlib import sha256
import json
from statistics import mean
from desk.v51 import HORIZON

PROTOCOL = {
    'checkpoints':[21,63,126,252],
    'min_exits':20,'block_sessions':63,'minimum_etf_wins':3,
    'criteria':'At session 252, require a positive net return, a lead over all three comparisons and an ETF win in at least three of four 63-session periods. Require complete review coverage, 20 stock exits and no account or stock halt.',
    'forecast_horizon':HORIZON,
    'ranking':'Top eight by score versus all 32. Equal weights from next open to close 42, gross, independent of trade eligibility. Only non-overlapping signal dates count.',
    'scope':'Paper simulation. First close reserves only. No automatic promotion to live trading.'
}


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def ledger_digest(s):
    return digest({k:v for k,v in s.items() if k!='observations'})


def start(s,names):
    s['trial']={'rules':s['version'],'opened':s['opened'],'limits':s['limits'].copy(),
                'symbols':list(names),'protocol':json.loads(json.dumps(PROTOCOL))}
    s['trial_id']=digest(s['trial'])


def verify(s):
    trial=s['trial']
    if digest(trial)!=s['trial_id'] or trial['limits']!=s['limits'] or trial['rules']!=s['version']:
        raise ValueError('Paper trial settings or protocol changed.')
    prior=s['trial_id']
    for item in s['observations']:
        if item['prior']!=prior or item['receipt']!=digest({k:v for k,v in item.items() if k!='receipt'}):
            raise ValueError('Paper receipt mismatch. Preserve the database for review.')
        prior=item['receipt']
    if s['observations']:
        last=s['observations'][-1]
        if last['ledger']!=ledger_digest(s):
            raise ValueError('Positions, balances or account history changed.')
        if (s['last']!=last['date'] or len(s['curve'])!=last['session'] or
                s['order']!=last['order'] or s['sat']['pending']!=last['stocks']):
            raise ValueError('Paper journal and current reservations disagree.')
    return prior


def rank_result(s,m):
    # Score an original ranking only after its full target interval has elapsed.
    t=len(s['curve'])-HORIZON
    if t<0 or t%HORIZON:
        return None
    signal=next((x for x in reversed(s['observations']) if x['session']==t),None)
    if not signal:
        return None
    p=m.p
    i=len(p.dates)-1-HORIZON
    if str(p.dates[i].date())!=signal['date']:
        return None
    actual=dict(zip(p.names,map(float,p.c[-1]/p.o[i+1]-1)))
    ranked=signal['ranks']
    top=mean(actual[r['symbol']] for r in ranked[:8])
    all_names=mean(actual.values())
    return dict(signal=signal['date'],entry=str(p.dates[i+1].date()),end=str(p.dates[-1].date()),
                top=100*top,basket=100*all_names,spread=100*(top-all_names),
                mae=100*mean(abs(actual[r['symbol']]-r['forecast']) for r in ranked))


def seal(s,m):
    obs=s['observations'][-1]
    past=s['observations'][:-1]
    sat=s['sat']
    obs.update(date=s['last'],session=len(s['curve']),ledger=ledger_digest(s),prior=past[-1]['receipt'] if past else s['trial_id'],
               core_close=float(m.close[-1]),core_ma=float(m.ma[-1]),regime=m.p.regime(-1),
               weekly=bool(m.model.entry_day[-1]),account_halt=s['halted'],stock_halt=sat['halted'],
               stock_exits=sum(x['action']=='Sell' for x in sat['fills']),
               fees=sum(x['costs'] for x in s['core']['fills']+sat['fills']),
               ranks=[{k:r[k] for k in ['symbol','rank','price','forecast','relative','score','checks']}
                      for r in m.model.scan(len(m.close)-1)])
    obs['rank_result']=rank_result(s,m)
    obs['receipt']=digest(obs)


def assess(s,point):
    cap=s['limits']['capital']
    info=point['liquidation']
    if not info:
        return None
    result={k:100*(info[k]/cap-1) for k in ('total','core_cash','passive','basket')}
    result.update(ai_pp=result['total']-result['core_cash'],etf_pp=result['total']-result['passive'],
                  stocks_pp=result['total']-result['basket'])
    return result


def periods(s):
    plan=s['trial']['protocol']
    points={x['session']:x['liquidation'] for x in s['observations']}
    start={key:s['limits']['capital'] for key in ('total','passive','basket','core_cash')}
    width=plan['block_sessions']
    blocks=[]
    for end in range(width,plan['checkpoints'][-1]+1,width):
        if end>len(s['curve']):
            break
        before=points.get(end-width) if end>width else start
        after=points.get(end)
        if before and after:
            change={key:100*(after[key]/before[key]-1) for key in start}
            blocks.append(dict(first=end-width+1,last=end,**change,beat_etf=change['total']>change['passive']))
    return blocks


def report(s):
    receipt=verify(s)
    obs=s['observations']
    n=len(s['curve'])
    missing=n+1-len(obs)
    latest=obs[-1]
    plan=s['trial']['protocol']
    summary=[]
    for goal in plan['checkpoints']:
        point=next((item for item in obs if item['session']==goal),None)
        status='Pending' if n<goal else 'Missing' if not point else 'Observed'
        summary.append(dict(session=goal,status=status,date=point['date'] if point else None,
                            metrics=assess(s,point) if point else None))
    target=plan['checkpoints'][-1]
    blocks=periods(s)
    wins=sum(x['beat_etf'] for x in blocks)
    verdict='Collecting evidence'
    if n>=target:
        final=next((item for item in obs if item['session']==target),None)
        if not final or sum(x['session']<=target for x in obs)!=target+1:
            verdict='Incomplete coverage'
        elif final['account_halt'] or final['stock_halt']:
            verdict='Halt triggered'
        elif final['stock_exits']<plan['min_exits']:
            verdict='Too few stock exits'
        elif wins<plan['minimum_etf_wins']:
            verdict='ETF consistency check failed'
        else:
            measures=assess(s,final)
            verdict=('Ahead in this sample' if min(measures[k] for k in ('total','etf_pp','stocks_pp','ai_pp'))>0
                     else 'Return check failed')
    return dict(receipt=receipt,sessions=n,missed=missing,observed=len(obs)-1,checkpoints=summary,
                blocks=blocks,etf_wins=wins,
                performance=assess(s,latest),verdict=verdict,fees=latest['fees'],exits=latest['stock_exits'],
                exposure=100*mean(x['exposure'] for x in s['curve']) if n else None,
                drawdown=100*max(x['drawdown'] for x in s['curve']) if n else None,
                cash_days=sum(x['exposure']<1e-8 for x in s['curve']),
                after_halt=n-next((x['session'] for x in obs if x['account_halt']),n),
                rankings=[x['rank_result'] for x in obs if x['rank_result']])
