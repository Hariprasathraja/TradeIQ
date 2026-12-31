"""Read-only results from the quarterly index core study."""
import json
import streamlit as st
from desk import index_inputs as src
from desk.index_study import REPORT, WATCH, previous

PIN='fa2368254a0707111f50557bd93bc27453cd8633dbbac7a589ff79317b6cd5ce'
LABELS={'Hold ETF':'Buy and hold ETF','Volatility':'Previous volatility strategy',
        'Hold stocks':'Hold all 32 stocks','Hold 85/15':'Hold 85% ETF and 15% stocks'}


def load():
    src.locked()
    paths=dict(engine=src.ROOT/'desk/index_study.py',plan=src.PLAN,inputs=src.INPUTS,
               watch=WATCH,prior=previous.src.INPUTS,earlier=previous.previous.src.INPUTS)
    if src.digest(REPORT)!=PIN:
        raise ValueError('Study report changed.')
    result=json.loads(REPORT.read_bytes())
    if any(src.digest(path)!=result[key] for key,path in paths.items()):
        raise ValueError('Study receipts changed.')
    return result


def show():
    try:
        result=load()
    except (OSError,ValueError,KeyError,TypeError):
        st.caption('The ETF core report could not be verified. Paper trading is separate.')
        return
    with st.expander('85% ETF core · Stock picks vs ETF and forward results'):
        from desk.relative_view import show as comparisons
        comparisons()
        st.divider()
        st.markdown('**Original quarterly strategy**')
        st.write('Research only. No group beat the ETF with a smaller loss. Two groups bought no stocks and matched their ETF at standard costs.')
        st.caption('The strategy keeps spare money in the ETF. It checks stocks quarterly and can invest up to 5% each in three companies. Price moves, whole units and trading limits can change the actual weights.')
        left,right=st.columns([2,1],vertical_alignment='bottom')
        ref=left.selectbox('Compare ETF core with',list(LABELS),format_func=LABELS.get,key='index_reference')
        cost='2' if right.checkbox('Double costs',key='index_stress') else '1'
        def row(label,info,w):
            books=w['Staged'][cost]['books']
            a,b=books['Index core'],books[ref]
            diff=100000*(a['net']-b['net'])
            return {'Group':label,'Period':w['first']+' – '+w['last'],'ETF':info['fund'].removesuffix('.NS'),
                    'Stock buys':a['buys'],'Core return':f"{a['net']:+.2%}",'Comparison':f"{b['net']:+.2%}",
                    'Difference':f"₹{diff:+,.0f}" if abs(diff)>=.5 else '₹0',
                    'Core fall':f"{a['drawdown']:.2%}",'Other fall':f"{b['drawdown']:.2%}",
                    'Avg. stocks':f"{a['stocks']:.2%}",'Core costs':f"₹{a['fees']:,.0f}"}
        def full(kind):
            return [row(k,i,i['windows']['Full']) for k,i in result[kind].items()]
        st.markdown('**₹1 lakh per group · Returns after estimated costs**')
        st.caption('Core means the whole strategy. Fall is the largest decline from a previous high. Smaller is better.')
        st.dataframe(full('fresh'),hide_index=True,width='stretch')
        st.caption('96 separate stock histories with overlapping dates. Groups D and E reused some ETF history. Only F had new data for both stocks and ETF, and it covers just eleven months. Current listings and data coverage can bias the results.')
        st.markdown('**Complete calendar years · Starting over each January**')
        st.dataframe([row(k,i,w) for k,i in result['fresh'].items() for name,w in i['windows'].items()
                      if name!='Full' and not w['partial']],hide_index=True,width='stretch')
        st.markdown('**Previously used histories · Separate check**')
        st.dataframe(full('replay'),hide_index=True,width='stretch')
        st.caption('Costs include estimated trading charges, price impact and final sales. Personal tax and interest are excluded. This test changes no paper recommendations.')
