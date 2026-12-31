"""Read-only V7.3 decision, cost and stress comparisons."""
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk import v73 as study, v73_extra as extra
from desk.v73 import LABELS, summary
from desk.v70_view import SCENARIOS, COLORS, metric, forward, gap_view
from desk.v71_view import pp

SAMPLES = {'Primary':'Original · 252 sessions','Archive':'Archive checks · 252 sessions',
           'Crash':'2020 crash · separate test','Full':'Original · 504 sessions',
           'Second':'Original · second year'}
NOTES = {
    'Primary':'15 planned baskets across five historical entry dates. Only the unchanged provider data count here.',
    'Archive':'Supplementary replay. Exchange checks restore five V7.3 portfolios and two liquidity controls. The original results remain fixed.',
    'Crash':'Two baskets from a separate lower-turnover screen. Includes archive checks. Both share the same 2020 crash.',
    'Full':'Four entry dates with two years of history. No archive repairs or reranking.',
    'Second':'A fresh ranking at the start of the second year. These observations overlap the two-year test.'}


def groups(panels,repairs):
    main = study.subset(panels)
    crash = study.subset(panels,crash=True)
    def expanded(w):
        return {k:repairs.get(k,v) for k,v in w.items()}
    return dict(Primary=main,Archive=expanded(main),Crash=expanded(crash),
                Full=study.subset(panels,'Full'),Second=study.subset(panels,'Second'))


def export(windows):
    rows = []
    for k,x in windows.items():
        for i,run in enumerate(x['runs']):
            for model,r in run['full'].items():
                rows.append(dict(basket=k,execution=SCENARIOS[i],model=LABELS[model],
                    signal=x['signal'],entry=x['entry'],end=x['end'],stress=x['stress'],
                    peak=x['peak'],trough=x['trough'],index_decline=x['decline'],
                    picks=' | '.join(x['selected'].get(model,[])),issues=str(x['issues']),**r))
    return pd.DataFrame(rows).to_csv(index=False)


def pct(n):
    return '—' if n is None else f'{n:+.2%}'


def year_rows(windows,i,b):
    rows = []
    for y in sorted({k[:4] for k in windows}):
        batch = [x for k,x in windows.items() if k.startswith(y)]
        pairs = [x['runs'][i]['full'] for x in batch if all(
            x['runs'][i]['full'][key]['feasible'] for key in ['Trend',b])]
        def mean(key,field):
            return pct(sum(r[key][field] for r in pairs)/len(pairs)) if pairs else '—'
        x = batch[0]
        rows.append({'Roster':y,'Valid':f'{len(pairs)} / {len(batch)}',
            'V7.3 net':mean('Trend','net'),'Control net':mean(b,'net'),
            'Peak':x['peak'],'Trough':x['trough'],'Index move':pct(-x['decline']),
            'V7.3 move':mean('Trend','episode'),'Control move':mean(b,'episode')})
    return rows


def inspect(chart,windows,i,b):
    left,right = st.columns(2)
    keys = sorted(windows,key=lambda k:not windows[k]['runs'][i]['full']['Trend']['feasible'])
    k = left.selectbox('Inspect a basket',keys,key='v73_inspect')
    mode = right.radio('Chart',['Drawdown','Net return'],horizontal=True,key='v73_chart')
    x = windows[k]
    run = x['runs'][i]
    st.caption(f"Decision {x['signal']} · Trading window {x['entry']} to {x['end']} · Values in percent")
    def line(path):
        v = pd.Series([1.,*[1+z for z in path]])
        return (100*(v/v.cummax()-1 if mode=='Drawdown' else v-1)).tolist()
    series = [(LABELS[m],line(run['curves'][m]),color) for m,color in
              zip(dict.fromkeys(['Trend',b,'Matched','ETF','Liquid']),COLORS) if m in run['curves']]
    if series:
        chart([x['signal'],*x['dates']],series)
    if x['issues']:
        st.info('The signal is unavailable. '+', '.join(f'{s} — {v}' for s,v in x['issues'].items()))
        return
    selected = x['selected']['Trend']
    n = len(selected)
    st.markdown(f'**Targets**  ·  {70-4*n}% NIFTYBEES  ·  30% GOLDBEES  ·  {4*n}% stocks')
    st.caption('Each selected stock has a 4% target. Share rounding or partial fills can leave cash. With no eligible stocks the portfolio exactly tracks the 70/30 control.')
    for m,msg in x['errors'].items():
        st.warning(LABELS[m]+' unavailable · '+msg)
    st.dataframe([{'Strategy':LABELS[m],'Net / max drawdown':metric(r),
        'Worst day':pct(r.get('worst1')),'Worst 21 sessions':pct(r.get('worst21')),
        'Peak to trough':pct(r.get('episode')),'Charges and impact ₹':round(r['fees'],2) if r['feasible'] else None,
        'Stocks filled':r.get('filled')} for m,r in run['full'].items()],hide_index=True,width='stretch')
    with st.expander('Why the strategy chose these stocks'):
        st.caption(f"Minimum 20-session median traded value ₹1 crore. Momentum must exceed {x['hurdle']:.2%}. Rank combines momentum with downside volatility and drawdown.")
        rows = []
        for row in x['audit']:
            status = ('Selected' if row['symbol'] in selected else 'Low liquidity' if row['turnover']<1e7
                      else 'Momentum too low' if row['momentum']<=x['hurdle'] else 'Outside top five')
            rows.append({'Symbol':row['symbol'],'Score':round(row['score'],3),
                'Momentum':pct(row['momentum']),'Median ₹ crore':round(row['turnover']/1e7,2),'Decision':status})
        st.dataframe(rows,hide_index=True,width='stretch')


def view(chart,w,other):
    st.subheader('V7.3 · Liquidity, momentum and downside risk')
    try:
        doc = study.read()
        repairs = extra.read()['windows']
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Cannot verify V7.3 study. {exc}')
        return
    if not doc['passed']:
        st.warning('Research only. The strategy missed the consistency requirements. Paper targets remain unchanged.')
    st.caption('The V7.2 liquidity and momentum rule was fixed before retrieving stock returns. The new baskets share previously studied market periods and ETF prices.')
    left,right = st.columns(2)
    key = left.selectbox('Evidence',list(SAMPLES),format_func=SAMPLES.get,key='v73_sample')
    b = right.selectbox('Compare with',['Matched','ETF','Liquid'],format_func=LABELS.get,key='v73_bench')
    i = st.radio('Execution assumptions',range(4),format_func=SCENARIOS.__getitem__,horizontal=True,key='v73_cost')
    windows = groups(doc['panels'],repairs)[key]
    c = summary(windows,i,b)
    n = c['total']
    stats([('Valid comparisons',f"{n-c['invalid']} / {n}",'Scheduled baskets','')]+[
        (label,f"{c[field]} / {n}",LABELS[b],'') for label,field in
        [('Higher return','higher'),('Lower drawdown','lower'),('Both improved','both')]])
    st.caption(NOTES[key])
    st.caption(f"Median net gap {pp(c['net'])} pp · Drawdown saved {pp(c['saved'])} pp · {c['invalid']} invalid · {c['tied']} tied. Missing pairs and ties count as misses. Medians use valid pairs.")
    st.markdown('**Market declines**')
    st.write(f"V7.3 did better than {LABELS[b]} during {c['protected']} of {c['stress']} valid basket comparisons where NIFTYBEES fell at least 10%.")
    st.caption('Each row groups baskets with a shared market window. Net columns average full-period returns. Move columns measure returns during the largest NIFTYBEES decline, using identical dates. These dates were identified after trading.')
    st.dataframe(year_rows(windows,i,b),hide_index=True,width='stretch')
    inspect(chart,windows,i,b)
    with st.expander('All baskets and cost sensitivity',expanded=True):
        st.caption('Cumulative return after modeled costs / maximum drawdown. Each basket starts at ₹1 lakh. The liquidity control ranks the same stocks without requiring momentum above the index and zero.')
        st.dataframe([{'Basket':k,**{LABELS[m]:metric(x['runs'][i]['full'][m]) for m in LABELS}}
                      for k,x in windows.items()],hide_index=True,width='stretch')
        st.dataframe([{'Execution':label,'Valid':n-r['invalid'],'Higher return':r['higher'],
            'Lower drawdown':r['lower'],'Both':r['both'],'Median net gap (pp)':pp(r['net']),
            'Drawdown saved (pp)':pp(r['saved'])} for j,label in enumerate(SCENARIOS)
            for r in [summary(windows,j,b)]],hide_index=True,width='stretch')
    with st.expander('Rules, archive checks and downloads'):
        st.caption('All 15 primary baskets must have valid positive outcomes in all four settings. Each ETF comparison requires 60% return wins and 50% joint wins. Historical execution includes volume caps, slippage, estimated charges, impact and liquidation. ETF costs are approximate. Personal tax and exact brokerage are excluded.')
        st.caption('Archive checks use dated exchange quotes, volume, previous closes, dividends and security IDs. The screen uses prior listing history and a ₹2 crore June turnover threshold. The separate crash test uses ₹1 crore. Neither repaired results nor crash tests can qualify the strategy.')
        st.download_button('Export this sample',export(windows),'v73-'+key+'.csv','text/csv')
        for title,p in [('Study plan',study.PLAN),('Original results',study.OUT),('Supplementary results',extra.OUT)]:
            st.download_button(title,p.read_bytes(),p.name,'application/json')
    st.divider()
    st.caption('Forward monitoring continues with V7.0. V7.3 has no live positions or separate paper fills.')
    try:
        forward(chart)
        gap_view(w,other)
    except (KeyError,ValueError,OSError) as exc:
        st.error(f'Cannot verify paper evidence. {exc}')
