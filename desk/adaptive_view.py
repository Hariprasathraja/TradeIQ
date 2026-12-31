"""Read-only adaptive study. Previous stock and ETF paper decisions stay independent."""
import json
import streamlit as st
from desk import adaptive_inputs as src
from desk.adaptive_checks import REPORT

LABELS={'Hold ETF':'Buy and hold ETF','Hold stocks':'Buy and hold stocks','Hold 70/30':'Passive 70/30',
        'Previous hybrid':'Previous hybrid','Cash invested only':'Reinvest with old defense'}
GROUPS={'fresh':'New stock histories','replay':'Previously used histories'}


def load():
    src.locked()
    if (src.digest(src.OUTPUT)!='4ec392b8f8c120c63331034e2b354db4741bcc5a2a17d3432a8fb3b252bf0162'
            or src.digest(REPORT)!='7a95a1abeed27cd4e769230a61b121c4ca7a5e41fec74a36813d161ef4eef42b'):
        raise ValueError('Report changed.')
    r=json.loads(src.OUTPUT.read_bytes())
    audit=json.loads(REPORT.read_bytes())
    if (r['inputs']!=src.digest(src.INPUTS) or r['plan']!=src.digest(src.PLAN)
            or audit['source']!=src.digest(src.OUTPUT)
            or audit['code']!=src.digest(src.ROOT/'desk/adaptive_checks.py')
            or r['engine']!=src.digest(src.ROOT/'desk/adaptive_study.py')):
        raise ValueError('Adaptive archive changed.')
    return r,audit


def stats(windows,benchmark):
    beats=safer=joint=positive=0
    for books in windows:
        a,b=books['Adaptive'],books[benchmark]
        beats+=a['net']>b['net']
        safer+=a['drawdown']<b['drawdown']
        positive+=a['net']>0
        joint+=a['net']>max(b['net'],0) and a['drawdown']<b['drawdown']
    return len(windows),beats,safer,joint,positive


def table_row(period,books,ref):
    a,b=books['Adaptive'],books[ref]
    return {'Period':period,'Adaptive':f"{a['net']:+.2%}",'Comparison':f"{b['net']:+.2%}",
            'Adaptive fall':f"{a['drawdown']:.2%}",'Other fall':f"{b['drawdown']:.2%}",
            'Fees¹':f"₹{a['fees']:,.0f}"}


def show():
    with st.expander('Fully invested strategy · Results and risk'):
        try:
            results,audit=load()
        except (KeyError,TypeError,ValueError,OSError):
            st.warning('The adaptive study cannot be verified. Existing paper trials are separate.')
            return
        st.markdown('**Research only · Returns improved, protection varied**')
        st.write('The ETF takes unused stock money in normal markets. A serious decline cuts the target to 40% ETF and sells all stocks. This test does not change your paper orders.')
        st.caption('Watchlist replay through 30 Dec 2026 · Since 2020, the adaptive strategy gained 93.07% and NIFTYBEES gained 121.34%. The adaptive strategy had a larger loss and a larger drawdown during 2026 alone.')
        left,right=st.columns(2)
        kind=left.selectbox('Test data',list(GROUPS),format_func=GROUPS.get,key='adaptive_data')
        ref=right.selectbox('Compare adaptive strategy with',list(LABELS),format_func=LABELS.get,key='adaptive_ref')
        scale='2' if st.checkbox('Double costs and rerun stock selection',key='adaptive_stress') else '1'
        method='Uncapped' if st.checkbox('Remove purchase volume limits',key='adaptive_capacity') else 'Staged'
        groups=results[kind]
        annual,periods=[],[]
        for panel in groups.values():
            for name,w in panel.get('windows',{}).items():
                if method not in w:
                    continue
                books=w[method][scale]['books']
                if name=='Full':
                    label=w['first'][:7]+' – '+w['last'][:7]
                    periods.append(table_row(label,books,ref))
                elif not w['partial']:
                    annual.append(books)
        count,beats,safer,joint,profits=stats(annual,ref)
        st.markdown(f'**{joint} of {count} complete annual tests** made money, beat the comparison and had a smaller worst fall.')
        st.caption(f'Profitable in {profits} · Higher return in {beats} · Smaller fall in {safer}. Each calendar year starts over with ₹1,00,000.')
        st.markdown('**Full periods · Cumulative returns after costs**')
        st.dataframe(periods,hide_index=True,width='stretch')
        st.caption('A fall measures the largest decline from a previous peak. ¹ Adaptive estimated trading costs. Passive purchases continue over several opens if needed.')
        if kind=='fresh':
            st.caption('The 96 stock histories were new for their test dates. The main ETF data was used earlier. H2 means July through December. Current listings and coverage filters can bias results.')
        else:
            st.caption('Previously used data for comparison only. Years overlap across groups.')
        if ref=='Cash invested only':
            st.caption('This comparison invests the same surplus cash while retaining the previous hybrid’s defensive switch.')
        with st.container():
            label=st.selectbox('Inspect one period',list(groups),format_func=lambda k:
                 groups[k]['windows']['Full']['first'][:7]+' – '+groups[k]['windows']['Full']['last'][:7],
                 key='adaptive_period_'+kind)
            g=groups[label]
            active=g['windows']['Full'][method][scale]['books']['Adaptive']
            st.write(f"Normal market cash averaged {active['normal_cash']:.2%}. Over the full period the portfolio averaged {active['core']:.1%} in {g['fund'][:-3]} and {active['stocks']:.1%} in stocks.")
            st.dataframe([table_row(name,w[method][scale]['books'],ref) for name,w in
                          g['windows'].items() if name!='Full' and method in w],hide_index=True,width='stretch')
        if kind=='fresh' and method=='Staged':
            for row in audit['alternates']:
                st.markdown('**Additional check with new stock and ETF histories**')
                st.dataframe([table_row(row['year']+' · '+row['fund'][:-3],row['results'][scale]['books'],ref)],
                             hide_index=True,width='stretch')
                st.caption('Only one year met the additional data and liquidity checks. It overlaps the annual tests above.')
        st.caption('Whole units and delayed fills can leave cash. Estimates include transaction charges and price impact. Personal taxes and account overhead are excluded. No guarantee of profit.')
