"""Read-only V5.9 results and execution details."""
import json
import numpy as np
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_view import SCENARIOS
from desk.v59 import LABELS, CORE, outcome
from desk.v59_study import read_results, REPORT, digest
from desk.v59_starts import OUT

COLORS = ['#37dcb0','#8babf8','#e1b16a','#c5a1fe']


def percent(x):
    return 'Incomplete' if x is None else f'{x:.2%}'


def positions(panel,run,name,scenario):
    main = run['full']['V59']
    dates = panel['dates']
    with st.expander('Annual selections, simulated shares and financial sources'):
        annual = {dates[r['day']-253]:r for r in main['reviews']}
        day = st.selectbox('Annual execution date',list(annual),key='v59_day')
        review = annual[day]
        audit = next(a for a in panel['audit'] if a['execution']==day)
        currency = '₹' if panel['region']=='IN' else 'USD '
        st.caption(f"Signal on {audit['signal']} · {audit['covered']} of {len(audit['stocks'])} financial records available · Stock budget cash after fills {currency}{review['cash']:,.2f}")
        sectors = {s:g for g,pair in panel['sectors'].items() for s in pair}
        rows = []
        for j,s in enumerate(audit['stocks']):
            rows.append({'Stock':s['symbol'],'Sector':sectors[s['symbol']],
                'Score':round(s['score'],3),'Top score':'Yes' if s['preferred'] else 'No',
                'Target in stock budget':percent(review['weights'][j]),'Units':review['shares'][j],
                'Change':review['changes'][j],'Financial basis':s['basis'],'Period end':s['end'],
                'Eligible after':s['available'],'Source':s['source'],'SEC accession':s['accession'],
                'SEC income field':(s['tags'] or {}).get('profit'),
                'SEC cash flow field':(s['tags'] or {}).get('cashflow')})
        table = pd.DataFrame(rows)
        st.dataframe(table,hide_index=True,width='stretch',
                     column_config={'Source':st.column_config.LinkColumn(display_text='Source')})
        st.caption('Targets refer to the stock budget. Each sector tries the higher score first, then its peer if the first choice is unaffordable or exceeds the purchase limit. Orders are simulated in whole adjusted shares.')
        st.download_button('Download annual positions',table.to_csv(index=False),
                           f'v59-{name}-{scenario}-{day}-stocks.csv','text/csv')
    with st.expander('Stock sales in the final five sessions'):
        exits = [{'Date':dates[t-253],'Stock':panel['symbols'][j],'Shares sold':-q,
                  'Daily limit':limit} for t,j,q,limit in main['exits']]
        if exits:
            st.dataframe(pd.DataFrame(exits),hide_index=True,width='stretch')
        st.caption('The simulator sells early only when the remaining sessions might lack capacity at the current limit. Any unsold balance invalidates the result.')


def start_dates(name,when):
    if not OUT.exists():
        return
    try:
        extra = json.loads(OUT.read_text())
        if extra['report']!=digest(REPORT):
            return
        runs = extra['panels'][name][when]
    except (KeyError,OSError,ValueError,TypeError):
        return
    with st.expander('How much did the start date matter?'):
        rows = []
        for r in runs:
            values = r['metrics']
            row = {'From':r['start'],'To':r['end']}
            for key,x in values.items():
                row[LABELS[key]] = percent(x['net'])
                row[LABELS[key]+' DD'] = percent(x['dd'])
            row['Both vs ETF'] = 'Yes' if all(outcome(values['V59'],values['ETF'])) else 'No'
            rows.append(row)
        st.caption('Separate follow-up at base costs. These overlapping tests start 63 sessions apart and each lasts one year less than the main study. They reuse the same data and do not change the verdict.')
        st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')


def view(chart):
    st.subheader('V5.9 · Index and stock selection')
    try:
        d = read_results()
    except (OSError,ValueError,KeyError):
        st.error('Study archive unavailable or changed. Verify the saved V5.9 evidence.')
        return
    available = {n:p for n,p in d['panels'].items() if p['runs']}
    if not d['passed']:
        st.warning('V5.9 failed the consistency test. V5.2 continues to run the paper account.')
    if not available:
        return
    st.caption(f'{CORE:.0%} index ETF and {1-CORE:.0%} annual stock selection at entry · Separate budgets · No defensive selling · Historical simulations after modeled costs')
    scenario = st.selectbox('Execution assumptions',range(len(SCENARIOS)),format_func=SCENARIOS.__getitem__,key='v59_scenario')
    full = {n:p['runs'][scenario]['full'] for n,p in available.items()}
    total = len(full)
    wins = sum(outcome(x['V59'],x['ETF'])[0] for x in full.values())
    both = sum(all(outcome(x['V59'],x['ETF'])) for x in full.values())
    beat = sum(outcome(x['V59'],x['Blend'])[0] for x in full.values())
    passed = sum(p['passed'] for p in available.values())
    stats([('Higher return',f'{wins} / {total}','Vs holding ETF',''),
           ('Both goals',f'{both} / {total}','Return and drawdown vs ETF',''),
           ('Stock selection',f'{beat} / {total}','Beat passive 70/30',''),
           ('All checks passed',f"{passed} / {len(d['panels'])}",'Five settings per basket','')])
    table = []
    for n,f in full.items():
        row = {'Basket':n}
        for k in list(LABELS)[:4]:
            row[LABELS[k]] = percent(f[k]['net'])
            row[LABELS[k]+' DD'] = percent(f[k]['dd'])
        table.append(row)
    st.dataframe(pd.DataFrame(table),hide_index=True,width='stretch')
    st.caption('Compare within rows. Returns are cumulative and DD is the largest peak-to-trough loss. Passive 70/30 buys the same ETF and divides the remaining budget equally across every stock once.')
    left,right = st.columns(2)
    name = left.selectbox('Basket',list(available),key='v59_panel')
    length = right.selectbox('Sessions per fresh start',['63','126','252'],key='v59_length')
    p = available[name]
    r = p['runs'][scenario]
    dates = p['dates']
    currency = '₹' if p['region']=='IN' else 'USD '
    st.markdown(f"**{name}** · {dates[0]} to {dates[-1]} · {p['etf']} · {currency}100,000 starting cash")
    if p['region']=='IN':
        st.info('Provisional financial history · Indian accounts enter after a one-year delay. Original announcement dates and subsequent revisions remain unverified.')
    else:
        st.caption('US figures enter after the SEC filing date. Alternate tags may include noncontrolling interests or continuing operations only.')
    if not r['full']['V59']['feasible']:
        st.warning('Incomplete portfolio. At least one budget had no purchases or some shares could not be sold. This result cannot pass.')
    if r['curves']:
        mode = st.radio('Chart',['Cumulative return','Drawdown'],horizontal=True,key='v59_chart')
        lines = []
        for k,color in zip(LABELS,COLORS):
            if k not in r['curves']:
                continue
            v = 1+np.asarray(r['curves'][k])
            if mode=='Drawdown':
                v = v/np.maximum.accumulate(np.maximum(1.,v))
            lines.append((LABELS[k],100*(v-1),color))
        if lines:
            chart(dates,lines,255)
            st.caption(f'{mode} % · Green V5.9 · Blue ETF · Gold hold stocks · Purple passive 70/30')
    st.dataframe(pd.DataFrame([{'Approach':LABELS[k],'Net return':percent(x['net']),
        'Max drawdown':percent(x['dd']),'Est. costs':f"{currency}{x['fees']:,.2f}",
        'Fills':x['fills'],'Exit days':x['exit_days'],'Unsold value':f"{currency}{x['residual']:,.2f}"}
        for k,x in r['full'].items()]),hide_index=True,width='stretch')
    st.caption('Selection only invests the full account in stock picks. Defensive sales apply V5.8 risk cuts to the stock budget. Risk matched adjusts passive exposure using trailing 126-session volatility, capped at 100%.')
    if r['full']['Matched']['capped']:
        st.caption('Matching the higher target volatility would require leverage. The risk comparison stays fully invested.')
    positions(p,r,name,scenario)
    if scenario in (0,2):
        start_dates(name,r['setting'][0])
    with st.expander('Financial coverage and eligibility'):
        stats_rows = []
        for key,basket in available.items():
            audit = basket['audit']
            num = len(basket['symbols'])
            possible = num*len(audit)
            stats_rows.append({'Basket':key,'Original fields':f"{sum(a['prior'] for a in audit)} / {possible}",
                'Expanded fields':f"{sum(a['covered'] for a in audit)} / {possible}",
                'Worst date':f"{min(a['covered'] for a in audit)} / {num}"})
        st.dataframe(pd.DataFrame(stats_rows),hide_index=True,width='stretch')
        st.caption('Each stock counts once per 63-session start. Missing figures receive a neutral quality score. At least 75% must be available at every start.')
        for key,reason in p['skipped'].items():
            st.caption(f'{key} · {reason}')
    w = r['windows'][length]
    size = len(w['rows'])
    st.markdown(f'**{size} separate {length}-session tests**')
    st.dataframe(pd.DataFrame([{'V5.9 compared with':LABELS[k],'Higher return':f"{v['wins']} / {size}",
        'Lower drawdown':f"{v['lower']} / {size}",'Both goals':f"{v['both']} / {size}",
        'Incomplete':v['invalid']} for k,v in w['counts'].items()]),hide_index=True,width='stretch')
    st.caption('Each window starts with fresh cash and pays for entry and exit. Incomplete comparisons count as failures.')
    with st.expander('Individual periods and CSV download'):
        rows = []
        for x in w['rows']:
            row = {'From':x['start'],'To':x['end']}
            for k,label in LABELS.items():
                for field in ['net','dd']:
                    value = x[k][field]
                    row[f'{label} {field} %'] = None if value is None else round(100*value,3)
            rows.append(row)
        frame = pd.DataFrame(rows)
        st.dataframe(frame,hide_index=True,width='stretch')
        st.download_button('Download periods',frame.to_csv(index=False),f'v59-{name}-{length}-{scenario}.csv','text/csv')
    with st.expander('Pass criteria and trading assumptions'):
        st.write('Require a profit with higher return and lower drawdown than the ETF, stock basket and passive mix. For every horizon require 60% return wins and 50% joint wins per benchmark in all five settings.')
        st.dataframe(pd.DataFrame([{'Check':k,'Result':'Pass' if v else 'Fail'}
            for k,v in r['checks'].items()]),hide_index=True,width='stretch')
        st.caption('Every purchase is limited to half the daily capacity including existing shares. Daily capacity is 1% of lagged 20-session median volume or 0.25% in stress. Historical estimates include Indian delivery charges or USD 1 per fill, slippage and market impact. Personal taxes and currency conversion are excluded.')
