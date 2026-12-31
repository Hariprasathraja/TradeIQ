"""Read-only volatility comparison. Never routes trades or changes trials."""
import json
import streamlit as st
from desk import vol_inputs as src
from desk.vol_study import REPORT, WATCH, previous

PIN='8bd259c6cff406d9663ea12004a2136af6605e3da8422cf8ceedc280bdad2b54'
LABELS={'Hold ETF':'Buy and hold ETF','Adaptive':'Previous adaptive','Hold stocks':'Hold all 32 stocks',
        'Hold 70/30':'Hold 70% ETF and 30% stocks'}


def load():
    src.locked()
    if src.digest(REPORT)!=PIN:
        raise ValueError('Study report changed.')
    r=json.loads(REPORT.read_bytes())
    paths=dict(engine=src.ROOT/'desk/vol_study.py',plan=src.PLAN,inputs=src.INPUTS,
               watch=WATCH,prior=previous.src.INPUTS)
    if any(src.digest(path)!=r[key] for key,path in paths.items()):
        raise ValueError('Research inputs changed.')
    return r


def show():
    try:
        result=load()
    except (OSError,ValueError,KeyError,TypeError):
        st.caption('Volatility study unavailable. Saved research could not be verified.')
        return
    with st.expander('Volatility adjustment · Larger losses than the ETF in all three full tests'):
        st.write('This research strategy holds more cash when the ETF swings sharply. It missed the goal of higher returns with smaller losses. The paper trials are unchanged.')
        ref=st.selectbox('Compare the adjustment with',list(LABELS),format_func=LABELS.get,key='vol_reference')
        cost='2' if st.checkbox('Double estimated trading costs',key='vol_stress') else '1'
        def row(label,w):
            books=w['Staged'][cost]['books']
            a,b=books['Adjusted'],books[ref]
            return {'Group':label,'Period':w['first']+' – '+w['last'],
                    'Adjusted return':f"{a['net']:+.2%}",'Comparison return':f"{b['net']:+.2%}",
                    'Adjusted fall':f"{a['drawdown']:.2%}",'Comparison fall':f"{b['drawdown']:.2%}",
                    'Adjusted costs':f"₹{a['fees']:,.0f}",'Comparison costs':f"₹{b['fees']:,.0f}"}
        full=[]
        annual=[]
        wins=total=0
        for key,info in result['fresh'].items():
            for name,w in info['windows'].items():
                if name=='Full':
                    full.append(row(key,w))
                    continue
                annual.append(row(key,w))
                if not w['partial']:
                    books=w['Staged'][cost]['books']
                    a,b=books['Adjusted'],books[ref]
                    wins+=a['net']>max(0,b['net']) and a['drawdown']<b['drawdown']
                    total+=1
        st.markdown('**Starting with ₹1 lakh in each group**')
        st.caption('Return includes estimated trading costs. Fall is the largest decline from a previous high. A smaller fall is better.')
        st.dataframe(full,hide_index=True,width='stretch')
        st.write(f'In {wins} of {total} complete group-years the adjustment made money, earned more and fell less than the comparison.')
        st.caption('Each year starts over. The partial 2026 tests end in November and are excluded from the count.')
        st.dataframe(annual,hide_index=True,width='stretch')
        st.markdown('**Previously used data · Separate check**')
        st.dataframe([row('Current watchlist' if k=='Watchlist' else k,w['windows']['Full'])
                      for k,w in result['replay'].items()],hide_index=True,width='stretch')
        st.caption('Three groups of 32 different stocks shared dates and the NIFTYAXIS ETF. The downloaded histories were new for these symbols and dates, but the market periods were familiar. Requiring available listings and enough price history can bias results. Invalid dates were omitted.')
        st.caption('Targets 40–100% invested using the ETF’s recent price swings. The target normally moves by up to 10 percentage points daily. Severe declines trigger a 40% target. Costs include estimated price impact, delivery charges and final sales. No interest or personal income tax.')
