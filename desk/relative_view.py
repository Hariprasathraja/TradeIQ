"""Independent stock-pick scoreboard. Separate prospective and historical evidence."""
import json
import pandas as pd
import streamlit as st
from desk import relative_forward as forward, relative_inputs as src

PIN='4cb56679f0311c9a4648c74af5eaf88acddaa25d96df4d0e7ae5019fdfb4e828'
PAIRS=src.OUTPUT.with_name('relative-picks-pairs.csv')


@st.cache_resource
def watch():
    worker=forward.Watch()
    worker.resume()
    return worker


def load():
    src.locked()
    if src.digest(src.OUTPUT)!=PIN:
        raise ValueError('Report changed.')
    result=json.loads(src.OUTPUT.read_bytes())
    for k,path in [('engine',src.ROOT/'desk/relative_study.py'),('plan',src.PLAN),
                   ('inputs',src.INPUTS),('pairs',PAIRS)]:
        if src.digest(path)!=result[k]:
            raise ValueError('Research files changed.')
    return result,pd.read_csv(PAIRS,dtype={'group':str})


def table(rows):
    if not rows:
        st.caption('No completed stock trades in this selection.')
        return
    wins=sum(r['edge']>0 for r in rows)
    st.write(f"{wins} of {len(rows)} picks beat the ETF. Combined difference on those trades was ₹{sum(r['edge'] for r in rows):+,.2f}.")
    st.dataframe([{'Stock':r['name'].removesuffix('.NS'),'Bought':r['opened'],'Sold':r['sold'],
                   'Start':f"₹{r['budget']:,.2f}",'Stock P&L':f"₹{r['stock']:+,.2f}",
                   'ETF P&L':f"₹{r['etf']:+,.2f}",'Extra vs ETF':f"₹{r['edge']:+,.2f}",
                   'Exit':r['reason'],'ETF price':('Close estimate' if r['proxy'] else 'Same open or close')}
                  for r in reversed(rows)],hide_index=True,width='stretch')
    if any(r['proxy'] for r in rows):
        st.caption(f"Intraday stop times are unknown. Using the ETF open instead of the close on those dates changes the total difference to ₹{sum(r['open_edge'] for r in rows):+,.2f}.")


def prospective():
    worker=watch()
    rows=forward.read()
    doc,_=forward.locked()
    running=worker.active() and forward.stock.v70_monitor.enabled()
    st.markdown('**New paper picks vs NIFTYBEES**')
    st.caption(('Running' if running else 'Paused')+' · '+worker.message+' · Baseline '+doc['baseline'])
    if not rows:
        st.write('Waiting for the first verified close after registration. No forward results yet.')
        return
    state=rows[-1]['state']
    st.write(f"Through {rows[-1]['day']} · {len(state['pending'])} pending · {len(state['hold'])} open")
    for r in state['pending']:
        st.caption(f"Paper signal · {r['name'][:-3]} · {r['signal']} · Next open only")
    for n,h in state['hold'].items():
        st.caption(f"Simulated holding · {n[:-3]} · Opened {h['opened']} · Stop ₹{h['stop']:,.2f}")
    if any(r['skipped'] for r in rows):
        st.caption('Missed reviews were skipped. No signals were added retrospectively.')
    table([p for r in rows for p in r['pairs']])


def show():
    st.markdown('**Did the stock picks beat the ETF?**')
    st.caption('Each stock is compared with the same starting money in whole ETF units on the same dates, after estimated costs. The difference excludes portfolio rebalancing and is separate from the overall account return.')
    try:
        prospective()
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        st.warning('Forward results unavailable until the paper records can be verified.')
    try:
        result,pairs=load()
    except (OSError,ValueError,KeyError,TypeError):
        st.warning('Historical comparisons could not be verified.')
        return
    st.markdown('**Historical comparison · Research only**')
    st.write('The new screen produced one trade in the original January–November 2026 test and it trailed the ETF. The second group lacked enough qualifying stocks. Its replacement group is exploratory.')
    options={'G':'New histories · G','H':'Supplement only · H'}
    options.update({k:'Previously used · '+k for k in result['replay']})
    key=st.selectbox('Stock history',list(options),format_func=options.get,key='pair_group')
    c,d=st.columns([2,1],vertical_alignment='bottom')
    method=c.selectbox('Stock selection',['Relative','Index core'],
                       format_func={'Relative':'ETF-relative model','Index core':'Original quarterly model'}.get,
                       key='pair_model')
    cost=2 if d.checkbox('Double estimated costs',key='pair_stress') else 1
    info=result['fresh' if key in ('G','H') else 'replay'][key]
    w=info['windows']['Full']
    b=w['Staged'][str(cost)]['books']
    st.caption(f"{w['first']} – {w['last']} · {info['fund'][:-3]} · ₹1 lakh starting value")
    st.dataframe([{'Portfolio':label,'Net return':f"{b[n]['net']:+.2%}",
                   'Worst fall':f"{b[n]['drawdown']:.2%}",'Costs':f"₹{b[n]['fees']:,.0f}"}
                  for n,label in [('Relative','ETF-relative model'),('Index core','Original quarterly model'),('Hold ETF','Hold ETF')]],
                 width='stretch',hide_index=True)
    filtered=pairs[(pairs.group==key)&(pairs.cost==cost)&(pairs.method=='Staged')&(pairs.strategy==method)]
    table(filtered.to_dict('records'))
    st.caption('The model reviews every 21 sessions, compares predicted gains with switching costs, and holds for up to 42 sessions with a trailing stop. Trading limits and idle cash can cause small differences even when no stocks are bought. No broker orders are sent.')
