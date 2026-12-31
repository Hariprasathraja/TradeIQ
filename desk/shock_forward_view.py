"""Display the research candidate without scheduling or writing any observations."""
import pandas as pd
import streamlit as st

from desk import shock_forward as trial

LABELS = {trial.NAME:'Shock Defense',trial.e.BOOKS[0]:'V8.1 rules, same start',
          trial.e.BOOKS[1]:'NIFTYBEES',trial.e.BOOKS[2]:'Passive 70/30',trial.e.BOOKS[3]:'Passive 85/15'}


def table(last):
    data = []
    for mode in trial.e.MODES:
        for name,label in LABELS.items():
            b = last['values'][mode][name]
            data.append({'Strategy':label,'Costs':mode,'Net %':b['net']*100,
                         'Max drawdown %':b['dd']*100,'Fills':b['count'],
                         'Fees ₹':b['fees'],'Exit estimate ₹':b['reserve']})
    return pd.DataFrame(data).round(2)


@st.fragment(run_every='60s')
def panel():
    st.markdown('**Shock Defense · Leading research candidate**')
    try:
        data = trial.read()
    except (ValueError,OSError,KeyError,IndexError,TypeError,ArithmeticError) as exc:
        st.warning('Research comparison unavailable. '+str(exc))
        return
    rows = data['rows']
    n = max(0,len(rows)-1)
    if not rows:
        st.caption('Waiting for the verified December 30 close. First possible simulated entry on December 31. No performance yet.')
    elif not n:
        st.caption('December 30 signal recorded. First possible simulated fill at the December 31 open, checked after the close.')
    else:
        st.caption(f"{n} / 21 sessions through {rows[-1]['day']} · {data['decision']} · Paper simulation only")
    if data['decision'] in ('Invalid fills','Late evidence'):
        st.warning('The timing or fill requirements were missed. This comparison cannot pass.')
    with st.expander('Why V8.1 stays frozen and how Shock Defense is tested'):
        st.write('Frozen means that the strategy, costs, benchmarks and scoring rules are fixed. V8.1 keeps collecting new prices and simulating trades. Changing the rules halfway through would make its earlier and later results answer different questions.')
        st.write('Shock Defense is a separate calculation using the same verified prices. For a fair comparison, all five portfolios here start with ₹100,000 at the same time. The original V8.1 record below keeps its December 29 signal.')
        st.caption('December 30 signal · December 31 earliest entry · January 29 first comparison after 21 sessions. Only one scored session is possible by year end. No automatic switch or real orders.')
        if n:
            st.dataframe(table(rows[-1]),hide_index=True,width='stretch')
            st.caption('Net values include modeled exit charges. The challenger must be profitable and beat all four alternatives on both return and maximum drawdown at both cost levels. Ties fail. A single window cannot establish consistency.')
        st.caption('Registered '+data['plan']['created'][:19].replace('T',' ')+' IST · Results are recalculated from saved observations. Opening this panel does not trade or start another monitor.')
        st.download_button('Download comparison plan and evidence',trial.source.encode(data),
                           'shock-forward-evidence.json','application/json',key='shock_forward_export')
