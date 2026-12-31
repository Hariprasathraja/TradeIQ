"""Separate historical comparison shown inside the existing year-end page."""
from hashlib import sha256
import json
from pathlib import Path
import pandas as pd
import streamlit as st
from desk import shock_study as s
from desk.shock_study import d, CANDIDATE, counts, groups, RESULT

PIN = '406fa4f428d18ea792717684c9df9e5079d8549bf81a9389d9f645cdeea9f0ca'
LABELS = {d.ORIGINAL:'Frozen V8.1',d.CANDIDATE:'20% defense',CANDIDATE:'Shock defense',
          d.MIX:'Passive 70/30',d.MATCH:'Passive 85/15'}


def read():
    raw = RESULT.read_bytes()
    if sha256(raw).hexdigest()!=PIN:
        raise ValueError('Comparison results changed.')
    data = json.loads(raw)
    if data['code']!=s.digest(Path(s.__file__)) or data['plan']!=s.digest(s.q.PLAN):
        raise ValueError('Analysis or protocol changed.')
    return data


def attribution(periods):
    out = []
    for p in periods:
        first = p['cases']['Base']['252']
        if not all(b['valid'] for mode in d.BOTH for b in p['cases'][mode]['252'].values()):
            continue
        a,b,m = [first[k] for k in (d.ORIGINAL,d.EQUITY,d.MATCH)]
        out.append({'Start':p['start'],'85/15 vs equity':100*(m['net']-b['net']),
                    'V8.1 vs 85/15':100*(a['net']-m['net']),'Total vs equity':100*(a['net']-b['net']),
                    'Days defensive':a['defensive'],'Extra fees vs 85/15 (₹)':a['fees']-m['fees']})
    return pd.DataFrame(out)


def comparisons(data):
    totals = {k:counts(ps) for k,ps in groups(data)}
    result = []
    for name,label in LABELS.items():
        r = {'Strategy':label}
        for k,col in [('primary','Original'),('offset','Shifted'),('development','US initial'),
                      ('supplement','India additional'),('additional','US additional')]:
            val = totals[k]
            r[col] = f"{val[name]['joint']} / {val['valid']}"
        result.append(r)
    return pd.DataFrame(result)


def panel():
    with st.expander('Why V8.1 won 3 of 8 · Compare defensive rules'):
        try:
            data = read()
        except (OSError,ValueError,KeyError) as exc:
            st.warning('Research evidence unavailable. '+str(exc))
            return
        st.markdown('**What cost V8.1 five wins?**')
        st.write('In two periods the equity ETF beat the 85/15 mix. In three others, 85/15 was ahead but the defensive trades erased its lead. Both comparisons include trading costs.')
        st.caption('Base costs · Return differences in percentage points. The first two columns after Start add up to the total before rounding. One invalid period is excluded.')
        st.dataframe(attribution(data['primary']).round(2),hide_index=True,width='stretch')
        st.markdown('**Challengers · Historical research only**')
        st.write('The 20% rule waits for a deeper decline. Shock defense starts with 70% equity and 30% gold. It requires the V8.1 warning plus either an unusually sharp daily loss or a decline of at least 20% from the 126-session high.')
        st.caption('Wins / valid periods. A win needs a positive return, higher net return and lower maximum drawdown than equity at normal and doubled costs. Shifted uses the same history with start dates moved back 126 sessions.')
        st.dataframe(comparisons(data),hide_index=True,width='stretch')
        st.write('Shock defense matched passive 70/30 in seven of the eight original periods. Its only extra gain came during the 2019–20 crash period. Worst drawdown fell from 23.12% for V8.1 to 20.22% for shock defense. Neither challenger passed all four checkpoints in any original period.')
        st.caption('One original period and four additional Indian periods failed fill checks. One Indian ticker was unavailable. India additional uses two separate ETFs with exchange-checked unit corrections. The five additional US funds share 16 time periods. Dates overlap across tests. These simulations add no paper sessions. V8.1 stays frozen.')
        st.download_button('Download challenger results',RESULT.read_bytes(),'shock-results.json',
                           'application/json',key='shock_results')
