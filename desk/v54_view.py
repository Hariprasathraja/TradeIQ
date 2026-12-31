"""V5.4 historical comparisons only. Read results from disk without executing strategies."""
import json
import pandas as pd
import streamlit as st
from config import ROOT
from dashboard.ui import stats

REPORT=ROOT/'reports/v54-results.json'
EXTRA=ROOT/'reports/v54-extension.json'
LABELS={'Equity':'Equity hold','Static':'65/35 hold','Rotation':'V5.3 rotation',
        'Adaptive':'V5.4 adaptive','Capped':'V5.4 + volatility limit'}


def view(chart):
    st.subheader('V5.4 · Adaptive equity exposure')
    if not REPORT.exists() or not EXTRA.exists():
        st.warning('The V5.4 research archives are incomplete.')
        return
    study=json.loads(REPORT.read_text(encoding='utf8'))
    extra=json.loads(EXTRA.read_text(encoding='utf8'))
    st.caption('Research only · V5.2 continues with its original rules. All returns use historical prices and include modeled costs through final sale.')
    groups=dict(sorted(extra['groups'].items(),key=lambda item:0 if item[0].startswith('Recent') else 1))
    groups.update({k:g for k,g in study['groups'].items() if g['kind']=='Development'})
    labels={k:g['kind']+' · '+' / '.join(n.split('.')[0] for n in g['symbols']) for k,g in groups.items()}
    col1,col2=st.columns([1.2,1])
    name=col1.selectbox('Historical sample',list(groups),format_func=labels.get,key='v54_sample')
    group=groups[name]
    number=col2.selectbox('Execution and trading costs',list(range(4)),
        format_func=lambda i:['Next open · Base','Next open · Double','Next close · Base','Next close · Double'][i],key='v54_scenario')
    run=group['runs'][number]
    table=run['full']
    denom=group['years']
    unit='₹' if group['region']=='IN' else '$'
    r=table['Adaptive']
    test=run['tests']['Equity']
    st.caption(f"{r['start']} to {r['end']} · {unit}100,000 initial capital · {denom} separate 252-session comparisons")
    stats([('V5.4 net',f"{r['net']:+.2f}%",'Cumulative',''),
           ('Vs equity',f"{test['excess']:+.2f} pp",'Net return difference',''),
           ('Max drawdown',f"{r['dd']:.2f}%",f"Equity hold {table['Equity']['dd']:.2f}%",''),
           ('Both goals',f"{test['both']} / {denom}",'Beat equity with less loss from peak','')])
    st.warning('V5.4 failed the overall consistency test. The two recent Indian runs share a gold fund and dates. The volatility limit was added after seeing those results.')
    data=[]
    for key,t in table.items():
        data.append({'Portfolio':LABELS[key],'Net %':t['net'],'Annualized %':t['annual'],'Max DD %':t['dd'],
                     'Avg equity %':t['equity_pct'],'Fills':t['trades'],'Costs '+unit:t['fees']})
    st.dataframe(pd.DataFrame(data).round(2),hide_index=True)
    st.caption('DD is the largest decline from a prior portfolio peak. Annualized returns use 252 sessions. The passive 65/35 portfolio starts with 65% in equity and 35% in gold.')
    if 'curve' in r:
        metric=st.radio('Daily history',['Drawdown','Net return'],key='v54_series',horizontal=True)
        lines=[]
        for key,color in [('Equity','#8babf8'),('Adaptive','#37dcb0'),('Capped','#efb25d')]:
            if key in table:
                frame=pd.DataFrame(table[key]['curve'],columns=['date','capital','dd'])
                series=-frame.dd if metric=='Drawdown' else 100*(frame.capital/100000-1)
                lines.append((LABELS[key],series,color))
        chart(frame.date,lines,230)
        st.caption(metric+' % · Blue equity hold · Green V5.4'+(' · Gold with volatility limit' if 'Capped' in table else ''))
    st.markdown('**Consistency across separate periods**')
    rows=[]
    for block in run['blocks']:
        eq,adaptive=block['Equity'],block['Adaptive']
        rows.append({'From':eq['start'],'To':eq['end'],**{LABELS[k]+' %':v['net'] for k,v in block.items()},
                     'V5.4 DD %':adaptive['dd'],'Equity DD %':eq['dd'],
                     'Both goals':'Yes' if adaptive['net']>eq['net'] and adaptive['dd']<eq['dd'] else 'No'})
    st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
    st.caption(f"V5.4 beat equity in {test['wins']} of {denom}, reduced drawdown in {test['lower']} and achieved both in {test['both']}. Each period starts from cash. A tie earns no win.")
    with st.expander('Pass criteria and cost sensitivity'):
        failed=[k for k,ok in run['checks'].items() if not ok]
        st.write('Failed checks for the selected V5.4 run — '+', '.join(failed) if failed else 'Selected V5.4 run passed.')
        rows=[]
        for x in group['runs']:
            for key in ['Adaptive','Capped']:
                if key not in x['full']:
                    continue
                y=x if key=='Adaptive' else x['capped']
                rows.append({'Method':LABELS[key],'Next fill':x['execution'],'Cost ×':x['scale'],
                             'Net %':x['full'][key]['net'],'Max DD %':x['full'][key]['dd'],
                             'Both goals':y['tests']['Equity']['both'],'Pass':'Yes' if y['passed'] else 'No'})
        st.dataframe(pd.DataFrame(rows).round(2),hide_index=True)
        st.write(study['plan']['protocol']['gate'])
    base=group['runs'][0]['full']['Adaptive']
    if base.get('above_1pct'):
        st.warning(f"Liquidity risk · {base['above_1pct']} of {base['trades']} V5.4 fills exceeded 1% of the preceding 20-session median traded value in the base next-open run. Largest order {base['max_volume_pct']:.2f}%. Actual fills could be worse.")
    with st.expander('Rules, data quality and simulated trades'):
        for key in ['rule','costs','limitations']:
            st.write(study['plan']['protocol'][key])
        st.write(extra['addendum']['protocol']['risk'])
        st.caption('The NIF100BEES feed was too short. Earlier Indian samples use NSE split corrections. Two US high/low bounds were adjusted for floating-point precision. The original failed checks remain in the archive.')
        st.dataframe(pd.DataFrame(base['fills']).round(3),hide_index=True)
        st.caption('V5.4 fills at next open and base costs. Negative quantities are sales.')
        st.json({'excluded':group.get('omitted',[]),'exchange corrections':extra['corrections'],
                 'US rounding':extra['roundoff'],'original exclusions':study['unavailable']})
    a,b=st.columns(2)
    a.download_button('Download original V5.4 tests',REPORT.read_bytes(),REPORT.name)
    b.download_button('Download extended tests',EXTRA.read_bytes(),EXTRA.name)
