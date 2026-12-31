"""Read-only hybrid report. It cannot feed the Recommendations order queue."""
import json
import streamlit as st
from desk import core_inputs as src, core_audit as audit, core_stock as strategy

CASES = {'Spread passive purchases':'Staged','No volume cap':'Uncapped','Original one-day cap':'Original'}


def read():
    original=json.loads(src.OUTPUT.read_bytes())
    corrected=json.loads(audit.REPORT.read_bytes())
    if (corrected['registered']!=src.digest(src.OUTPUT) or
            original['plan']!=src.digest(src.PLAN) or original['sources']!=src.digest(src.INPUTS)
            or corrected['code']!=src.digest(src.ROOT/'desk/core_audit.py') or
            original['evaluator']!=src.digest(src.ROOT/'desk/core_study.py') or
            src.locked()['groups'].keys()!=corrected['panels'].keys()):
        raise ValueError('Hybrid study archive changed.')
    return original['panels'],corrected['panels']


def results(original,corrected,case,scale):
    answer={}
    for label,panel in original.items():
        windows=panel['windows']
        answer[label]={k:(w[scale] if case=='Original' else corrected[label][k][scale][case])
                       for k,w in windows.items()}
    return answer


def counts(rows,benchmark):
    annual=[w for group in rows.values() for k,w in group.items() if k!='Full']
    return (len(annual),sum(w['books']['Hybrid']['net']>0 for w in annual),
            *[sum(w['goals'][benchmark][k] for w in annual) for k in ['beat','smaller','joint']])


def show():
    with st.expander('Hybrid test · Index ETF and individual stocks'):
        try:
            original,corrected=read()
        except (KeyError,ValueError,OSError,TypeError):
            st.warning('Hybrid results could not be verified. Paper reviews are independent.')
            return
        st.markdown('**Research only · The hybrid missed its goal**')
        st.write('The plan targeted 70% in a Nifty 50 fund and up to 30% in five stocks. It cut the fund to 40% and sold stocks in a weak market. Monthly selection and trailing stops limited turnover and risk.')
        left,right=st.columns(2)
        case=CASES[left.selectbox('Purchase method',list(CASES),key='hyb_case')]
        control=right.selectbox('Compare with',strategy.MODES[1:],key='hyb_ref')
        scale='2' if st.checkbox('Double hybrid and benchmark charges',key='hyb_scale') else '1'
        if case=='Original':
            st.warning('The original test capped first-day purchases. This left some passive portfolios mostly in cash and overstated the apparent advantage of the hybrid.')
        elif case=='Staged':
            st.caption('The comparison retries unfilled passive purchases on later opens. The hybrid follows its original trading schedule.')
        else:
            st.caption('This comparison removes purchase volume limits for all portfolios. Actual orders could fill at worse prices.')
        rows=results(original,corrected,case,scale)
        n,profitable,wins,smaller,joint=counts(rows,control)
        st.markdown(f'**{joint} of {n}** annual tests made money, beat the benchmark and had a smaller fall from a previous peak.')
        st.caption(f'Profitable in {profitable} · Higher return in {wins} · Smaller fall in {smaller}. The years overlap across three different stock groups.')
        def table_row(label,result):
            h,r=[result['books'][k] for k in ['Hybrid',control]]
            return {'Period':label,'Hybrid':f"{h['net']:+.2%}",'Hold':f"{r['net']:+.2%}",
                    'Hybrid fall':f"{h['drawdown']:.2%}",'Hold fall':f"{r['drawdown']:.2%}",
                    'Stock buys':h['buys'],'Hybrid fees':f"₹{h['fees']:,.0f}"}
        labels={k:f"{d['start']}–{d['end']}" for k,d in original.items()}
        st.dataframe([table_row(labels[k],r['Full']) for k,r in rows.items()],hide_index=True,width='stretch')
        st.caption('Returns cover each full period after estimated costs. Each test starts with ₹1,00,000. Hold 70/30 means 70% in the index fund and 30% equally split among the same stocks.')
        group=st.selectbox('Annual detail',list(labels),format_func=labels.get,key='hyb_group')
        st.dataframe([table_row(k,w) for k,w in rows[group].items() if k!='Full'],hide_index=True,width='stretch')
        full=rows[group]['Full']['books']['Hybrid']
        st.caption(f"Each year restarts from cash. Full-period average allocation · {full['core']:.1%} {original[group]['fund'][:-3]} · {full['stocks']:.1%} stocks · {1-full['core']-full['stocks']:.1%} cash.")
        st.caption('Previously unused daily stock histories, adjusted prices and a current-listing filter. Some historical constituents may be missing. The model estimates delivery costs and price impact. It excludes personal taxes and account overhead. No changes to paper positions.')
