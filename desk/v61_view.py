"""Supplementary diagnostics. Never writes to the forward trial."""
import pandas as pd
import streamlit as st
from dashboard.ui import money
from desk.v60 import GROUPS
from desk.v61 import attribution, read


def view(state,key):
    st.subheader('V6.1 · Execution checks')
    panel = state['panels'][key]
    if panel['curve']:
        st.caption('A positive amount favors V5.9. The passive 70/30 mix uses the same ETF position, so its difference comes from the stock allocation and remaining cash.')
        try:
            rows = attribution(panel)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.dataframe([{'Compared with':r['benchmark'],'Before costs':money(r['before']),
                'Cost effect':money(r['cost_effect']),'Net difference':money(r['net']),
                'Drawdown advantage':f"{100*r['dd_advantage']:+.2f} pp",
                'Comparison':'Available' if r['valid'] else 'Inconclusive'} for r in rows],
                hide_index=True,width='stretch')
            st.caption('Cost effect includes simulated fees and the estimated cost to sell. Drawdown advantage is the benchmark drawdown minus the V5.9 drawdown in percentage points.')
    try:
        evidence = read(state)
    except (OSError,ValueError,KeyError,TypeError):
        st.warning('Launch scenarios unavailable for this trial. Forward records remain separate.')
        return
    with st.expander('Opening price and cost scenarios',expanded=not state['sessions']):
        st.caption('Hypothetical first open only. All prices move together from the signal close. Each budget stays separate. Fill percentage uses requested order value.')
        label = st.radio('Scenario portfolio',list(GROUPS),horizontal=True,key='v61_scenario')
        rows = []
        for case,values in evidence['panels'][key].items():
            v = values[label]
            short = ', '.join(f"{q} × {s.removesuffix('.NS')}" for s,q in v['short'].items())
            rows.append({'Scenario':case,'Filled':f"{v['filled']:.2%}",'Unfilled':short or 'None',
                         'Entry costs':money(v['entry']),'Est. exit':money(v['exit']),
                         'Cash left':money(v['cash'])})
        st.dataframe(rows,hide_index=True,width='stretch')
        st.caption('Exit estimates assume unchanged prices. The volume stress reduces participation from 1% to 0.25% of median daily volume. Actual paper fills use the locked V6.0 rules.')
        if not evidence['history_match']:
            st.caption('The refreshed 253-session history checksum differs. All 25 signal closes and all requested share counts matched. These scenarios use refreshed 20-session volumes.')
        st.caption(f"Observed {pd.Timestamp(evidence['observed']):%d %b %Y at %H:%M IST} · {evidence['source']}")
        st.download_button('Export opening scenarios',pd.DataFrame(rows).to_csv(index=False),
                           f"v61-{key[-1]}-{label.replace('/','-')}.csv")
