"""V9 research results. Never change orders, risk limits, or recommendations."""
import json
import streamlit as st
from desk import v90_forward as fw

s,book,ml=fw.study,fw.book,fw.ml
PIN='91d4413f060331f00bb86981cad16e1f5e0791dc648efbacb4ce105a72d06f1d'
NAMES={ml.ENSEMBLE:'V9.0 combined model',book.PASSIVE:'Hold NIFTYBEES',book.MIX:'Passive index, gold & cash',
       book.FLAT:'Monthly index, gold & cash',book.OLD:'V9 signals with 85% index core'}


@st.cache_resource
def watch():
    worker=fw.Watch()
    worker.resume()
    return worker


def load():
    s.check()
    if s.digest(s.REPORT)!=PIN:
        raise ValueError('Report changed.')
    results=json.loads(s.REPORT.read_bytes())
    if results['plan']!=s.digest(s.PLAN):
        raise ValueError('Plan changed.')
    return results


def portfolio(books,items):
    st.dataframe([{'Portfolio':NAMES.get(n,n),'Return':f"{books[n]['net']:+.2%}",
                   'Worst fall':f"{books[n]['dd']:.2%}",'Stock buys':books[n]['entries'],
                   'Estimated costs':f"₹{books[n]['fees']:,.0f}"} for n in items],
                 hide_index=True,width='stretch')


def paper():
    monitor=watch()
    rows=fw.read()
    running=monitor.active() and fw.trial.v70_monitor.enabled()
    st.markdown('**Independent month-end paper check**')
    st.caption(('Running' if running else 'Paused')+' · '+monitor.message)
    st.write('The first forecast is scheduled for 31 December 2026 after 5 PM IST. Each month starts with ₹1 lakh and ends with estimated sale costs. Missed forecasts are skipped.')
    completed=[r for r in rows if r['outcomes']]
    st.caption(f"{len(completed)} of 6 monthly comparisons complete. Keep the dashboard running on the scheduled dates.")
    if rows:
        st.dataframe([{'Date':r['day'],'Stocks scored':len(r['forecast']['screen']) if r['forecast'] else 0,
                       **{NAMES[n]:f"{r['outcomes']['1'][n]['net']:+.2%}" if r['outcomes'] else 'Pending'
                          for n in (ml.ENSEMBLE,book.PASSIVE,book.MIX)}} for r in rows],
                     hide_index=True,width='stretch')
    st.caption('Scheduled closes · '+' · '.join(fw.DATES))


def research(case):
    top,side=st.columns([2,1],vertical_alignment='bottom')
    label=top.selectbox('Test period',list(case['windows']),key='v90_period')
    cost='2' if side.checkbox('Double costs',key='v90_double') else '1'
    w=case['windows'][label]
    a=w['costs'][cost]
    books=a['books']
    p=books[ml.ENSEMBLE]
    st.caption(f"{w['first']} to {w['last']} · Starting with ₹1 lakh · Cumulative returns after estimated trading costs")
    portfolio(books,[ml.ENSEMBLE,book.PASSIVE,book.MIX,book.FLAT])
    delta=100000*(p['net']-books[book.PASSIVE]['net'])
    st.write(f"V9.0 finished ₹{abs(delta):,.0f} {'ahead of' if delta>=0 else 'behind'} NIFTYBEES. Worst fall measures the biggest drop from a previous high. Smaller is better.")
    st.caption(f"Average holdings · {p['etf']:.1%} index ETF · {p['stocks']:.1%} stocks · {p['gold']:.1%} gold · {p['cash']:.1%} cash. Unused stock money stays in the index ETF.")
    st.caption('Both index, gold and cash comparisons target 85%, 10% and 5%. One holds after purchase and the other rebalances monthly within a tolerance. The test uses a familiar watchlist and historical dates. Personal tax and interest are excluded.')
    if st.checkbox('Compare all models and earlier strategies',key='v90_models'):
        portfolio(books,[*ml.MODELS,book.FACTORS,book.OLD,'Previous quarterly','Previous relative'])
        st.caption('Individual models are diagnostic comparisons. The combined model only admits forecasts that passed its earlier checks. The highest historical return does not select the next model.')


def financials(case):
    rows=case['latest']
    st.write(f"Research snapshot on 30 December 2026 · {len(rows)} of 32 companies had enough financial history for scoring. This list does not issue buy orders.")
    st.caption('25% financial quality · 20% earnings and sales growth · 20% momentum · 15% downside resilience · 10% valuation · 10% model forecast. A higher score means a stronger rank within this group.')
    st.dataframe([{'Company':x['name'][:-3],'Score / 100':round(x['score']*100,1),
        'Sales growth':f"{x['sales_growth']:+.1%}",'Profit growth¹':f"{x['earnings_growth']:+.1%}",
        'Return on equity²':f"{x['roe']:.1%}",'Period end':x['period'],'Published (IST)':x['published'],
        'Filing':x['source']} for x in rows],hide_index=True,width='stretch',height=350,
        column_config={'Filing':st.column_config.LinkColumn('Filing',display_text='NSE XML')})
    missing=sorted(set(fw.src.SYMBOLS)-{x['name'] for x in rows})
    st.caption('Insufficient or conflicting data · '+', '.join(n[:-3] for n in missing))
    st.caption('¹ Year-on-year change scaled by the larger of absolute prior profit or 2% of prior sales. ² Trailing profit divided by latest positive equity. Valuation uses quarter-end share capital and the exchange closing price for that quarter. The model uses only filings published before the signal date.')


def show():
    with st.expander('V9.0 · Company fundamentals and portfolio test'):
        try:
            result=load()
        except (OSError,ValueError,KeyError,TypeError):
            st.warning('V9.0 research receipts could not be verified.')
            return
        st.markdown('**Paper only · Consistent outperformance remains unproven**')
        st.caption('The combined model beat NIFTYBEES over the full history. At double costs it trailed the passive mix in the main test. Existing stock plans are separate.')
        section=st.radio('View V9.0',['Backtest','Company scores','Forward check'],horizontal=True,key='v90_page')
        if section=='Forward check':
            try:
                paper()
            except (ValueError,KeyError,TypeError,OSError):
                st.warning('Forward receipts unavailable. No verified result to show.')
            return
        exact=st.checkbox('Require an exact security ID in the filing or exchange listing',key='v90_exact')
        if not exact:
            st.caption('The main test includes 238 older filings matched by issuer and ticker where the historical security ID differed. Use the stricter check to exclude them.')
        case=result['cases']['Exact only' if exact else 'Standard']
        if section=='Company scores':
            financials(case)
        else:
            research(case)
