"""Read-only V5.3 results. No connection to the active paper account."""
import json
import pandas as pd
import streamlit as st
from dashboard.ui import stats
from desk.v53_study import RESULT,checksum
from desk.v53_windows import OUT

LABELS={'Equity':'Equity hold','Static':'65/35 hold','Rotation':'Monthly rotation','Recovery':'Rotation + daily cut'}


def view(chart):
    st.subheader('V5.3 · Testing drawdown controls')
    st.caption('Historical research only · V5.2 paper settings remain locked. No V5.3 orders or signals reach the paper account.')
    if not RESULT.exists():
        st.warning('V5.3 archive unavailable.')
        return
    data=json.loads(RESULT.read_text(encoding='utf8'))
    a,b,c=st.columns([1.35,1,1])
    pairs={k:' / '.join(n.split('.')[0] for n in g['symbols']) for k,g in data['groups'].items()}
    label=a.selectbox('Equity / gold',list(pairs),format_func=pairs.get,key='v53_pair')
    mode=b.radio('Execution',['close','open'],format_func=lambda s:'Next '+s,horizontal=True,key='v53_fill')
    scale=c.radio('Modeled costs',[1,2],format_func=lambda k:'Base' if k==1 else 'Double',horizontal=True,key='v53_scale')
    g=data['groups'][label]
    run=next(x for x in g['runs'] if x['scale']==scale and x['execution']==mode)
    rows=run['long']
    n=len(run['blocks'])
    r=rows['Rotation']
    e=rows['Equity']
    wins=run['rotation']['wins']
    st.caption(f"{r['start']} to {r['end']} · ₹100,000 starting cash · All comparisons include modeled transaction costs and final sale.")
    stats([('Monthly rotation',f"{r['net']:+.2f}%",'Cumulative net',''),
           ('Lead over equity',f"{r['net']-e['net']:+.2f} pp",'Percentage points',''),
           ('Maximum drawdown',f"{r['dd']:.2f}%",f"Equity hold {e['dd']:.2f}%",''),
           ('Beat equity',f"{wins['Equity']} / {n}",'Separate 252-session tests','')])
    if not data['secondary_passed']:
        st.warning('Monthly rotation failed the consistency test. The primary result depends on the period. Additional daily cuts reduced the long-run return.')
    table=[]
    for key,item in rows.items():
        table.append({'Strategy':LABELS[key],'Return %':item['net'],'Annualized %':item['annual'],
                      'Max drawdown %':item['dd'],'Costs ₹':item['costs'],'Fills':item['trades'],'Invested %':item['invested']})
    st.dataframe(pd.DataFrame(table).round(2),hide_index=True)
    st.caption('Monthly rotation shifts 20 percentage points from a 65/35 starting mix toward the stronger ETF. A weak trend halves that holding. The daily cut variant further reduces a declining holding until it recovers. Unused capital stays in cash.')
    if 'curve' in r:
        field=st.radio('Path',['Drawdown','Return'],horizontal=True,key='v53_metric')
        lines=[]
        for key,color in [('Equity','#8babf8'),('Static','#e1b16a'),('Rotation','#37dcb0')]:
            df=pd.DataFrame(rows[key]['curve'],columns=['Date','NAV','DD'])
            values=-df.DD if field=='Drawdown' else 100*(df.NAV/100000-1)
            lines.append((LABELS[key],values,color))
        chart(df.Date,lines)
        st.caption(f'{field} % · Green monthly rotation · Blue equity hold · Gold 65/35 hold')
    st.markdown('**Consistency across separate periods**')
    blocks=[]
    for block in run['blocks']:
        blocks.append({'From':block['Equity']['start'],'Through':block['Equity']['end'],
                       **{LABELS[k]+' %':v['net'] for k,v in block.items()},
                       'Lead vs equity pp':block['Rotation']['net']-block['Equity']['net']})
    st.dataframe(pd.DataFrame(blocks).round(2),hide_index=True)
    st.caption(f"Each row starts with fresh capital. Rotation beat passive 65/35 in {wins['Static']} of {n}. The screen requires at least 60% wins against each passive portfolio, positive full-period outperformance and a smaller drawdown than equity across all pairs and cost settings.")
    if OUT.exists():
        extra=json.loads(OUT.read_text(encoding='utf8'))
        if extra['archive']==checksum(RESULT):
            with st.expander('Sensitivity to the starting date · Base costs, next close'):
                st.caption('Supplemental check using a fresh start every 21 sessions. Windows overlap, so they are not independent trials.')
                st.dataframe(pd.DataFrame([{'Sessions':x['sessions'],'Starts':x['count'],'Beat equity':x['wins'],
                    'Lower drawdown':x['lower_dd'],'Both':x['joint'],'Median lead pp':x['median'],'Worst lead pp':x['worst']}
                    for x in extra['groups'][label]]).round(2),hide_index=True)
                st.download_button('Download start-date tests',OUT.read_bytes(),OUT.name)
    with st.expander('What if V5.2 restarts after its halt?'):
        st.caption('Separate 1,260-session diagnostic. Wait 21 sessions, require a strong trend and allow only ETF re-entry. All four periods had deeper drawdowns than equity hold.')
        st.dataframe(pd.DataFrame([{'Basket':k,'Original %':x['original'],'Restart %':x['restart'],'Restart DD %':x['dd'],
                                    'Equity %':x['etf'],'Equity DD %':x['etf_dd']} for k,x in data['restart'].items()]).round(2),hide_index=True)
    with st.expander('Data checks, assumptions and study design'):
        st.write('The SBI funds had insufficient data. Two alternate pairs were selected for coverage after the primary results. Their dates and exposures overlap. Rotation was a comparison strategy identified after the first test. These historical results cannot establish future performance.')
        st.write('Costs assume zero brokerage, 5 basis points of slippage per side, transaction charges, taxes on trades and sale debit fees. The double setting doubles the modeled bill. Real spreads, execution prices and personal taxes can differ.')
        st.json(g['qa'])
        st.json(data['plan'])
        st.json(data['addendum'])
    st.download_button('Download V5.3 research',RESULT.read_bytes(),RESULT.name)
