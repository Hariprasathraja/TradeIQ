"""Descriptive stress diagnostics. No fitting or strategy changes."""
import pandas as pd
from desk import v80 as e


def rolling(group,capital,book):
    """Month-end trailing 12-month performance of an already invested account."""
    def series(label):
        daily=group[label]['curve']
        nav=pd.Series([v[1] for v in daily],index=pd.to_datetime([v[0] for v in daily]))
        start=nav.index[0].to_period('M')-1
        data=nav.groupby(nav.index.to_period('M')).last()
        if len(data)!=len(pd.period_range(start+1,data.index[-1],freq='M')):
            raise ValueError('Missing calendar month.')
        data.loc[start]=capital
        return data.sort_index().pct_change(12,fill_method=None).iloc[12:]
    a,b=series(book),series(e.HOLD)
    if not a.index.equals(b.index):
        raise ValueError('Mismatched benchmark dates.')
    return pd.DataFrame({'Ending month':a.index.astype(str),'Net %':100*a.values,
        'Hold %':100*b.values,'Gap (pp)':100*(a-b).values,'Profitable':a.values>0,
        'Ahead':a.values>b.values})


def records(panels,names,mode,book=e.MODEL,control=e.HOLD):
    rows=[]
    for name in names:
        p=panels[name]
        _,first,last,_=e.PANELS[name]
        for start in range(first,last,2):
            base={'ETF':name,'Period':f'{start}–{start+1}'}
            if 'error' in p:
                rows.append(dict(base,Valid=False,Reason=p['error'],Profitable=False,
                                 Ahead=False,Safer=False,Passed=False))
                continue
            group=p['scenarios'][mode]['windows'][str(start)]
            a,b=group[book],group[control]
            score=e.verdict({e.MODEL:a,e.HOLD:b})
            row=dict(base,Valid=score['valid'],Reason='' if score['valid'] else 'Execution constraints',
                     Profitable=score['profit'],Ahead=score['ahead'],Safer=score['safer'],Passed=score['passed'])
            if score['valid']:
                row.update({'Net %':100*a['net'],'Control %':100*b['net'],
                    'Drawdown %':100*a['dd'],'Control drawdown %':100*b['dd'],
                    'Gap (pp)':100*(a['net']-b['net']),'Costs':a['fees'],'Fills':a['trades']})
            rows.append(row)
    return pd.DataFrame(rows)


def scoreboard(panels,names,mode):
    rows=[]
    for book in (e.MODEL,e.SLOW,e.MATCH,e.MIX,e.OLD):
        a=records(panels,names,mode,book)
        rows.append({'Portfolio':book,'Planned':len(a),'Valid':int(a.Valid.sum()),
            'Profitable':int(a.Profitable.sum()),'Beat ETF':int(a.Ahead.sum()),
            'Lower drawdown':int(a.Safer.sum()),'All three':int(a.Passed.sum())})
    return pd.DataFrame(rows)
