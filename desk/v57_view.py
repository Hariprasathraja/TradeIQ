"""Read-only V5.7 research view."""
import numpy as np
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v57_study import read_results
from desk.v56_view import SCENARIOS

LABELS = {'V57':'V5.7','V56':'V5.6','Basket':'Hold stocks','ETF':'Hold ETF',
          'Drift':'No risk cuts','Reserve':'80% stocks at entry'}
COLORS = ['#37dcb0','#c5a1fe','#e1b16a','#8babf8']


def periods(rows):
    table = []
    for r in rows:
        row = {'From':r['start'],'To':r['end']}
        for k,label in LABELS.items():
            if isinstance(r[k],dict):
                row[label+' net %'] = round(100*r[k]['net'],2)
                row[label+' DD %'] = round(100*r[k]['dd'],2)
            else:
                row[label+' %'] = round(100*r[k],2)
        table.append(row)
    return pd.DataFrame(table)


def view(chart):
    st.subheader('V5.7 · Recovery and trading costs')
    try:
        data = read_results()
    except (OSError, KeyError, ValueError):
        st.error('The V5.7 study is incomplete or changed. Verify the archive before relying on it.')
        return
    main = {n:p for n,p in data['panels'].items() if p['region']!='AX'}
    available = {n:p for n,p in data['panels'].items() if p['runs']}
    if not data['passed']:
        st.warning('V5.7 failed the consistency test. The V5.2 paper account keeps its original rules.')
    for n,p in data['panels'].items():
        if not p['runs']:
            st.warning(f'{n} excluded. The data did not meet the locked eligibility requirements.')
    if not available:
        return
    st.caption('Four primary historical baskets · The separate US archive uses price returns only. All simulations include estimated trading and exit costs.')
    scenario = st.selectbox('Execution assumptions',range(len(SCENARIOS)),
                            format_func=SCENARIOS.__getitem__,key='v57_scenario')
    full = {n:p['runs'][scenario]['full'] for n,p in main.items() if p['runs']}
    total = len(full)
    wins = sum(a['V57']['net']>a['Basket']['net'] for a in full.values())
    safer = sum(a['V57']['dd']<a['Basket']['dd'] for a in full.values())
    fewer = sum(a['V57']['fills']<a['V56']['fills'] for a in full.values())
    passes = sum(p['passed'] for p in main.values())
    stats([('Higher return',f'{wins} / {total}','Vs holding stocks',''),
           ('Lower drawdown',f'{safer} / {total}','Vs holding stocks',''),
           ('Fewer fills',f'{fewer} / {total}','Vs V5.6',''),
           ('All tests passed',f'{passes} / {len(main)}','Five settings each','')])
    summary = []
    for n,a in full.items():
        row = {'Basket':n}
        for key in ['V57','Basket','ETF','V56']:
            row[LABELS[key]] = f"{a[key]['net']:+.2%}"
            row[LABELS[key]+' DD'] = f"{a[key]['dd']:.2%}"
        summary.append(row)
    st.dataframe(pd.DataFrame(summary),hide_index=True,width='stretch')
    st.caption('Cumulative net returns and maximum drawdown (DD). Compare within rows. A smaller drawdown means less loss from the peak.')
    left,right = st.columns(2)
    name = left.selectbox('Inspect basket',list(available),key='v57_panel')
    length = right.selectbox('Sessions per reset',['63','126','252'],key='v57_length')
    p = available[name]
    r = p['runs'][scenario]
    if p['region']=='AX':
        st.info('Separate US archive · These prices include companies acquired later. Dividends are excluded. This sample does not count toward the main result.')
    dates = p['dates']
    currency = '₹' if p['region']=='IN' else 'USD '
    st.markdown(f"**{name}** · {dates[0]} to {dates[-1]} · {p['etf']} · {currency}100,000 initial cash")
    st.caption(f"V5.7 targeted 70% equity for {p['reduced']} of {len(dates)} sessions. The remaining sessions targeted full exposure.")
    if r['curves']:
        mode = st.radio('Chart',['Cumulative return','Drawdown'],horizontal=True,key='v57_chart')
        lines = []
        for (key,label),color in zip(LABELS.items(),COLORS):
            v = 1 + np.asarray(r['curves'][key])
            if mode=='Drawdown':
                v = v / np.maximum.accumulate(np.maximum(1.,v))
            lines.append((label,100*(v-1),color))
        chart(dates,lines,255)
        st.caption(f'{mode} % · Green V5.7 · Purple V5.6 · Gold hold stocks · Blue hold ETF')
    st.dataframe(pd.DataFrame([{'Approach':LABELS[k],'Net':f"{m['net']:+.2%}",
        'Max drawdown':f"{m['dd']:.2%}",'Estimated costs':f"{currency}{m['fees']:,.2f}",
        'Fills':m['fills'],'Traded / initial capital':f"{m['traded']:.2f}×",
        'Exit over cap':'Yes' if m['over_cap'] else 'No'} for k,m in r['full'].items()]),
        hide_index=True,width='stretch')
    st.caption('Fills and traded value exclude the estimated final sale. Net returns and costs include it. No risk cuts holds the original V5.7 share mix. The 80% comparison starts with equal stock budgets and holds the rest in cash.')
    window = r['windows'][length]
    size = len(window['rows'])
    st.markdown(f"**{size} fresh starts of {length} sessions**")
    st.dataframe(pd.DataFrame([{'V5.7 compared with':LABELS[k],
        'Higher return':f"{v['wins']} / {size}",'Lower drawdown':f"{v['lower']} / {size}",
        'Both goals':f"{v['both']} / {size}"} for k,v in window['counts'].items()]),
        hide_index=True,width='stretch')
    st.caption('Each window begins with fresh cash. For each passive benchmark, V5.7 needs 60% return wins and 50% joint wins at every horizon, plus higher profit and lower drawdown overall.')
    with st.expander('Individual periods and CSV download'):
        df = periods(window['rows'])
        st.dataframe(df,hide_index=True,width='stretch')
        st.download_button('Download periods',df.to_csv(index=False),f'v57-{name}-{length}-{scenario}.csv','text/csv')
    if scenario==0:
        entries = p['recoveries']
        better = sum(x['V57']>x['V56'] for x in entries)
        st.markdown('**After restoring full exposure**')
        if entries:
            st.write(f'V5.7 earned more than V5.6 in {better} of {len(entries)} follow-up periods.')
            st.dataframe(periods(entries),hide_index=True,width='stretch')
            st.caption('First 63 sessions from each restoration signal, measured from the prior close. Incomplete and overlapping periods are excluded. V5.7 determines these dates, so this comparison is descriptive.')
        else:
            st.caption('No complete recovery periods.')
    with st.expander('Checks, stock pairs and assumptions'):
        failed = [k for k,v in r['checks'].items() if not v]
        st.write('Failed checks include '+', '.join(failed)+'.' if failed else 'Passed this setting.')
        for sector,pair in p['sectors'].items():
            st.write(f"**{sector}** · {', '.join(pair)}")
        for key,reason in p['skipped'].items():
            st.caption(f'{key} · {reason}')
        st.write('Start with a 60/40 tilt to the stronger stock in each sector and let shares drift. Cut exposure only after weakness on eight of ten closes. Restore when the ETF meets its 50-day average or 55% of stocks meet their 200-day average.')
        st.caption('Industry groups selected in advance. Historical completeness filters and surviving companies can bias results. Daily adjusted prices approximate fills. India uses modeled delivery charges, the US a USD 1 order proxy. Both include slippage and volume impact. Personal taxes and currency conversion are excluded.')
