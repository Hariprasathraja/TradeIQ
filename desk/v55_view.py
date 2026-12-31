"""Read-only regime and execution research, separated from live paper review."""
import json
import pandas as pd
import streamlit as st
from config import ROOT
from dashboard.ui import stats

PRIMARY=ROOT/'reports/v55-results.json'
AUDIT=ROOT/'reports/v55-challenge.json'
LABELS={'Equity':'Equity hold','Static':'65/35 hold','Adaptive':'V5.4','Regime':'V5.5'}
SETTINGS=['Next open · Base','Next open · Double costs','Next close · Base','Next close · Double costs','Next open · 0.25% cap']


def view(chart):
    st.subheader('V5.5 · Market regimes and trading volume')
    if not PRIMARY.exists() or not AUDIT.exists():
        st.warning('The research archives are incomplete.')
        return
    data=json.loads(PRIMARY.read_text(encoding='utf8'))
    audit=json.loads(AUDIT.read_text(encoding='utf8'))
    st.caption('Historical simulations only · V5.2 paper trading uses its original strategy. Each comparison includes estimated exit costs.')
    pairs={**audit['diagnostics'],**audit['new']}
    base=[p['runs'][0] for p in pairs.values()]
    wins=sum(x['Original']['net']>x['benchmark']['net'] for x in base)
    smaller=sum(x['Original']['dd']<x['benchmark']['dd'] for x in base)
    passed=sum(all(x['Original']['passed'] for x in p['runs']) for p in pairs.values())
    total=len(pairs)
    stats([('Beat equity',f'{wins} / {total}','Full-size benchmark',''),
           ('Lower drawdown',f'{smaller} / {total}','Full-size benchmark',''),
           ('Uptrend gain',f"{data['bull_wins']} / {len(audit['diagnostics'])}",'Vs V5.4 · original tests',''),
           ('All scenarios passed',f'{passed} / {total}','Five settings per pair','')])
    if not data['passed']:
        st.warning('V5.5 failed the consistency test. Full periods hide weaker 252-session results. These samples share dates and gold funds.')
    st.markdown('**Full-size buy-and-hold comparison**')
    st.caption('Summary cards use base next-open results and the five-scenario pass count. The table below follows the selected scenario. Percentage returns are cumulative over different periods.')
    ix=st.selectbox('Scenario',list(range(len(SETTINGS))),format_func=SETTINGS.__getitem__,key='v55_cost')
    rows=[]
    for name,pair in pairs.items():
        x=pair['runs'][ix]
        v=x['Original']
        b=x['benchmark']
        rows.append({'Test':'Additional' if name in audit['new'] else 'Primary',
                     'Pair':' / '.join(n.split('.')[0] for n in pair['symbols']),'Start':b['start'],'End':b['end'],
                     'V5.5 %':v['net'],'Hold %':b['net'],'DD %':v['dd'],'Hold DD %':b['dd'],
                     'Both goals':f"{v['both']} / {pair['years']}",'Passed':'Yes' if v['passed'] else 'No'})
    st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
    st.caption('DD is maximum drawdown. Both goals counts 252-session periods with a higher return and lower drawdown. The full-size benchmark invests immediately with baseline fees and slippage, without a volume cap or extra market impact. Pass criteria also include the volume-limited comparisons.')
    with st.expander('Does switching to 100% equity in uptrends help?'):
        st.caption('This extra rule was proposed after the primary tests. It targets 100% equity in an uptrend when the equity ETF leads gold over 63 sessions. The 8 percentage point trading threshold still applies.')
        st.dataframe(pd.DataFrame([{'New equity ETF':n,'V5.5 %':x['Original']['net'],'With extra rule %':x['Override']['net'],
                     'Uptrend difference pp':x['Override']['bull']-x['Original']['bull']}
                     for n,p in audit['new'].items() for x in [p['runs'][ix]]]).round(2),hide_index=True)
    st.markdown('**Execution details for the primary study**')
    options={n:' · '.join([g['kind'],' / '.join(g['symbols'])]) for n,g in data['groups'].items()}
    key=st.selectbox('Market pair',list(options),format_func=options.get,key='v55_pair')
    group=data['groups'][key]
    run=group['runs'][ix]
    full=run['full']
    r=full['Regime']
    unit='₹' if group['region']=='IN' else '$'
    st.caption(f"{r['start']} to {r['end']} · {unit}100,000 start · Daily order limit {run['limit']:.2%} of prior 20-session median volume · Five sessions to fill")
    table=[]
    for k,t in full.items():
        table.append({'Portfolio':LABELS[k],'Net %':t['net'],'DD %':t['dd'],'Uptrend %':t['bull_net'],
                      'Avg equity %':t['exposure'],'Fills':t['trades'],'Limited orders':t['restricted'],
                      'Costs '+unit:t['fees'],'Exit volume %':t['exit_pct']})
    st.dataframe(pd.DataFrame(table).round(2),hide_index=True)
    st.caption('All four portfolios use the same limits. Uptrend return compounds only sessions classified as rising at the previous close. Each constrained daily order counts once. Exit volume is the largest remaining position as a percentage of its trailing median daily volume.')
    if not r['exit_ok']:
        st.warning('The estimated final sale exceeds the volume limit. A one-session exit would be unrealistic.')
    if full['Equity']['exposure']<95:
        st.warning(f"The equity benchmark averaged only {full['Equity']['exposure']:.1f}% invested. Compare against the full-size result above.")
    if 'curve' in r:
        metric=st.radio('Daily chart',['Drawdown','Return'],horizontal=True,key='v55_curve')
        lines=[]
        for k,color in [('Equity','#8babf8'),('Adaptive','#e1b16a'),('Regime','#37dcb0')]:
            d=pd.DataFrame(full[k]['curve'],columns=['date','value','dd','regime'])
            values=-d.dd if metric=='Drawdown' else 100*(d.value/100000-1)
            lines.append((LABELS[k],values,color))
        chart(d.date,lines,235)
        st.caption(f'{metric} % · Green V5.5 · Gold V5.4 · Blue volume-limited equity hold')
    with st.expander('Separate 252-session tests and failed checks'):
        st.dataframe(pd.DataFrame([{'Start':b['Equity']['start'],'End':b['Equity']['end'],
                     **{LABELS[k]+' %':v['net'] for k,v in b.items()},
                     'V5.5 DD %':b['Regime']['dd'],'Equity DD %':b['Equity']['dd']} for b in run['blocks']]).round(2),hide_index=True)
        st.json(run['checks'])
    with st.expander('Rules, data checks and simulated fills'):
        st.write('The original Indian tests used a previously studied gold fund. Additional pairs were tested separately. MID150BEES and AUTOBEES lacked enough shared history. Fees approximate trading conditions and exclude personal taxes.')
        st.json(data['plan']['rules'])
        st.json(group['qa'])
        st.caption('Base next-open transactions · Negative quantities are sales. A terminal mark estimates exit costs separately.')
        st.dataframe(pd.DataFrame(group['runs'][0]['full']['Regime']['fills']).round(4),hide_index=True)
    a,b=st.columns(2)
    a.download_button('Download primary tests',PRIMARY.read_bytes(),PRIMARY.name)
    b.download_button('Download benchmark audit',AUDIT.read_bytes(),AUDIT.name)
