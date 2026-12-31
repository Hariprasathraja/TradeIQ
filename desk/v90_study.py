"""Register, run and reproduce V9.0 on closed NSE periods without modifying live accounts."""
import json,sys
from pathlib import Path
import numpy as np
import pandas as pd
from desk import v90_features as f,v90_models as ml,v90_account as book
from desk import index_core,relative_picks
from desk.v90_source import ROOT,DIR,RAW,digest,exclusive,ist_now
from desk.core_inputs import code
from desk.v90_facts import FACTS
from desk.vol_study import WATCH

PLAN=ROOT/'reports/v90-plan.json'
REPORT=ROOT/'reports/v90-results.json'
METHODS=[ml.ENSEMBLE,*ml.MODELS,book.FACTORS,book.OLD,book.FLAT,book.PASSIVE,book.MIX]
WINDOWS={'Full':('2024-01-01','2026-12-30'),'2024':('2024-01-01','2024-12-31'),
         '2025':('2025-01-01','2025-12-31'),'2026 YTD':('2026-01-01','2026-12-30'),
         '2025 onward':('2025-01-01','2026-12-30')}


def signature():
    files=[ROOT/'desk'/('v90_'+k+'.py') for k in ['source','prices','facts','features','models','account','study']]
    files.extend([FACTS,f.prices.CLOSES,f.prices.GOLD,WATCH,f.RECOVERY,ROOT/'desk/vol_study.py',
                  ROOT/'desk/index_core.py',ROOT/'desk/relative_picks.py',ROOT/'desk/v67_feed.py',
                  ROOT/'desk/v52_data.py',ROOT/'desk/adaptive_invested.py'])
    return {**code(),**{str(p.relative_to(ROOT)):digest(p) for p in files}}


def register():
    exclusive(PLAN,dict(stamp=ist_now().isoformat(),files=signature(),universe=f.src.UNIVERSE,
        windows=WINDOWS,weights=f.WEIGHTS,methods=METHODS,
        facts='Original NSE disclosures only. Publication strictly earlier than the signal date. Reject missing or conflicting data. Test both same-issuer legacy IDs and exact ID matches only. Sector-relative earnings yield uses quarter-end share count and actual NSE close.',
        validation='Current 32-stock list, already studied dates. Monthly expanding training, one interval embargo. IC is rank correlation. Ensemble admits models with positive average IC and top-four gross excess above the modeled switch hurdle over the last up to 12 earlier months, minimum four months. No model admitted means no new stocks.',
        portfolio='100000 INR whole units. Target 65% index ETF, up to 20% stocks across four sectors, 10% gold ETF, 5% cash. Unused equity allocation goes to the index. Next open subject to 1% lagged median liquidity on buys. Full sales, 3.5 ATR stop, 42-session cooldown, month-end signal, monthly review. Reinvest excess cash. Final sale costs. No interest or personal taxes.',
        goal='Higher return and smaller maximum fall than NIFTYBEES and passive 85/10/5 with positive return and actual stock buys for full period and every complete year, at normal and double charges. Also report 3pp annualized edge and 20% relative reduction in fall. Need six months independent validation and multiple independent market periods before consideration. No promotion.'))
    print(digest(PLAN))


def check():
    doc=json.loads(PLAN.read_bytes())
    if doc['files']!=signature():
        raise ValueError('Registered study files changed')
    return doc


def metrics(a,b,years):
    return dict(joint=a['net']>max(0,b['net']) and a['dd']<b['dd'] and a['entries']>0,
                annual_edge=(1+a['net'])**(1/years)-(1+b['net'])**(1/years),
                reduction=1-a['dd']/b['dd'] if b['dd'] else None)


def evaluate():
    check()
    m=f.market()
    result=dict(plan=digest(PLAN),cases={},passed=True)
    trades,days,forecast,stock_pairs=[],[],[],[]
    for label,strict in [('Standard',False),('Exact only',True)]:
        screens=f.dataset(m,strict)
        signals,audits=ml.walk(m,screens)
        case=dict(windows={},forecasts=audits,coverage=[],latest=[])
        result['cases'][label]=case
        date=lambda i:str(m.p.dates[i].date())
        for i,(frame,preds,meta) in signals.items():
            if frame.empty:
                continue
            case['coverage'].append(dict(day=date(i),count=len(frame),**meta))
            for row in ml.ranking(signals[i]):
                j=row['j']
                forecast.append(dict(case=label,signal=date(i),name=row['name'],period=row['period'],
                                     published=row['published'],source=row['source'],score=row['score'],
                                     **{k:float(v[jj]) for k,v in preds.items() for jj in [list(frame.j).index(j)]}))
                if i==len(m.close)-1:
                    q,why=book.eligible(row,m,i,100000,1,ml.ENSEMBLE)
                    case['latest'].append(dict(row,reason=why))
        for key,(start,end) in WINDOWS.items():
            a=int(m.p.dates.searchsorted(pd.Timestamp(start)))
            b=int(m.p.dates.searchsorted(pd.Timestamp(end),side='right')-1)
            if a-1 not in signals or m.gaps[a-1]:
                raise ValueError('Invalid first signal')
            duration=((m.p.dates[b]-m.p.dates[a]).days+1)/365.25
            win=dict(first=date(a),last=date(b),sessions=b-a+1,costs={})
            case['windows'][key]=win
            for scale in [1,2]:
                books={}
                for method in METHODS:
                    summary,ledger,curve=book.simulate(m,signals,a,b,method,scale)
                    books[method]=summary
                    if key=='Full':
                        header=dict(case=label,method=method,scale=scale)
                        trades.extend(dict(header,**x) for x in ledger)
                        days.extend(dict(header,**x) for x in curve)
                        active={}
                        for tr in ledger:
                            n=tr['name']
                            if n in (book.GOLD,book.CORE):
                                continue
                            i=m.p.dates.get_loc(tr['day'])
                            if tr['qty']>0:
                                active[n]=dict(name=n,qty=tr['qty'],signal=tr['signal'],entry=tr['price'],
                                               opened=tr['day'],etf_entry=float(m.op[i]))
                            else:
                                at_open=tr['why']=='Monthly exit' or (tr['why']=='Trailing stop' and tr['price']==m.p.o[i,m.p.names.index(n)])
                                pair=relative_picks.comparison(active.pop(n),tr['day'],tr['price'],tr['why'],
                                                               float(m.op[i]),float(m.close[i]),scale,at_open)
                                stock_pairs.append(dict(header,**pair))
                for name,engine in [('Previous quarterly',index_core),('Previous relative',relative_picks)]:
                    old=engine.simulate(m,a,b,scale)[0]
                    books[name]=dict(net=old['net'],dd=old['drawdown'],entries=old['buys'],fees=old['fees'],trades=old['trades'])
                goals={name:metrics(books[ml.ENSEMBLE],books[name],duration) for name in (book.PASSIVE,book.MIX)}
                if key in ('Full','2024','2025') and not all(v['joint'] for v in goals.values()):
                    result['passed']=False
                win['costs'][str(scale)]=dict(books=books,goals=goals)
            print(label,key,[(n,round(x['net']*100,2),round(x['dd']*100,2),x['entries'])
                  for n,x in win['costs']['1']['books'].items() if n in (ml.ENSEMBLE,book.PASSIVE,book.MIX)],flush=True)
    return result,dict(daily=days,trades=trades,forecasts=forecast,pairs=stock_pairs)


def main():
    result,logs=evaluate()
    for k,rows in logs.items():
        path=ROOT/'reports'/('v90-'+k+'.csv')
        content=pd.DataFrame(rows).to_csv(index=False,lineterminator='\n').encode()
        if path.exists():
            if path.read_bytes()!=content:
                raise ValueError('Replay changed '+k)
        else:
            with path.open('xb') as out:
                out.write(content)
        result[k]=digest(path)
    if REPORT.exists():
        if json.loads(REPORT.read_bytes())!=result:
            raise ValueError('Replay changed the results')
        print('Reproduced.')
    else:
        exclusive(REPORT,result)
    print('Historical gate',result['passed'],digest(REPORT))


if __name__=='__main__':
    {'register':register,'run':main}[sys.argv[1]]()
