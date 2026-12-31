"""Read-only results. No market calls or ledger operations."""
import json
import numpy as np
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v56_study import REPORT, SEAL, receipt, check_plan

LABELS = {'Protected':'V5.6', 'Basket':'Hold stocks', 'ETF':'Hold ETF', 'Selection':'Selection alone'}
COLORS = ['#37dcb0','#e1b16a','#8babf8','#c5a1fe']
SCENARIOS = ['Next open · Base costs', 'Next open · Double costs', 'Next close · Base costs',
             'Next close · Double costs', 'Next open · 0.25% volume cap']


def read_results():
    check_plan()
    if receipt() != json.loads(SEAL.read_text()):
        raise ValueError('Receipt mismatch')
    return json.loads(REPORT.read_text())


def view(chart):
    st.subheader('V5.6 · Diversified equity')
    try:
        result = read_results()
    except (OSError, KeyError, ValueError):
        st.error('The study archive is incomplete or has changed. Run the offline verification before using it.')
        return
    panels = {n:p for n,p in result['panels'].items() if p['runs']}
    if not panels:
        st.warning('No basket met the data requirements.')
        return
    if not result['passed']:
        st.warning('V5.6 failed the consistency test. The original V5.2 paper rules remain active.')
    st.caption('Historical holdouts · Net of estimated trades and exit · New stock histories, overlapping dates and surviving companies. Personal taxes excluded.')
    scenario = st.selectbox('Execution assumptions', range(len(SCENARIOS)),
                            format_func=SCENARIOS.__getitem__, key='v56_scenario')
    runs = {n:p['runs'][scenario] for n,p in panels.items()}
    table = []
    for name, run in runs.items():
        f = run['full']
        row = {'Basket':name, 'Sessions':len(panels[name]['dates'])}
        for method, label in list(LABELS.items())[:3]:
            row[label] = f"{f[method]['net']:+.2%}"
            row[label+' DD'] = f"{f[method]['dd']:.2%}"
        table.append(row)
    count = len(runs)
    full = [run['full'] for run in runs.values()]
    higher = sum(f['Protected']['net'] > f['Basket']['net'] for f in full)
    lower = sum(f['Protected']['dd'] < f['Basket']['dd'] for f in full)
    both = sum(f['Protected']['net'] > f['ETF']['net'] and f['Protected']['dd'] < f['ETF']['dd'] for f in full)
    passed = sum(all(x['passed'] for x in p['runs']) for p in panels.values())
    stats([('Higher return',f'{higher} / {count}','Vs holding stocks',''),
           ('Lower drawdown',f'{lower} / {count}','Vs holding stocks',''),
           ('Both goals',f'{both} / {count}','Vs holding ETF',''),
           ('Passed all five',f"{passed} / {len(result['panels'])}",'All holding periods','')])
    st.dataframe(pd.DataFrame(table), hide_index=True, width='stretch')
    st.caption('Returns are cumulative over each test. DD is the largest decline from a peak, shown as a positive loss. Compare within each row.')
    left, right = st.columns(2)
    name = left.selectbox('Basket', list(panels), key='v56_panel')
    length = right.selectbox('Sessions per fresh start', ['63','126','252'], key='v56_length')
    panel, run = panels[name], runs[name]
    currency = '₹' if panel['region']=='IN' else 'USD '
    dates = panel['dates']
    st.markdown(f"**{name}** · {dates[0]} to {dates[-1]} · {panel['etf']} · {currency}100,000 initial cash")
    if run['curves']:
        mode = st.radio('Chart', ['Cumulative return','Drawdown'], horizontal=True, key='v56_chart')
        lines = []
        for (key, label), color in zip(LABELS.items(), COLORS):
            v = 1 + np.asarray(run['curves'][key])
            if mode == 'Drawdown':
                v = v / np.maximum.accumulate(np.maximum(1.,v))
            lines.append((label, 100*(v-1), color))
        chart(dates, lines, 260)
        st.caption(f'{mode} % · Green V5.6 · Gold hold stocks · Blue hold ETF · Purple selection alone')
    full = run['full']
    st.dataframe(pd.DataFrame([{'Approach':label, 'Net return':f"{full[m]['net']:+.2%}",
        'Max drawdown':f"{full[m]['dd']:.2%}", 'Est. costs':f"{currency}{full[m]['fees']:,.2f}",
        'Fills before exit':full[m]['fills'], 'Exit over cap':'Yes' if full[m]['over_cap'] else 'No'}
        for m,label in LABELS.items()]), hide_index=True, width='stretch')
    st.caption('Selection alone uses identical stock weights before portfolio risk limits. Hold stocks starts with equal budgets and never rebalances.')
    w = run['windows'][length]
    total = len(w['rows'])
    st.markdown(f"**{total} separate {length}-session periods**")
    st.dataframe(pd.DataFrame([{'V5.6 compared with':LABELS[m], 'Higher return':f"{c['wins']} / {total}",
        'Lower drawdown':f"{c['lower']} / {total}", 'Both goals':f"{c['both']} / {total}"}
        for m,c in w['counts'].items()]), hide_index=True, width='stretch')
    st.caption('Each period restarts with cash and pays entry and exit costs. Against each passive option, at least 60% must win on return and 50% on both measures at every horizon. The full test must also earn a profit and win on both measures in all five scenarios.')
    with st.expander('Individual periods and CSV download'):
        rows = []
        for b in w['rows']:
            row = {'Start':b['start'], 'End':b['end']}
            for m,label in LABELS.items():
                row[label+' net %'] = round(100*b[m]['net'], 3)
                row[label+' DD %'] = round(100*b[m]['dd'], 3)
            rows.append(row)
        frame = pd.DataFrame(rows)
        st.dataframe(frame, hide_index=True, width='stretch')
        st.download_button('Download periods', frame.to_csv(index=False),
                           f'v56-{name}-{scenario}-{length}.csv', 'text/csv')
    with st.expander('Stock pairs, data exclusions and cost model'):
        for sector, pair in panel['sectors'].items():
            st.write(f"**{sector}** · {', '.join(pair)}")
        for key, reason in panel['skipped'].items():
            st.caption(f'{key} · {reason}')
        st.write('Every 63 sessions the stronger stock gets 65% of its sector budget. Every 21 sessions V5.6 scales exposure for volatility and market breadth. Cash earns zero.')
        st.write('Indian delivery charges include taxes and depository debits. US fees use USD 1 per fill. Both add 10 basis points per side and volume-dependent impact. Adjusted daily data cannot establish actual fill prices.')
        st.caption('Yahoo Finance · Prices adjusted for corporate actions · Fees modeled at fixed rates · USD results exclude currency conversion.')
